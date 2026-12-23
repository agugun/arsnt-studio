"""Record Core's own review-API answers for Studio's G04/G05 tests (M0D.4, #141).

Needs ARSNT Core importable at #500 or later, and #502 for the crossplot click (`pip install -e <arsnt checkout>`);
Studio's CI never runs this, it replays the JSON.

Two models, each through Core's ReviewApp:
  imported  M0D.3's synthetic 3 x 2 x 2 grid through Core's real grid import (tools/record_geo_finding_fixture.py):
            layer 2 inactive, PORO 0.45 and PERMX 25,000 mD outliers; no cell geometry, so weight by cell only
  built     a model Core builds from its own synthetic tops and logs (tests/test_geo_modeler.py): pore-volume
            weight and log samples
For each: meta, the distributions view for every property and weight Core lists (log as Core defaults, and PERMX
also linear), the crossplot, and a click on one crossplot point. Temporary paths are replaced by <workspace>.
Usage: python tools/record_geo_distribution_fixture.py tests/fixtures/geo-distributions.json.gz
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent


def _finding_recorder():
    spec = importlib.util.spec_from_file_location("record_geo_finding_fixture", HERE / "record_geo_finding_fixture.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(tmp: Path):
    """The imported and the built model in scratch workspaces under tmp: ((cfg, vid), (cfg, vid))."""
    core_root = Path(__import__("arsnt").__file__).parents[1]
    sys.path.insert(0, str(core_root))
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo.pipeline import build_geo_model
    from tests.test_geo_modeler import SPEC, write_inputs          # Core's own synthetic geo inputs
    cfg_i, (vi, _v2) = _finding_recorder().build(tmp / "imported")
    b = tmp / "built"
    b.mkdir(parents=True)
    cfg_b = Config(database=b / "opm.db", file_store=b / "files")
    db.init_db(cfg_b.database)
    tops, logs = write_inputs(b)
    g = build_geo_model(cfg_b, tops=tops, logs=logs, spec=SPEC, name="SynthBuilt")
    if not g.get("ok"):
        raise SystemExit(f"Core refused the build: {g}")
    return (cfg_i, vi), (cfg_b, int(g["version_id"]))


def _cells_trace(fig):
    import base64

    import numpy as np
    t = next(t for t in fig["data"] if (t.get("meta") or {}).get("role") == "cells")
    vals = [np.frombuffer(base64.b64decode(v["bdata"]), dtype=v["dtype"]).tolist() if isinstance(v, dict) else v
            for v in (t["x"], t["y"])]
    return vals[0], vals[1], t["text"]


def record(out: Path):
    from arsnt.geo.review_app import ReviewApp
    calls = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        models = build(root)
        for name, (cfg, vid) in zip(("imported", "built"), models):
            app = ReviewApp(cfg, vid, token="T")

            def call(method, path, body=None):
                st, _, raw = app.handle(method, path, {"host": ""},
                                        json.dumps(body).encode() if body is not None else b"")
                calls.append({"model": name, "method": method, "path": path, "body": body, "status": st,
                              "response": json.loads(raw)})
                return json.loads(raw)

            meta = call("GET", f"/api/meta?version_id={vid}")
            call("GET", f"/api/comments?version_id={vid}")
            for kw in meta["keywords"]:
                for weight in meta["distributions"]["weights"]:
                    call("POST", "/api/view", {"spec": {"fig": "distributions", "version_id": vid, "kw": kw,
                                                        "weight": weight,
                                                        "log": kw in meta["distributions"]["log_keywords"]}})
            call("POST", "/api/view", {"spec": {"fig": "distributions", "version_id": vid, "kw": "PERMX",
                                                "weight": "cells", "log": False}})
            view = call("POST", "/api/view", {"spec": {"fig": "poroperm", "version_id": vid}})
            xs, ys, text = _cells_trace(view["figure"])
            n = min(1, len(text) - 1)
            call("POST", "/api/locate", {"spec": view["spec"], "role": "cells",
                                         "point": {"x": xs[n], "y": ys[n], "text": text[n]}})
            app.con.close()
        calls = json.loads(json.dumps(calls).replace(str(root), "<workspace>"))   # no temporary paths
    core_root = Path(__import__("arsnt").__file__).parents[1]
    try:
        commit = subprocess.run(["git", "-C", str(core_root), "rev-parse", "HEAD"], capture_output=True,
                                text=True).stdout.strip() or None
    except OSError:
        commit = None
    from arsnt import __version__
    text = json.dumps({"fixture": "geo-distributions", "core_version": __version__, "core_commit": commit,
                       "calls": calls}, indent=1, sort_keys=True) + "\n"
    import gzip
    with gzip.GzipFile(out, "wb", mtime=0) as f:
        f.write(text.encode())
    print(f"{len(calls)} calls recorded to {out}")


if __name__ == "__main__":
    record(Path(sys.argv[1]))
