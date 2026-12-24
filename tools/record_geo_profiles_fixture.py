"""Record Core's own review-API answers for Studio's G06 tests (M0D.7, #151).

Needs ARSNT Core importable at agugun/arsnt#509 or later (`pip install -e <arsnt checkout>`); Studio's CI never runs
this, it replays the JSON.

Three models, each through Core's ReviewApp:
  imported  Core's own synthetic corner-point grid (tests/grid_samples.py: 6 x 5 x 3, 2 inactive cells in layer 3,
            two SATNUM regions) through Core's real grid import: no wells
  flagged   #146's 4 x 3 x 3 grid (tools/record_geo_grid_quality_fixture.py): an inverted, a collapsed, an inactive
            pinched-out and a thin cell
  built     a model Core builds from its own synthetic tops and logs (tests/test_geo_modeler.py): wells, zones, logs
For each: meta, comments and the profiles Studio's controls send (column or well, a property, log off), with a click
on a profile step. Temporary paths are replaced by <workspace>. Every call carries its model: each model's first
version has id 1.
Usage: python tools/record_geo_profiles_fixture.py tests/fixtures/geo-profiles.json.gz
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).parent


def _grid_quality_recorder():
    spec = importlib.util.spec_from_file_location("gq_rec", TOOLS / "record_geo_grid_quality_fixture.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(tmp: Path) -> dict:
    """{model: (cfg, version_id)} in scratch workspaces under tmp (#146's builder: the same three models)."""
    return _grid_quality_recorder().build(tmp)


def specs(name: str, meta: dict) -> list[dict]:
    """The profiles recorded for a model: Studio's default (first property, log off, first well or the middle
    column, as its controls start) and the ones the tests ask for."""
    kw0 = meta["keywords"][0]
    nx, ny = meta["grid"][:2]
    mid = [nx // 2 + 1, ny // 2 + 1]
    out = []
    if name == "imported":
        out += [{"kw": kw0, "column": mid}, {"kw": "PORO", "column": [1, 1]}, {"kw": "PORO", "column": mid},
                {"kw": "SATNUM", "column": [1, 1]}]
    elif name == "flagged":
        out += [{"kw": kw0, "column": mid}] + [{"kw": "PORO", "column": c} for c in ([1, 1], [2, 1], [3, 2], [4, 3])]
    else:
        wells = sorted(meta["wells"])
        out += [{"kw": kw0, "well": wells[0]}] + [{"kw": "PORO", "well": w} for w in wells]
        out += [{"kw": "PORO", "column": [1, 1]}]
    return [{"fig": "profile", "version_id": 1, "log": False, **s} for s in out]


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
            for s in specs(name, meta):
                res = call("POST", "/api/view", {"spec": s})
                if res.get("spec") and res["spec"] != s:             # Core's echo, as Studio sends it back
                    call("POST", "/api/view", {"spec": res["spec"]})
            first = specs(name, meta)[1 if name != "built" else 0]
            res = next(c["response"] for c in calls if c["model"] == name and c["path"] == "/api/view"
                       and c["body"]["spec"] == first)
            row = next(r for r in res["stats"]["rows"] if r["state"] == "value")
            call("POST", "/api/locate", {"spec": res["spec"], "role": "profile",
                                         "point": {"x": row["value"], "y": round((row["top"] + row["base"]) / 2)}})
            app.con.close()
        calls = json.loads(json.dumps(calls).replace(str(root), "<workspace>"))   # no temporary paths
    try:
        commit = subprocess.run(["git", "-C", str(Path(__import__("arsnt").__file__).parents[1]), "rev-parse", "HEAD"],
                                capture_output=True, text=True).stdout.strip() or None
    except OSError:
        commit = None
    from arsnt import __version__
    text = json.dumps({"fixture": "geo-profiles", "core_version": __version__, "core_commit": commit,
                       "calls": calls}, indent=1, sort_keys=True) + "\n"
    with gzip.GzipFile(out, "wb", mtime=0) as f:
        f.write(text.encode())
    print(f"{len(calls)} calls recorded to {out}")


if __name__ == "__main__":
    record(Path(sys.argv[1]))
