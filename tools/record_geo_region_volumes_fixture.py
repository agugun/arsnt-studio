"""Record Core's own review-API answers for Studio's G07/G08 tests (M0D.5, #143).

Needs ARSNT Core importable at agugun/arsnt#504 or later (`pip install -e <arsnt checkout>`); Studio's CI never runs
this, it replays the JSON.

Two models, each through Core's ReviewApp:
  imported  Core's own synthetic corner-point grid (tests/grid_samples.py: 6 x 5 x 3, rotated, a faulted block,
            2 inactive cells, two SATNUM regions) through Core's real grid import, twice: versions 1 and 2 of the
            same model, for a comparison
  built     a model Core builds from its own synthetic tops and logs (tests/test_geo_modeler.py): volumes by zone
For each: meta, comments, the volumes view by every grouping Core lists; for the imported grid also version 2's meta,
the comparison of version 2 with version 1 by every grouping, the SATNUM layer map and section, and a click on a
volume bar. Temporary paths are replaced by <workspace>. Every call carries its model: both models' first version
has id 1.
Usage: python tools/record_geo_region_volumes_fixture.py tests/fixtures/geo-region-volumes.json.gz
"""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def _core_root() -> Path:
    return Path(__import__("arsnt").__file__).parents[1]


def build(tmp: Path):
    """The imported grid (two versions) and the built model in scratch workspaces under tmp:
    ((cfg, v1, v2), (cfg, vid))."""
    sys.path.insert(0, str(_core_root()))
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo import grid_import as gi
    from arsnt.geo.pipeline import build_geo_model
    from tests import grid_samples as gs                          # Core's own synthetic corner-point grid
    from tests.test_geo_modeler import SPEC, write_inputs          # Core's own synthetic geo inputs
    out = []
    for name in ("imported", "built"):
        d = tmp / name
        d.mkdir(parents=True)
        cfg = Config(database=d / "opm.db", file_store=d / "files")
        db.init_db(cfg.database)
        out.append(cfg)
    cfg_i, cfg_b = out
    files = gs.write_grdecl(cfg_i.file_store / "inbox" / "grid")
    v = [gi.import_geo_model(cfg_i, files, name="SynthImported") for _ in range(2)]
    if not all(r.get("ok") for r in v):
        raise SystemExit(f"Core refused the import: {v}")
    tops, logs = write_inputs(tmp / "built")
    g = build_geo_model(cfg_b, tops=tops, logs=logs, spec=SPEC, name="SynthBuilt")
    if not g.get("ok"):
        raise SystemExit(f"Core refused the build: {g}")
    return (cfg_i, int(v[0]["version_id"]), int(v[1]["version_id"])), (cfg_b, int(g["version_id"]))


def record(out: Path):
    from arsnt.geo.review_app import ReviewApp
    calls = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        (cfg_i, v1, v2), (cfg_b, vb) = build(root)
        for name, cfg, vid in (("imported", cfg_i, v1), ("built", cfg_b, vb)):
            app = ReviewApp(cfg, vid, token="T")

            def call(method, path, body=None):
                st, _, raw = app.handle(method, path, {"host": ""},
                                        json.dumps(body).encode() if body is not None else b"")
                calls.append({"model": name, "method": method, "path": path, "body": body, "status": st,
                              "response": json.loads(raw)})
                return json.loads(raw)

            meta = call("GET", f"/api/meta?version_id={vid}")
            call("GET", f"/api/comments?version_id={vid}")
            for by in meta["volumes"]["by"]:
                call("POST", "/api/view", {"spec": {"fig": "volumes", "version_id": vid, "by": by}})
            if name == "imported":
                m2 = call("GET", f"/api/meta?version_id={v2}")
                call("GET", f"/api/comments?version_id={v2}")
                for by in m2["volumes"]["by"]:
                    call("POST", "/api/view", {"spec": {"fig": "volumes", "version_id": v2, "by": by}})
                    call("POST", "/api/view", {"spec": {"fig": "volumes", "version_id": v2, "by": by,
                                                        "base_version_id": v1}})
                for kw in meta["regions"]:
                    call("POST", "/api/view", {"spec": {"fig": "layer_map", "version_id": vid, "kw": kw, "layer": 1,
                                                        "log": False}})
                    call("POST", "/api/view", {"spec": {"fig": "section", "version_id": vid, "kw": kw, "along": "x",
                                                        "cell": [1, 1], "log": False}})
                spec = {"fig": "volumes", "version_id": vid, "by": "layer"}
                call("POST", "/api/locate", {"spec": spec, "role": "volumes", "point": {"x": 2, "y": 1, "text": "2"}})
                spec = {"fig": "volumes", "version_id": vid, "by": "SATNUM"}
                call("POST", "/api/locate", {"spec": spec, "role": "volumes", "point": {"x": 1, "y": 1, "text": "1"}})
            app.con.close()
        calls = json.loads(json.dumps(calls).replace(str(root), "<workspace>"))   # no temporary paths
    try:
        commit = subprocess.run(["git", "-C", str(_core_root()), "rev-parse", "HEAD"], capture_output=True,
                                text=True).stdout.strip() or None
    except OSError:
        commit = None
    from arsnt import __version__
    text = json.dumps({"fixture": "geo-region-volumes", "core_version": __version__, "core_commit": commit,
                       "calls": calls}, indent=1, sort_keys=True) + "\n"
    with gzip.GzipFile(out, "wb", mtime=0) as f:
        f.write(text.encode())
    print(f"{len(calls)} calls recorded to {out}")


if __name__ == "__main__":
    record(Path(sys.argv[1]))
