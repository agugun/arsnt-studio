"""Record Core's own review-API answers for Studio's finding-to-cells tests (M0D.3, #139).

Needs ARSNT Core importable at #497 or later (`pip install -e <arsnt checkout>`); Studio's CI never runs this, it
replays the JSON.

A synthetic 3 x 2 x 2 corner-point grid (100 m cells, 10 m layers from 2000 m) imported by Core's real grid import
(`geo.grid_import.import_geo_model`), so the findings are what Core's import QC notebook wrote:
  layer 2 all inactive (ACTNUM 0)                    "Every layer has active cells": layers [2]
  PORO 0.45 at (2, 1, 1)                             "Porosity within 0-0.4": cells [[2, 1, 1]]
  PERMX 25,000 mD at (3, 1, 1)                       "Permeability up to 20,000 mD": cells [[3, 1, 1]]
  PERMZ above PERMX at (1, 2, 1)                     "kv/kh at most 1": cells [[1, 2, 1]]
Version 2 is the same import with "affects" taken out of its summary: a report written before #497.
Also recorded: one layer map of a model Core built from tops and logs (physical x, y axes), to check marker
positions against Core's own cell centres there.
Usage: python tools/record_geo_finding_fixture.py tests/fixtures/geo-findings-3x2x2.json.gz
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

NX, NY, NZ, DX, DZ, TOP = 3, 2, 2, 100.0, 10.0, 2000.0


def write_grdecl(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    coord = [v for j in range(NY + 1) for i in range(NX + 1) for v in (i * DX, j * DX, TOP, i * DX, j * DX, TOP + 100)]
    z = []
    for k in range(NZ):
        for face in (0, 1):
            z += [TOP + (k + face) * DZ] * (4 * NX * NY)
    actnum = [1] * (NX * NY) + [0] * (NX * NY)
    poro = [0.2] * (NX * NY * NZ)
    poro[1] = 0.45                                   # (2, 1, 1)
    permx = [100.0] * (NX * NY * NZ)
    permx[2] = 25000.0                               # (3, 1, 1)
    permz = [10.0] * (NX * NY * NZ)
    permz[3] = 150.0                                 # (1, 2, 1): kv/kh 1.5
    permz[2] = 2500.0
    def kw(name, values):
        return f"{name}\n" + " ".join(f"{v:g}" for v in values) + "\n/\n"
    p = folder / "SYNTH.GRDECL"
    p.write_text("MAPUNITS\n METRES /\nGRIDUNIT\n METRES /\n" + f"SPECGRID\n {NX} {NY} {NZ} 1 F /\n"
                 + kw("COORD", coord) + kw("ZCORN", z) + kw("ACTNUM", actnum) + kw("PORO", poro)
                 + kw("PERMX", permx) + kw("PERMZ", permz))
    return p


def build(tmp: Path):
    """The two imported revisions in a scratch workspace under tmp: v1 with Core's findings as written, v2 with
    "affects" taken out (a report from before #497). Returns (cfg, (v1, v2))."""
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo import review_views as V
    from arsnt.geo.grid_import import import_geo_model
    cfg = Config(database=tmp / "opm.db", file_store=tmp / "files")
    db.init_db(cfg.database)
    src = write_grdecl(tmp / "inbox")
    vids = []
    for _ in range(2):
        r = import_geo_model(cfg, [src], name="SynthImport", units="METRIC")
        if not r.get("ok"):
            raise SystemExit(f"Core refused the import: {r}")
        vids.append(int(r["version_id"]))
    con = db.connect(cfg.database)
    old = V.qc_folder(cfg, con, vids[1]) / "qc_summary.json"
    con.close()
    s = json.loads(old.read_text())
    s["findings"] = [{k: v for k, v in f.items() if k != "affects"} for f in s["findings"]]
    old.write_text(json.dumps(s, indent=2))
    return cfg, tuple(vids)


def record(out: Path):
    from arsnt.geo.review_app import ReviewApp
    with tempfile.TemporaryDirectory() as t:
        tmp = tmp_root = Path(t)
        cfg, (v1, v2) = build(tmp)
        calls = []

        def call(app, method, path, body=None):
            st, _, raw = app.handle(method, path, {"host": ""}, json.dumps(body).encode() if body is not None else b"")
            calls.append({"method": method, "path": path, "body": body, "status": st, "response": json.loads(raw)})
            return json.loads(raw)

        for vid in (v1, v2):
            app = ReviewApp(cfg, vid, token="T")
            meta = call(app, "GET", f"/api/meta?version_id={vid}")
            call(app, "GET", f"/api/comments?version_id={vid}")
            for kw in meta["keywords"]:
                for layer in range(1, NZ + 1):
                    call(app, "POST", "/api/view", {"spec": {"fig": "layer_map", "version_id": vid, "kw": kw,
                                                             "layer": layer, "log": False}})
                for along in ("x", "y"):
                    for i in range(1, NX + 1):
                        for j in range(1, NY + 1):
                            call(app, "POST", "/api/view", {"spec": {"fig": "section", "version_id": vid, "kw": kw,
                                                                     "along": along, "cell": [i, j], "log": False}})
            app.con.close()

        physical = record_physical(tmp / "built")
    try:
        core = subprocess.run(["git", "-C", str(Path(__import__("arsnt").__file__).parents[1]), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip() or None
    except OSError:
        core = None
    from arsnt import __version__
    root = str(tmp_root)
    calls = json.loads(json.dumps(calls).replace(root, "<workspace>"))   # no temporary paths in the fixture
    text = json.dumps({"fixture": "geo-findings-3x2x2", "core_version": __version__, "core_commit": core,
                       "versions": [v1, v2], "calls": calls, "physical": physical}, indent=1, sort_keys=True) + "\n"
    if out.suffix == ".gz":
        import gzip
        with gzip.GzipFile(out, "wb", mtime=0) as f:        # reproducible bytes for the same answers
            f.write(text.encode())
    else:
        out.write_text(text)
    print(f"{len(calls)} calls recorded to {out} (versions {v1}, {v2})")


def record_physical(tmp: Path) -> dict:
    """Meta and one layer map of a model Core built from tops and logs: physical x, y axes (Core's cell centres)."""
    core_root = Path(__import__("arsnt").__file__).parents[1]
    sys.path.insert(0, str(core_root))
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo.pipeline import build_geo_model
    from arsnt.geo.review_app import ReviewApp
    from tests.test_geo_modeler import SPEC, write_inputs          # Core's own synthetic geo inputs
    tmp.mkdir(parents=True)
    cfg = Config(database=tmp / "opm.db", file_store=tmp / "files")
    db.init_db(cfg.database)
    tops, logs = write_inputs(tmp)
    g = build_geo_model(cfg, tops=tops, logs=logs, spec=SPEC, name="SynthBuilt")
    if not g.get("ok"):
        raise SystemExit(f"Core refused the build: {g}")
    app = ReviewApp(cfg, g["version_id"], token="T")
    try:
        meta = json.loads(app.handle("GET", f"/api/meta?version_id={g['version_id']}", {"host": ""})[2])
        spec = {"fig": "layer_map", "version_id": g["version_id"], "kw": "PORO", "layer": 2, "log": False}
        view = json.loads(app.handle("POST", "/api/view", {"host": ""}, json.dumps({"spec": spec}).encode())[2])
    finally:
        app.con.close()
    return {"meta": {k: meta[k] for k in ("grid", "areal", "db_only", "views", "keywords")}, "view": view}


if __name__ == "__main__":
    record(Path(sys.argv[1]))
