"""Record Core's own review-API answers for Studio's property statistics table (M0D.12, #187).

Needs ARSNT Core importable at agugun/arsnt#526 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every spec in the fixture is
one Studio sends. #162's two models (tools/record_geo_tables_fixture.py):
  imported  Core's synthetic 6 x 5 x 3 corner-point grid: SATNUM 1 and 2, no zones, by cell only (no geometry)
  built     a model Core builds from its synthetic tops and logs: zones TopRes and MidRes, pore-volume weight
Steps: the table for the whole version and by SATNUM; by SATNUM with the filter on SATNUM 1 and 2 and layers 2-3, and
a SATNUM 2 row's histogram (the filter's region replaced by SATNUM 2, the layers kept); on the built model, the table by pore volume with a zone filter and a row's histogram. Temporary paths are
replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_property_stats_fixture.py \
    tests/fixtures/geo-property-stats.json.gz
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


def check(w, fig: str, step: str, **want):
    """A step Core answered with another view or spec would make a fixture that tests nothing."""
    spec = w._current_spec or {}
    if spec.get('fig') != fig or any(spec.get(k) != v for k, v in want.items()):
        raise SystemExit(f'{step}: Core echoed {spec}, not {fig} {want}')


def _view(w, fig: str, **controls):
    w.view_combo.setCurrentText(fig)
    for name, value in controls.items():
        box = w._arg_widgets[name]
        i = box.findData(value)
        box.setCurrentIndex(i if i >= 0 else box.findText(str(value)))


def _row(w, kw: str, rid=None) -> int:
    for n, r in enumerate(w._table_rows):
        if r.get('keyword') == kw and (rid is None or (r.get('region') or {}).get('id') == rid):
            return n
    raise SystemExit(f'no row {kw} {rid} in {[(r.get("keyword"), r.get("region")) for r in w._table_rows]}')


def drive(w, name: str, meta: dict, data: dict):
    """The workbench steps the tests replay."""
    from PySide6.QtCore import Qt
    if 'property_stats' not in meta.get('views', []):
        raise SystemExit(f"Core's views lack property_stats: {meta.get('views')} (agugun/arsnt#526?)")
    if name == 'imported':
        _view(w, 'property_stats')
        check(w, 'property_stats', 'whole version', weight='cells')
        _view(w, 'property_stats', by='SATNUM')
        check(w, 'property_stats', 'by SATNUM', by='SATNUM')
        w.filter_layers_chk.setChecked(True)                      # layers 2-3 and SATNUM 1 and 2
        w.filter_first.setValue(2)
        w.filter_region_kw.setCurrentText('SATNUM')
        w.filter_region_ids.item(0).setCheckState(Qt.Checked)
        w.filter_region_ids.item(1).setCheckState(Qt.Checked)
        check(w, 'property_stats', 'filtered', filter={'layers': [2, 3], 'region': {'kw': 'SATNUM', 'ids': [1, 2]}})
        w._on_geo_table_clicked(_row(w, 'PORO', 2), 0)            # a SATNUM 2 row: the region becomes SATNUM 2
        w.open_histogram_of_row()
        check(w, 'distributions', 'histogram of a region row', kw='PORO',
              filter={'layers': [2, 3], 'region': {'kw': 'SATNUM', 'ids': [2]}})
        w.clear_filter()
    else:
        zones = meta['filter']['zones']
        if 'pore_volume' not in (meta.get('distributions') or {}).get('weights', []):
            raise SystemExit('the built model has no pore-volume weight')
        _view(w, 'property_stats', weight='pore_volume')
        w.filter_zone.setCurrentText(zones[-1])
        check(w, 'property_stats', 'pore volume, zone', weight='pore_volume', filter={'zone': zones[-1]})
        w._on_geo_table_clicked(_row(w, 'PERMX'), 0)
        w.open_histogram_of_row()
        check(w, 'distributions', 'histogram of a row', kw='PERMX', weight='pore_volume', filter={'zone': zones[-1]})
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
    text = json.dumps({'fixture': 'geo-property-stats', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
