"""Record Core's own review-API answers for Studio's comment-to-view navigation tests (M0D.2, #135).

Needs ARSNT Core importable (`pip install -e <arsnt checkout>`); Studio's CI never runs this, it replays the JSON.

The synthetic 2x2x2 model of tools/record_geo_section_fixture.py (v1 PORO, PERMX, ACTNUM with cell (2, 2, 2)
inactive; v2 PORO only), with review comments posted on v1 through Core's ReviewApp, as Studio posts them:
  1  the inactive cell (2, 2, 2) PORO, made on the PORO layer-2 map
  2  cell (1, 2, 1) PERMX, made on the PERMX section along J through column I 1
  3  the model in general, with no view
For each version: GET /api/meta and /api/comments (Core lists every version's comments of the model), POST
/api/view for every layer map and I/J section (v1's with Core's comment pins drawn), and POST /api/locate for a
click on each pin. Usage: python tools/record_geo_comment_fixture.py tests/fixtures/geo-comments-2x2x2.json.gz
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

_spec = importlib.util.spec_from_file_location("record_geo_section_fixture",
                                               Path(__file__).with_name("record_geo_section_fixture.py"))
_sections = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sections)
build = _sections.build

COMMENTS = (
    {"comment": "Inactive cell: confirm the pinch-out is intended", "severity": "question",
     "anchor": {"cell": [2, 2, 2], "kw": "PORO"},
     "view": {"fig": "layer_map", "kw": "PORO", "layer": 2, "log": False}},
    {"comment": "PERMX jumps by an order of magnitude between layers here", "severity": "change",
     "anchor": {"cell": [1, 2, 1], "kw": "PERMX"},
     "view": {"fig": "section", "kw": "PERMX", "along": "y", "cell": [1, 2], "log": False}},
    {"comment": "General: layer thickness is uniform; check against the structural model", "severity": "question",
     "anchor": {}, "view": None},
)


def post_comments(app, vid: int) -> list[int]:
    ids = []
    for c in COMMENTS:
        body = {"version_id": vid, **c}
        st, _, raw = app.handle("POST", "/api/comments", {"host": "", "X-Review-Token": "T"},
                                json.dumps(body).encode())
        r = json.loads(raw)
        if st != 200:
            raise SystemExit(f"Core refused comment {c['comment']!r}: {r}")
        ids.append(int(r["feedback"]["id"]) if isinstance(r.get("feedback"), dict) else int(r.get("id")))
    return ids


def record(out: Path):
    from arsnt.geo.review_app import ReviewApp
    with tempfile.TemporaryDirectory() as t:
        cfg, (v1, v2) = build(Path(t))
        calls = []

        def call(app, method, path, body=None):
            st, _, raw = app.handle(method, path, {"host": ""}, json.dumps(body).encode() if body is not None else b"")
            calls.append({"method": method, "path": path, "body": body, "status": st, "response": json.loads(raw)})
            return json.loads(raw)

        app = ReviewApp(cfg, v1, token="T")
        ids = post_comments(app, v1)
        app.con.close()
        for vid in (v1, v2):
            app = ReviewApp(cfg, vid, token="T")
            meta = call(app, "GET", f"/api/meta?version_id={vid}")
            call(app, "GET", f"/api/comments?version_id={vid}")
            for kw in meta["keywords"]:
                for layer in (1, 2):
                    spec = {"fig": "layer_map", "version_id": vid, "kw": kw, "layer": layer, "log": False}
                    fig = call(app, "POST", "/api/view", {"spec": spec})["figure"]
                    pins = [tr for tr in fig["data"] if (tr.get("meta") or {}).get("role") == "pins"]
                    for tr in pins:                                   # a click on each pin Core drew
                        for x, y, text in zip(tr["x"], tr["y"], tr["text"]):
                            call(app, "POST", "/api/locate", {"spec": spec, "role": "pins",
                                                              "point": {"x": x, "y": y, "text": text}})
                for along in ("x", "y"):
                    for i in (1, 2):
                        for j in (1, 2):
                            call(app, "POST", "/api/view", {"spec": {"fig": "section", "version_id": vid, "kw": kw,
                                                                     "along": along, "cell": [i, j], "log": False}})
            app.con.close()
    try:
        core = subprocess.run(["git", "-C", str(Path(__import__("arsnt").__file__).parents[1]), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip() or None
    except OSError:
        core = None
    from arsnt import __version__
    text = json.dumps({"fixture": "geo-comments-2x2x2", "core_version": __version__, "core_commit": core,
                       "versions": [v1, v2], "comment_ids": ids, "calls": calls}, indent=1, sort_keys=True) + "\n"
    if out.suffix == ".gz":
        import gzip
        with gzip.GzipFile(out, "wb", mtime=0) as f:        # reproducible bytes for the same answers
            f.write(text.encode())
    else:
        out.write_text(text)
    print(f"{len(calls)} calls recorded to {out} (comments {ids})")


if __name__ == "__main__":
    record(Path(sys.argv[1]))
