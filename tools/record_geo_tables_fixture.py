"""Record Core's own review-API answers for Studio's grid summary and cell table tests (M0D.9, #162).

Needs ARSNT Core importable at agugun/arsnt#516 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process (#157's recording client), so every spec in the fixture is
one Studio sends. Two models:
  imported  Core's synthetic 6 x 5 x 3 corner-point grid through Core's grid import, with MAPAXES: inactive cells,
            SATNUM, no zones, no wells
  built     a model Core builds from its synthetic tops and logs (#146's recorder): zones, wells
Steps: the grid summary; the cell table, paged, resized, gone to a cell, filtered; a row pinned and the layer map at
its layer. Temporary paths are replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_tables_fixture.py tests/fixtures/geo-tables.json.gz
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


def build(tmp: Path) -> dict:
    """{model: (cfg, version_id)}: the imported grid with MAPAXES, and #146's built model."""
    sys.path.insert(0, str(GQ._core_root()))
    from arsnt.core import db
    from arsnt.core.config import Config
    from arsnt.geo import grid_import as gi
    from tests import grid_samples as gs                          # Core's own synthetic corner-point grid
    d = tmp / 'imported'
    d.mkdir(parents=True)
    cfg = Config(database=d / 'opm.db', file_store=d / 'files')
    db.init_db(cfg.database)
    r = gi.import_geo_model(cfg, gs.write_grdecl(cfg.file_store / 'inbox' / 'grid', mapaxes=True),
                            name='SynthImported')
    if not r.get('ok'):
        raise SystemExit(f'Core refused the import: {r}')
    return {'imported': (cfg, int(r['version_id'])), 'built': GQ.build(tmp / 'gq')['built']}


def check(w, fig: str, step: str):
    """A step Core answered with a figure, or without rows, would make a fixture that tests nothing."""
    spec = w._current_spec or {}
    if spec.get('fig') != fig or w.viz_stack.currentWidget() is not w.table_page:
        raise SystemExit(f'{step}: Core did not answer the {fig} table ({spec})')


def drive(w, name: str, meta: dict):
    """The workbench steps the tests replay."""
    from PySide6.QtCore import Qt
    if 'cells' not in meta['views'] or 'grid_summary' not in meta['views']:
        raise SystemExit(f'Core lists no table views: {meta["views"]} (agugun/arsnt#516 not merged?)')
    w.view_combo.setCurrentText('grid_summary')
    check(w, 'grid_summary', 'summary')
    w.view_combo.setCurrentText('cells')                         # the first page, Core's 200 rows
    check(w, 'cells', 'first page')
    if name == 'imported':
        w.cells_limit.setValue(10)                               # 10 rows, then the next two pages and back
        w.cells_page(1)
        w.cells_page(1)
        w.cells_page(-1)
        w.cells_go_i.setValue(1)                                 # an inactive cell's page
        w.cells_go_j.setValue(1)
        w.cells_go_k.setValue(3)
        w.go_to_cell()
        check(w, 'cells', 'go to cell')
        w.filter_region_kw.setCurrentText('SATNUM')              # SATNUM's first ID, from the first page
        w.filter_region_ids.item(0).setCheckState(Qt.Checked)
        if not (w._current_spec or {}).get('filter'):
            raise SystemExit('Core echoed no filter on the cell table')
        w.clear_filter()
        w.cells_go_i.setValue(2)                                 # an active cell in layer 2: its row pinned, then
        w.cells_go_j.setValue(3)                                 # the layer map at its layer
        w.cells_go_k.setValue(2)
        w.go_to_cell()
        row = next(n for n, r in enumerate(w._table_rows) if r['ijk'] == [2, 3, 2])
        if not w._table_rows[row]['active']:
            raise SystemExit('cell (2, 3, 2) is inactive in Core\'s synthetic grid')
        w._on_geo_table_clicked(row, 0)
        w.open_layer_map_through_anchor()
    else:
        w.filter_zone.setCurrentText(meta['filter']['zones'][-1])   # the last zone's cells
        check(w, 'cells', 'zone filter')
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
            drive(w, name, w._meta)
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
    text = json.dumps({'fixture': 'geo-tables', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
