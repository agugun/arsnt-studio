"""Record Core's own review-API answers for Studio's G09 tests (M0D.6, #146).

Needs ARSNT Core importable at agugun/arsnt#506 or later (`pip install -e <arsnt checkout>`); Studio's CI never runs
this, it replays the JSON.

Three models, each through Core's ReviewApp:
  imported  Core's own synthetic corner-point grid (tests/grid_samples.py: 6 x 5 x 3, 2 inactive cells) through
            Core's real grid import: no geometry flag
  flagged   a 4 x 3 x 3 corner-point grid this recorder writes (vertical pillars, 50 x 40 m cells, layers 4, 6 and 8 m
            thick) with an inverted active cell (I 2, J 1, K 2), a collapsed active cell (I 3, J 2, K 2), an inactive
            pinched-out cell (I 1, J 1, K 1), a 0.5 m thin active cell (I 4, J 3, K 3), through Core's grid import
            with PINCH 1 and MINPV 500 as the deck would give them
  built     a model Core builds from its own synthetic tops and logs (tests/test_geo_modeler.py)
For each: meta, comments, the grid_quality view for every metric Core lists, and the layer map of every geometry
keyword at layer 1; for the flagged grid also those maps at layer 2, the map of its first property keyword (Studio's
default) at every layer, and a click on a geometry map. Temporary paths are
replaced by <workspace>. Every call carries its model: each model's first version has id 1.
Usage: python tools/record_geo_grid_quality_fixture.py tests/fixtures/geo-grid-quality.json.gz
"""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
import tempfile
from pathlib import Path

NX, NY, NZ, DX, DY, TOP, THICK = 4, 3, 3, 50.0, 40.0, 2000.0, (4.0, 6.0, 8.0)


def _core_root() -> Path:
    return Path(__import__("arsnt").__file__).parents[1]


def _kw(name, vals, fmt):
    toks = [fmt.format(v) for v in vals]
    return f"{name}\n" + "\n".join(" " + " ".join(toks[i:i + 6]) for i in range(0, len(toks), 6)) + "\n/\n\n"


def write_flagged(folder: Path) -> list[Path]:
    """The flagged grid (module docstring) as one GRDECL file with PORO 0.2 and PERMX 100, in metres."""
    import numpy as np
    coord = []
    for j in range(NY + 1):
        for i in range(NX + 1):
            coord += [i * DX, j * DY, TOP - 100.0, i * DX, j * DY, TOP + 100.0]
    base = TOP + np.cumsum(THICK)
    top = np.concatenate([[TOP], base[:-1]])
    tz = np.repeat(top, NY * NX).reshape(NZ, NY, NX)
    bz = np.repeat(base, NY * NX).reshape(NZ, NY, NX)
    bz[0, 0, 0] = tz[0, 0, 0]                    # (1, 1, 1): pinched out, inactive
    bz[1, 0, 1] = tz[1, 0, 1] - 2.0              # (2, 1, 2): inverted, its base 2 m above its top
    bz[1, 1, 2] = tz[1, 1, 2]                    # (3, 2, 2): collapsed, active
    bz[2, 2, 3] = tz[2, 2, 3] + 0.5              # (4, 3, 3): 0.5 m, below PINCH 1
    z = np.zeros((2 * NZ, 2 * NY, 2 * NX))
    for k in range(NZ):
        for jp in (0, 1):
            for ip in (0, 1):
                z[2 * k, jp::2, ip::2] = tz[k]
                z[2 * k + 1, jp::2, ip::2] = bz[k]
    act = np.ones((NZ, NY, NX), dtype=int)
    act[0, 0, 0] = 0
    poro = np.full(NZ * NY * NX, 0.2)
    folder.mkdir(parents=True, exist_ok=True)
    g = folder / "FLAGGED_GRID.GRDECL"
    g.write_text("-- a synthetic grid with geometry flags (ARSNT Studio test fixture)\nGRIDUNIT\n 'METRES' '' /\n\n"
                 f"SPECGRID\n {NX} {NY} {NZ} 1 F /\n\n" + _kw("COORD", coord, "{:.3f}")
                 + _kw("ZCORN", z.reshape(-1), "{:.4f}") + _kw("ACTNUM", act.reshape(-1), "{:d}")
                 + _kw("PORO", poro, "{:.4f}") + _kw("PERMX", np.full(poro.size, 100.0), "{:.1f}"))
    return [g]


def build(tmp: Path) -> dict:
    """{model: (cfg, version_id)} in scratch workspaces under tmp."""
    sys.path.insert(0, str(_core_root()))
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo import grid_import as gi
    from arsnt.geo.pipeline import build_geo_model
    from tests import grid_samples as gs                          # Core's own synthetic corner-point grid
    from tests.test_geo_modeler import SPEC, write_inputs          # Core's own synthetic geo inputs
    cfgs = {}
    for name in ("imported", "flagged", "built"):
        d = tmp / name
        d.mkdir(parents=True)
        cfgs[name] = Config(database=d / "opm.db", file_store=d / "files")
        db.init_db(cfgs[name].database)
    out = {}
    r = gi.import_geo_model(cfgs["imported"], gs.write_grdecl(cfgs["imported"].file_store / "inbox" / "grid"),
                            name="SynthImported")
    f = gi.import_geo_model(cfgs["flagged"], write_flagged(cfgs["flagged"].file_store / "inbox" / "grid"),
                            name="SynthFlagged", minpv=500.0, pinch=1.0)
    for name, res in (("imported", r), ("flagged", f)):
        if not res.get("ok"):
            raise SystemExit(f"Core refused the {name} import: {res}")
        out[name] = (cfgs[name], int(res["version_id"]))
    tops, logs = write_inputs(tmp / "built")
    g = build_geo_model(cfgs["built"], tops=tops, logs=logs, spec=SPEC, name="SynthBuilt")
    if not g.get("ok"):
        raise SystemExit(f"Core refused the build: {g}")
    out["built"] = (cfgs["built"], int(g["version_id"]))
    return out


def record(out: Path):
    from arsnt.geo.review_app import ReviewApp
    calls = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        for name, (cfg, vid) in build(root).items():
            app = ReviewApp(cfg, vid, token="T")

            def call(method, path, body=None):
                st, _, raw = app.handle(method, path, {"host": ""},
                                        json.dumps(body).encode() if body is not None else b"")
                calls.append({"model": name, "method": method, "path": path, "body": body, "status": st,
                              "response": json.loads(raw)})
                return json.loads(raw)

            meta = call("GET", f"/api/meta?version_id={vid}")
            call("GET", f"/api/comments?version_id={vid}")
            for m in meta["grid_quality"]["metrics"]:
                call("POST", "/api/view", {"spec": {"fig": "grid_quality", "version_id": vid, "metric": m}})
            for layer in ((1, 2) if name == "flagged" else (1,)):
                for kw in meta["geometry_keywords"]:
                    call("POST", "/api/view", {"spec": {"fig": "layer_map", "version_id": vid, "kw": kw,
                                                        "layer": layer, "log": False}})
            if name == "flagged":                              # Studio's default property, where a flag's cells are
                for layer in range(1, NZ + 1):
                    call("POST", "/api/view", {"spec": {"fig": "layer_map", "version_id": vid,
                                                        "kw": meta["keywords"][0], "layer": layer, "log": False}})
            if name == "flagged":
                spec = {"fig": "layer_map", "version_id": vid, "kw": "DZ", "layer": 2, "log": False}
                call("POST", "/api/locate", {"spec": spec, "role": "layer",                # cell (2, 1, 2)
                                             "point": {"x": 2, "y": 1}})
            app.con.close()
        calls = json.loads(json.dumps(calls).replace(str(root), "<workspace>"))   # no temporary paths
    try:
        commit = subprocess.run(["git", "-C", str(_core_root()), "rev-parse", "HEAD"], capture_output=True,
                                text=True).stdout.strip() or None
    except OSError:
        commit = None
    from arsnt import __version__
    text = json.dumps({"fixture": "geo-grid-quality", "core_version": __version__, "core_commit": commit,
                       "calls": calls}, indent=1, sort_keys=True) + "\n"
    with gzip.GzipFile(out, "wb", mtime=0) as f:
        f.write(text.encode())
    print(f"{len(calls)} calls recorded to {out}")


if __name__ == "__main__":
    record(Path(sys.argv[1]))
