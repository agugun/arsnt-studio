"""Record Core's own review-API answers for Studio's geo section tests (M0D.1).

Needs ARSNT Core importable (`pip install -e <arsnt checkout>`); Studio's CI never runs this, it replays the JSON.

A synthetic 2x2x2 cartesian geo model, read by Core from the database alone (no QC payload, so the views are on
grid-index axes and the section is by layer):
  v1  PORO and PERMX arrays, ACTNUM with cell (2, 2, 2) inactive
  v2  PORO only (PERMX missing), all cells active
For each version: GET /api/meta, POST /api/view for the layer maps and the I/J sections the tests draw, and
POST /api/locate for the clicks they make. Usage: python tools/record_geo_section_fixture.py tests/fixtures/geo-section-2x2x2.json.gz
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def _array(folder: Path, name: str, values) -> Path:
    p = folder / f"{name}.INC"
    p.write_text(f"{name}\n" + " ".join(str(v) for v in values) + "\n/\n")
    return p


def build(tmp: Path):
    from arsnt.core import db, models
    from arsnt.core.config import Config
    from arsnt.core.files import register_file
    cfg = Config(database=tmp / "opm.db", file_store=tmp / "files")
    db.init_db(cfg.database)
    (cfg.file_store / "qc").mkdir(parents=True, exist_ok=True)
    con = db.connect(cfg.database)
    hdr = dict(unit_system="METRIC", grid_type="cartesian", nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2000)
    # Eclipse order: i fastest, then j, then k
    poro1 = [0.10, 0.11, 0.12, 0.13, 0.20, 0.21, 0.22, 0.23]
    perm1 = [10, 11, 12, 13, 200, 210, 220, 230]
    act1 = [1, 1, 1, 1, 1, 1, 1, 0]
    poro2 = [0.30, 0.31, 0.32, 0.33, 0.40, 0.41, 0.42, 0.43]
    vids = []
    for n, props in enumerate(({"PORO": poro1, "PERMX": perm1, "ACTNUM": act1}, {"PORO": poro2}), start=1):
        vid = models.create_version(con, "geo", "Synth2x2x2", dict(hdr))["version_id"]
        folder = tmp / f"v{n}"
        folder.mkdir()
        rows = [{"keyword": k, "file_id": register_file(con, _array(folder, k, v), "property")}
                for k, v in props.items()]
        models.write_tables(con, "geo", vid, "geo_properties", rows)
        vids.append(vid)
    return cfg, vids


def record(out: Path):
    from arsnt.geo.review_app import ReviewApp
    with tempfile.TemporaryDirectory() as t:
        cfg, (v1, v2) = build(Path(t))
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
                for layer in (1, 2):
                    call(app, "POST", "/api/view", {"spec": {"fig": "layer_map", "version_id": vid, "kw": kw,
                                                             "layer": layer, "log": False}})
                for along in ("x", "y"):
                    for i in (1, 2):
                        for j in (1, 2):
                            call(app, "POST", "/api/view", {"spec": {"fig": "section", "version_id": vid, "kw": kw,
                                                                     "along": along, "cell": [i, j], "log": False}})
            # Core's default section (no cell, no well: the grid's middle column) and a refused cell
            call(app, "POST", "/api/view", {"spec": {"fig": "section", "version_id": vid, "kw": "PORO", "along": "x",
                                                     "log": False}})
            call(app, "POST", "/api/view", {"spec": {"fig": "section", "version_id": vid, "kw": "PORO", "along": "x",
                                                     "cell": [3, 1], "log": False}})
            # a click on every cell of each layer map: Core's anchor, label and the cell's values
            for layer in (1, 2):
                spec = {"fig": "layer_map", "version_id": vid, "kw": "PORO", "layer": layer, "log": False}
                for i in (1, 2):
                    for j in (1, 2):
                        call(app, "POST", "/api/locate", {"spec": spec, "role": "layer",
                                                          "point": {"x": float(i), "y": float(j)}})
            app.con.close()
    try:
        core = subprocess.run(["git", "-C", str(Path(__import__("arsnt").__file__).parents[1]), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip() or None
    except OSError:
        core = None
    from arsnt import __version__
    text = json.dumps({"fixture": "geo-section-2x2x2", "core_version": __version__, "core_commit": core,
                       "versions": [v1, v2], "calls": calls}, indent=1, sort_keys=True) + "\n"
    if out.suffix == ".gz":
        import gzip
        with gzip.GzipFile(out, "wb", mtime=0) as f:        # reproducible bytes for the same answers
            f.write(text.encode())
    else:
        out.write_text(text)
    print(f"{len(calls)} calls recorded to {out}")


if __name__ == "__main__":
    record(Path(sys.argv[1]))
