"""Record Core's own review-API answers for Studio's cell filter tests (M0D.8, #157).

Needs ARSNT Core importable at agugun/arsnt#514 or later (`pip install -e <arsnt checkout>`) and PySide6; Studio's CI
never runs this, it replays the JSON.

Studio's own workbench drives Core's ReviewApp in-process, so every spec in the fixture is one Studio sends: the
workbench's client calls ReviewApp.handle directly and each call is recorded. Two models, built by #146's recorder
(tools/record_geo_grid_quality_fixture.py):
  imported  Core's synthetic 6 x 5 x 3 corner-point grid through Core's grid import: SATNUM, no zones, no wells
  built     a model Core builds from its synthetic tops and logs: zones, wells, no region keyword
Steps: each statistics view as it opens, then filters set in the workbench's controls and carried across the views,
a filter that keeps no active cell, and a view that takes none. Temporary paths are replaced by <workspace>.
Usage: QT_QPA_PLATFORM=offscreen python tools/record_geo_filters_fixture.py tests/fixtures/geo-filters.json.gz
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

FILTER_VIEWS = ('distributions', 'poroperm', 'volumes', 'grid_quality')


def _grid_quality_recorder():
    spec = importlib.util.spec_from_file_location('gq_rec', TOOLS / 'record_geo_grid_quality_fixture.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(tmp: Path) -> dict:
    """{model: (cfg, version_id)}: #146's imported and built models."""
    models = _grid_quality_recorder().build(tmp)
    return {k: v for k, v in models.items() if k in ('imported', 'built')}


def follow_core_reads():
    """The workbench reads Core in the background (#214): a recorder drives it step by step, so each read it starts
    (directly or through a widget) is waited for before the next step, through the workbench's own background path."""
    from arsnt_studio.workbench import NativeQCWorkbench
    if getattr(NativeQCWorkbench, '_recorder_waits', False):
        return
    depth = {'n': 0}
    for name in ('reload_session', '_fetch_and_render_view', '_on_canvas_clicked'):
        original = getattr(NativeQCWorkbench, name)

        def waiting(self, *args, _original=original, **kwargs):
            out = _original(self, *args, **kwargs)
            if depth['n'] == 0:
                depth['n'] += 1
                try:
                    if not self.wait_for_core():
                        raise SystemExit('ARSNT Core did not answer the workbench in time')
                finally:
                    depth['n'] -= 1
            return out
        setattr(NativeQCWorkbench, name, waiting)
    NativeQCWorkbench._recorder_waits = True


def recording_client(app, model: str, calls: list):
    """A ReviewClient that asks Core's ReviewApp in-process and records each answer."""
    from arsnt_studio.review_client import ReviewClient, ReviewClientError
    follow_core_reads()

    class Recording(ReviewClient):
        def _request(self, method, path, payload=None, *, auth=False):
            st, _, raw = app.handle(method, path, {'host': '', 'X-Review-Token': 'T'},
                                    json.dumps(payload).encode() if payload is not None else b'')
            res = json.loads(raw)
            if not (method == 'POST' and path == '/api/comments'):       # Replay answers comments itself
                calls.append({'model': model, 'method': method, 'path': path, 'body': payload, 'status': st,
                              'response': res})
            if not isinstance(res, dict) or not res.get('ok'):
                raise ReviewClientError(str((res or {}).get('message')), refused=True)
            return res
    return Recording('http://127.0.0.1:1', 'T')


def check(w, step: str):
    """A step Core answered without a filter it was asked for would make a fixture that tests nothing."""
    spec = w._current_spec or {}
    if spec.get('fig') in FILTER_VIEWS and w._filter_spec() and not spec.get('filter'):
        raise SystemExit(f'{step}: Core echoed no filter for {spec}')


def drive(w, name: str, meta: dict):
    """The workbench steps the tests replay."""
    from PySide6.QtCore import Qt
    fm = meta['filter']
    for fig in FILTER_VIEWS:                                     # each view as it opens: no filter
        w.view_combo.setCurrentText(fig)
    if name == 'imported':
        ids = fm['region_ids']['SATNUM']
        w.view_combo.setCurrentText('distributions')
        w.filter_region_kw.setCurrentText('SATNUM')              # a keyword without an ID: nothing sent
        w.filter_region_ids.item(0).setCheckState(Qt.Checked)
        check(w, 'SATNUM first ID')
        for fig in ('poroperm', 'volumes', 'grid_quality', 'layer_map', 'distributions'):
            w.view_combo.setCurrentText(fig)                    # carried across views; not sent on a map
        w.filter_layers_chk.setChecked(True)                     # layers 1 to nz, then 2 to 3
        w.filter_first.setValue(2)
        w.filter_last.setValue(3)
        check(w, 'layers and SATNUM')
        w.filter_region_ids.item(1).setCheckState(Qt.Checked)
        w.filter_region_ids.item(0).setCheckState(Qt.Unchecked)
        w.view_combo.setCurrentText('volumes')
        w._arg_widgets['by'].setCurrentIndex(w._arg_widgets['by'].findData('SATNUM'))
        w.clear_filter()
        assert len(ids) == 2
    else:
        zones = fm['zones']
        w.view_combo.setCurrentText('distributions')
        w.filter_zone.setCurrentText(zones[0])
        check(w, 'first zone')
        for fig in ('poroperm', 'volumes', 'grid_quality'):
            w.view_combo.setCurrentText(fig)
        w.view_combo.setCurrentText('volumes')
        w._arg_widgets['by'].setCurrentIndex(w._arg_widgets['by'].findData('zone'))
        w.view_combo.setCurrentText('distributions')
        w.filter_layers_chk.setChecked(True)                     # every layer, then only the last: outside zone 1
        w.filter_first.setValue(fm['layers'])
        w.view_combo.setCurrentText('poroperm')
        w.view_combo.setCurrentText('grid_quality')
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
            w.attach_client(recording_client(app, name, calls), vid)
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
    text = json.dumps({'fixture': 'geo-filters', 'core_version': __version__, 'core_commit': commit,
                       'calls': unique}, indent=1, sort_keys=True) + '\n'
    with gzip.GzipFile(out, 'wb', mtime=0) as f:
        f.write(text.encode())
    print(f'{len(unique)} calls recorded to {out}')


if __name__ == '__main__':
    record(Path(sys.argv[1]))
