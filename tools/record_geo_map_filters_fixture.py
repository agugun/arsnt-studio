"""Record Core's own review-API answers for Studio's filtered maps, sections and profiles (M0D.10, #171).

Needs ARSNT Core importable at agugun/arsnt#520 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every spec in the fixture is
one Studio sends. #162's two models (tools/record_geo_tables_fixture.py):
  imported  Core's synthetic 6 x 5 x 3 corner-point grid: SATNUM 1 and 2, no zones, sections by layer index
  built     a model Core builds from its synthetic tops and logs: zones TopRes and MidRes, sections by depth
Steps: a layer map, a section and a profile with a filter set in the workbench's controls; a click on a cell the
filter leaves out; a layer the filter keeps nothing of. Temporary paths are replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_map_filters_fixture.py tests/fixtures/geo-map-filters.json.gz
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


TABLES = _load('tables_rec', 'record_geo_tables_fixture.py')
FILTERS = _load('filters_rec', 'record_geo_filters_fixture.py')


def build(tmp: Path) -> dict:
    return TABLES.build(tmp)


def check(w, fig: str, step: str):
    """A step Core answered without the filter, or without its left-out state, would make a fixture that tests
    nothing."""
    spec = w._current_spec or {}
    if spec.get('fig') != fig or not spec.get('filter'):
        raise SystemExit(f'{step}: Core echoed no filter on {fig} ({spec})')


def _view(w, fig: str, **controls):
    w.view_combo.setCurrentText(fig)
    for name, value in controls.items():
        box = w._arg_widgets[name]
        if hasattr(box, 'findText'):
            box.setCurrentText(str(value))
        else:
            box.setValue(value)


def drive(w, name: str, meta: dict, data: dict):
    """The workbench steps the tests replay."""
    from PySide6.QtCore import Qt
    from arsnt.geo import review_views as views
    if 'layer_map' not in meta['filter']['views']:
        raise SystemExit(f"Core's filter views lack the layer map: {meta['filter']['views']} (agugun/arsnt#520?)")
    if name == 'imported':
        _view(w, 'layer_map', kw='PORO', layer=2)
        w.filter_region_kw.setCurrentText('SATNUM')              # SATNUM 2: I 4-6 kept, I 1-3 left out
        w.filter_region_ids.item(1).setCheckState(Qt.Checked)
        check(w, 'layer_map', 'SATNUM 2 map')
        xs, ys = views.centres(data)                              # a click on cell (2, 3, 2): SATNUM 1, left out
        w._on_canvas_clicked('layer', {'x': float(xs[1]), 'y': float(ys[2])})
        _view(w, 'section', kw='PORO')
        check(w, 'section', 'SATNUM 2 section')
        _view(w, 'profile', kw='PORO')
        w.filter_layers_chk.setChecked(True)                      # layers 2-3 and SATNUM 2, down a SATNUM 2 column
        w.filter_first.setValue(2)
        w._arg_widgets['through'].setCurrentIndex(w._arg_widgets['through'].findData('cell'))
        w._arg_widgets['cell_i'].setValue(5)
        w._arg_widgets['cell_j'].setValue(2)
        check(w, 'profile', 'layers 2-3 profile')
        _view(w, 'layer_map', kw='PORO', layer=1)                 # layer 1 is outside layers 2-3: nothing kept
        check(w, 'layer_map', 'empty layer')
        w.clear_filter()
    else:
        zones = meta['filter']['zones']
        _view(w, 'section', kw='PORO')
        w.filter_zone.setCurrentText(zones[-1])                   # the last zone, on a section by depth
        check(w, 'section', 'zone section')
        _view(w, 'profile', kw='PORO')
        check(w, 'profile', 'zone profile')
        _view(w, 'layer_map', kw='PORO', layer=1)                 # layer 1 is in the first zone: nothing kept
        check(w, 'layer_map', 'zone map, empty')
        w.clear_filter()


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
            drive(w, name, w._meta, app.data(vid))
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
    text = json.dumps({'fixture': 'geo-map-filters', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
