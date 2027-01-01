"""#332: live offscreen presentation invariance on a disposable adopted and initialized SPE1.

Real Flow and Core test templates (stand-in QC/test-only decisions); no human engineering UAT.
All presentation operations use real Studio views and Core readers. Export files are outside the
study. The negative control deliberately changes an accepted evidence file only in this disposable fixture.
"""
from __future__ import annotations

import csv
import json
import runpy
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

TOOLS = Path(__file__).resolve().parent
pair = runpy.run_path(str(TOOLS / 'verify-spe-run-pair.py'))
snapshot, git_head = pair['snapshot'], pair['git_head']


def unchanged(root, before, label):
    after = snapshot(root)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    assert not changed, (label, 'changed stored files', changed)


def verified_geo_copies(root, before, read_cells):
    """Only first-read copies matching original study bytes can join the snapshot (Core #544)."""
    import numpy as np

    sources = {digest: root / name for name, digest in before.items() if name.startswith('files/')}
    after = snapshot(root)
    copies = {}
    for name in after.keys() - before.keys():
        path = root / name
        assert path.parent == root / 'files/cache/geo-arrays' and path.suffix == '.npy', name
        assert path.stem in sources and not path.is_symlink(), name
        values = np.load(path, allow_pickle=False)
        assert values.ndim == 1 and values.dtype == np.float64, name
        np.testing.assert_array_equal(values, read_cells(sources[path.stem]))
        copies[name] = after[name]
    return copies


def state(cfg, deck_id):
    """Core's authoritative adopted case, run gate, readiness, and exact decision/task/audit rows."""
    from arsnt.core import db, readiness, studies
    from arsnt.deck import init_review

    with closing(db.connect(cfg.database)) as con:
        init_review.require(cfg, con, deck_id)
        decision = init_review.decided(cfg, con, deck_id)
        assert decision and decision['decision'] == 'accepted'
        case = studies.adopted(con, 'SPE1')
        assert all(case.get(k) and case[k]['current'] for k in ('fluid', 'geo', 'res', 'well', 'deck', 'run')), case
        assert case['deck']['deck_id'] == deck_id
        rows = {}
        for table in ('approvals', 'init_reviews', 'study_tasks', 'study_events', 'decks', 'runs'):
            rows[table] = [dict(r) for r in con.execute(f'SELECT * FROM {table} ORDER BY id')]
        return {'case': case, 'initialization': decision, 'readiness': readiness.study_readiness(cfg, con, 'SPE1'),
                'records': rows}


def wait_loaded(app, view, label):
    deadline = time.monotonic() + 120
    while view.loading:
        app.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError(f'{label}: stored read timed out')
        time.sleep(.005)
    app.processEvents()
    assert view._dataset is not None, f'{label}: real Core dataset did not load'
    return view._dataset


def select_other(combo):
    assert combo.count() > 1, 'Expected multiple actual choices'
    old = combo.currentIndex()
    combo.setCurrentIndex((old + 1) % combo.count())
    assert combo.currentIndex() != old


def zoom_and_theme(view):
    """Change actual native plot ranges and theme, then restore the original axes."""
    from arsnt_studio.plot_canvas import NativePlotCanvas
    plots = [canvas for canvas in view.findChildren(NativePlotCanvas) if canvas.view_ranges()]
    assert plots, 'Expected at least one plotted dataset, not an empty view'
    plot = plots[0]
    plot.reset_view()
    old = plot.view_ranges()
    zoom = [(x0 + .1*(x1-x0), x1 - .1*(x1-x0), y0, y1) for x0,x1,y0,y1 in old]
    assert zoom != old and plot.restore_ranges(zoom)
    assert plot.view_ranges() == zoom
    view.set_theme('dark')
    view.set_theme('light')
    plot.reset_view()
    assert plot.view_ranges() == old


def export_checked(writer, path):
    writer(path)
    with path.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.reader(stream))
    assert len(rows) > 1 and all(len(r) == len(rows[0]) for r in rows), path.name
    return len(rows) - 1


def geo_interactions(cfg, vid):
    """Drive the native workbench against Core's actual in-process ReviewApp (not a replay)."""
    from arsnt.geo.review_app import ReviewApp
    from arsnt_studio.review_client import ReviewClient, ReviewClientError
    from arsnt_studio.workbench import NativeQCWorkbench

    core = ReviewApp(cfg, vid, token='T', can_decide=False)
    requests = []
    class ReadClient(ReviewClient):
        def _request(self, method, path, payload=None, *, auth=False):
            key = (method, urlsplit(path).path)
            assert key in {('GET', '/api/meta'), ('GET', '/api/comments'), ('GET', '/api/diff'),
                           ('POST', '/api/view'), ('POST', '/api/locate')}, key
            status, _, raw = core.handle(method, path, {'host': '', 'X-Review-Token': 'T'},
                                         json.dumps(payload).encode() if payload is not None else b'')
            result = json.loads(raw)
            if status != 200 or not isinstance(result, dict) or not result.get('ok'):
                raise ReviewClientError(str(result), refused=True)
            requests.append(key)
            return result

    w = NativeQCWorkbench()
    try:
        w.resize(1200, 800)
        w.show()
        w.set_active(True)
        w.attach_client(ReadClient('http://127.0.0.1:1', 'T'), vid)
        assert w.wait_for_core() and w._meta
        w.view_combo.setCurrentText('distributions')
        assert w.view_combo.currentText() == 'distributions' and w.wait_for_core()
        assert w._core_figure and w._current_spec['fig'] == 'distributions'
        w.filter_layers_chk.setChecked(True)
        assert w.wait_for_core()
        w.filter_first.setValue(2)
        assert w.wait_for_core()
        assert w._current_spec['filter']['layers'][0] == 2 and w._core_figure
        zoom_and_theme(w)
        w.clear_filter()
        assert w.wait_for_core() and not w._current_spec.get('filter')
        w.view_combo.setCurrentText('layer_map')
        assert w.wait_for_core() and w._core_figure and w._current_spec['fig'] == 'layer_map'
        assert ('POST', '/api/view') in requests
        return len(requests)
    finally:
        w.wait_for_core()
        w.stop_workbench()
        w.close()
        core.reviewer.con.close()
        core.con.close()


def check(root, output, cfg, config, deck_id):
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    from arsnt.core import db
    from arsnt.core.errors import ToolError
    from arsnt.deck import init_review, init_view
    from arsnt_studio.backend import Connection, StudyReader
    from arsnt_studio.fluid_view import FluidStoredView
    from arsnt_studio.rock_view import RockStoredView
    from arsnt_studio.well_view import NativeWellQCView
    from arsnt_studio.init_view import NativeInitQCView
    from arsnt_studio.sim_view import NativeSimQCView
    from arsnt_studio.study_readiness import StudyReadinessPage

    # Complete the normal Core study run so the stored run is also the adopted run, not a disconnected fixture.
    completed = subprocess.run(
        [sys.executable, '-c', 'import sys; from arsnt.cli import main; main(sys.argv[1:])',
         '--config', str(config), 'study', 'run', 'SPE1'], cwd=root, text=True, capture_output=True, timeout=240)
    assert completed.returncode == 0, (completed.stdout, completed.stderr)
    start = state(cfg, deck_id)
    case = start['case']
    run_id = case['run']['run_id']
    assert any(r['id'] == run_id and r['status'] == 'stored' for r in start['records']['runs'])
    connection = Connection.load(config)
    app = QApplication.instance() or QApplication([])
    before = snapshot(root)
    output.mkdir()
    results = {}
    def checkpoint(label):
        assert QThreadPool.globalInstance().waitForDone(120000), 'Stored reader did not finish'
        app.processEvents()
        assert state(cfg, deck_id) == start, f'{label}: engineering identity/readiness/records changed'
        unchanged(root, before, label)

    from arsnt.validators._util import read_cells
    geo_id = case['geo']['version_id']
    geo_interactions(cfg, geo_id)
    copies = verified_geo_copies(root, before, read_cells)
    before.update(copies)
    checkpoint('first geo read')
    results['verified_geo_copies'] = len(copies)
    geo_calls = geo_interactions(cfg, geo_id)
    checkpoint('geo'); results['geo_read_requests'] = geo_calls

    for kind, view_cls in (('fluid', FluidStoredView), ('res', RockStoredView), ('well', NativeWellQCView),
                           ('deck', NativeInitQCView), ('run', NativeSimQCView)):
        vid = case[kind]['deck_id' if kind == 'deck' else 'run_id' if kind == 'run' else 'version_id']
        view = view_cls()
        view.resize(1200, 800)
        view.show()
        try:
            view.load(connection, vid)
            data = wait_loaded(app, view, kind)
            if kind in ('fluid', 'res'):
                assert data['revision']['id'] == vid and data['revision']['status'] == 'approved'
                zoom_and_theme(view)
                select_other(view.table_combo)
            elif kind == 'well':
                assert data['revision']['version_id'] == vid
                zoom_and_theme(view)
                select_other(view.well_combo)
                results['well_csv_rows'] = export_checked(view.export_wells_csv, output/'wells.csv')
            elif kind == 'deck':
                assert data['deck']['id'] == vid
                identity = view.decision_identity()
                assert identity and identity[:2] == (connection, vid)
                zoom_and_theme(view)
                view.only_flagged_check.setChecked(True)
                assert view.only_flagged_check.isChecked()
                results['fip_csv_rows'] = export_checked(view.export_fip_csv, output/'fip.csv')
                assert view.decision_identity() == identity
            else:
                assert data['run']['id'] == vid
                view.scope_combo.setCurrentText('well')
                assert view.scope_combo.currentText() == 'well'
                select_other(view.vector_combo)
                choice = next(view.vector_combo.itemText(i) for i in range(view.vector_combo.count())
                              if i != view.vector_combo.currentIndex())
                view.add_overlay(choice)
                assert len(view.active_vectors()) >= 2
                zoom_and_theme(view)
                results['run_csv_rows'] = export_checked(view.export_active_csv, output/'run.csv')
                view.clear_overlays()
                assert len(view.active_vectors()) == 1
            view.refresh()
            wait_loaded(app, view, kind + ' refresh')
            if kind == 'deck':
                assert view.decision_identity() == identity
        finally:
            view.close()
        checkpoint(kind)
        results[kind] = 'unchanged'

    page = StudyReadinessPage()
    page.set_data(StudyReader(connection).read_study_readiness('SPE1'))
    for kind in ('geo', 'fluid', 'res', 'well', 'reservoir'):
        assert page.select_component(kind)
    page.close()
    checkpoint('readiness')
    results['readiness'] = 'unchanged'

    # Negative control: change actual accepted initialization evidence, not a display setting.
    with closing(db.connect(cfg.database)) as con:
        path = init_view.folder_of(cfg, con, deck_id) / 'init_view.json'
        assert path.resolve().is_relative_to(root.resolve())
        raw = path.read_bytes()
        changed = json.loads(raw)
        assert isinstance(changed['in_place']['FOIP'], (float, int))
        changed['in_place']['FOIP'] += 1
        path.write_text(json.dumps(changed), encoding='utf-8')
        try:
            try:
                init_review.require(cfg, con, deck_id)
            except ToolError as exc:
                assert 'accepted' in exc.message and 'accept it again' in exc.message, exc.message
            else:
                raise AssertionError('Changed engineering evidence must refuse the existing initialization gate')
        finally:
            path.write_bytes(raw)
    checkpoint('negative-control restoration')
    return {**results, 'fixture': 'SPE1', 'negative_control': 'refused', 'adopted_case': 'unchanged',
            'accepted_initialization': 'unchanged', 'stored_run': 'unchanged', 'read_only': True,
            'engineering_acceptance': 'not_evaluated'}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', required=True, type=Path)
    parser.add_argument('--core-sha', required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Do not disable Python assertions')
    core, studio = args.core.resolve(strict=True), TOOLS.parent
    assert git_head(core) == args.core_sha
    for repo in (core, studio):
        assert not subprocess.check_output(['git', '-C', str(repo), 'status', '--porcelain', '--untracked-files=no'],
                                           text=True).strip()
    import arsnt
    import arsnt_studio
    assert Path(arsnt.__file__).resolve().is_relative_to(core)
    assert Path(arsnt_studio.__file__).resolve().is_relative_to(studio)
    sys.path.insert(0, str(core))
    from tests import spe1_template
    with tempfile.TemporaryDirectory(prefix='arsnt-presentation-') as temp:
        root = Path(temp) / 'study'
        cfg, config, deck_id = pair['workspace'](root, spe1_template._build)
        print(json.dumps({'core': git_head(core), 'studio': git_head(studio),
                          **check(root, Path(temp)/'exports', cfg, config, deck_id)}, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
