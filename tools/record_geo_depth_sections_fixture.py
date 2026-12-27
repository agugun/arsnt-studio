"""Record Core's own review-API answers for Studio's imported-grid sections by depth and faults (M0D.14, #202;
G01/G02).

Needs ARSNT Core importable at agugun/arsnt#535 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every call in the fixture is
one Studio makes. Two models (tools/record_geo_grid_quality_fixture.py's builder):
  imported  Core's own synthetic corner-point grid (tests/grid_samples.py: 6 x 5 x 3, rotated, leaning pillars, a
            throw between i 3 and i 4, FAULTS 'F1' on the X face of i 3 for J 1-5, K 1-3 and again for J 1, K 1,
            MULTFLT 0.1) through Core's real grid import
  built     a model Core builds from its own synthetic tops and logs: layer depths, no faults
Steps, imported: layer maps of PORO layers 1 and 3; sections of PORO along x through cell (1, 2) and along y through
cell (1, 1); a click on the section along x at the middle of cell (4, 2, 1). Built: its first section. Temporary
paths are replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_depth_sections_fixture.py \
    tests/fixtures/geo-depth-sections.json.gz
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
sys.path.insert(0, str(TOOLS.parent))


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GQ = _load('gq_rec', 'record_geo_grid_quality_fixture.py')
FILTERS = _load('filters_rec', 'record_geo_filters_fixture.py')

STEPS = {
    'imported': [{'fig': 'layer_map', 'kw': 'PORO', 'layer': 1}, {'fig': 'layer_map', 'kw': 'PORO', 'layer': 3},
                 {'fig': 'section', 'kw': 'PORO', 'cell': [1, 2], 'along': 'x'},
                 {'fig': 'section', 'kw': 'PORO', 'cell': [1, 1], 'along': 'y'}],
    'built': [{'fig': 'section', 'kw': 'PORO', 'cell': [2, 2], 'along': 'x'}],
}


def build(tmp: Path) -> dict:
    models = GQ.build(tmp)
    return {k: models[k] for k in ('imported', 'built')}


def show(w, spec: dict):
    """A view as Studio's controls send it."""
    w._building_controls = True
    w.view_combo.setCurrentText(spec['fig'])
    w._building_controls = False
    w._rebuild_view_controls()
    w._restore_controls(w._checked_selection(spec, w._meta or {}, False))
    w._fetch_and_render_view()
    got = w._current_spec or {}
    if any(got.get(k) != v for k, v in spec.items()):
        raise SystemExit(f'Core answered {got} for {spec}')


def drive(w, name: str):
    for spec in STEPS[name]:
        show(w, spec)
    if name != 'imported':
        return
    show(w, STEPS['imported'][2])
    fig = w._core_figure
    if 'by depth' not in str(fig['layout']['title']['text']):
        raise SystemExit("Core drew the imported section by layer index (agugun/arsnt#535?)")
    main = fig['data'][0]
    x, depth = main['x'], main['y']
    col = 3                                                  # i 4: the first active depth bin of that column
    k = next(r for r, row in enumerate(main['z']) if row[col] is not None and row[col] == row[col])   # not NaN
    w._on_canvas_clicked('section', {'x': round(float(x[col])), 'y': round(float(depth[k])) + 2})


def record(out: Path):
    from PySide6.QtWidgets import QApplication
    from arsnt.geo.review_app import ReviewApp
    from arsnt_studio.workbench import NativeQCWorkbench
    QApplication.instance() or QApplication([])
    calls = []
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        for name, (cfg, vid) in build(root).items():
            app = ReviewApp(cfg, vid, token='T')
            w = NativeQCWorkbench()
            w.resize(1300, 860)
            w.show()
            w.set_active(True)
            w.attach_client(FILTERS.recording_client(app, name, calls), vid)
            drive(w, name)
            w.close()
            app.con.close()
        calls = json.loads(json.dumps(calls).replace(str(root), '<workspace>'))   # no temporary paths
    try:
        commit = subprocess.run(['git', '-C', str(Path(__import__('arsnt').__file__).parents[1]), 'rev-parse', 'HEAD'],
                                capture_output=True, text=True).stdout.strip() or None
    except OSError:
        commit = None
    from arsnt import __version__
    seen, unique = set(), []
    for c in calls:                                               # one answer per request
        key = json.dumps([c['model'], c['method'], c['path'], c['body']], sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique.append(c)
    text = json.dumps({'fixture': 'geo-depth-sections', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
