"""Record Core's own review-API answers for Studio's imported-grid layer maps in map coordinates (M0D.15, #208; G01).

Needs ARSNT Core importable at agugun/arsnt#540 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every call in the fixture is
one Studio makes. Two models (tools/record_geo_grid_quality_fixture.py's builder):
  imported  Core's own synthetic corner-point grid (tests/grid_samples.py: 6 x 5 x 3, i axis 30 degrees from east,
            leaning pillars, a throw between i 3 and i 4, cells (1, 1, 3) and (2, 1, 3) inactive, FAULTS 'F1' on the
            X face of i 3, MULTFLT 0.1, SATNUM 1 for i 1-3 and 2 for i 4-6) through Core's real grid import
  built     a model Core builds from its own synthetic tops and logs: no map choice
Steps, imported: layer maps in map coordinates of PORO layers 1 and 3 and SATNUM layer 1, PORO layer 1 with the cell
filter on SATNUM 2, and the index map of PORO layer 1; clicks at the centre of cell (4, 2, 1) on the map and of cell
(1, 1, 1) on the filtered map (left out). Built: its first layer map. Temporary paths are replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_map_layer_fixture.py tests/fixtures/geo-map-layer.json.gz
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

MAP = {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1, 'axes': 'map'}
FILTERED = {**MAP, 'filter': {'region': {'kw': 'SATNUM', 'ids': [2]}}}
STEPS = {
    'imported': [MAP, {**MAP, 'layer': 3}, {**MAP, 'kw': 'SATNUM'}, FILTERED,
                 {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1}],
    'built': [{'fig': 'layer_map', 'kw': 'PORO', 'layer': 1}],
}


def centre(fig: dict, role: str, n: int) -> dict:
    """The mean of cell n's four vertices in Core's mesh of that role (Core draws four per cell, row by row)."""
    tr = next(t for t in fig['data'] if (t.get('meta') or {}).get('role') == role)
    xs, ys = tr['x'][4 * n:4 * n + 4], tr['y'][4 * n:4 * n + 4]
    return {'x': round(sum(xs) / 4), 'y': round(sum(ys) / 4)}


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
    if 'map' not in (w._meta.get('layer_map_axes') or []):
        raise SystemExit("Core offers no map coordinates (agugun/arsnt#540?)")
    show(w, MAP)
    w._on_canvas_clicked('layer', centre(w._core_figure, 'layer', 1 * 6 + 3))     # cell (4, 2, 1): row j 2, i 4
    show(w, FILTERED)
    w._on_canvas_clicked('filtered_out', centre(w._core_figure, 'filtered_out', 0))   # (1, 1, 1): SATNUM 1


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
    text = json.dumps({'fixture': 'geo-map-layer', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
