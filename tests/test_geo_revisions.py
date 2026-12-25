"""Core's revision comparison and the diff map's changed cells in the workbench (M0D.11, #179; agugun/arsnt#524).

Core's own answers (tools/record_geo_revisions_fixture.py, Core 6b00984), recorded by driving this workbench against
Core's live ReviewApp, so every spec is one Studio sends. The workbench is on each model's v2:
  imported  Core's synthetic 6x5x3 grid imported twice: v2 has cell (4, 3, 2) inactive, PORO + 0.01 in layer 3 and
            SATNUM 1 -> 2 at (1, 1, 1)
  built     Core's built model: v2 rebuilt with kv/kh 0.05 (PERMZ changes), v3 with other layering (refused)
Studio shows Core's rows and numbers as Core gives them: it compares nothing itself.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest

from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-revisions.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'


def _replay(model):
    r = Replay(FIXTURE)
    r.calls = [c for c in r.calls if c['model'] == model]
    return r


@pytest.fixture
def imported():
    r = _replay('imported')
    yield r
    r.close()


@pytest.fixture
def built():
    r = _replay('built')
    yield r
    r.close()


def _workbench(qtbot, core, vid=2):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1300, 860)
    w.show()
    w.set_active(True)
    w.attach_client(core.client, vid)
    return w


def _compare(w, base=1):
    w.view_combo.setCurrentText('revision_compare')
    box = w._arg_widgets['base_version_id']
    box.setCurrentIndex(box.findData(base))


def _table(w):
    t = w.geo_table
    return [[t.item(r, c).text() if t.item(r, c) else '' for c in range(t.columnCount())] for r in range(t.rowCount())]


def _row(w, kw):
    return next(n for n, r in enumerate(w._table_rows) if r.get('keyword') == kw)


def test_the_table_is_cores_rows(qtbot, imported):
    w = _workbench(qtbot, imported)
    _compare(w)
    assert imported.views()[-1] == {'fig': 'revision_compare', 'version_id': 2, 'base_version_id': 1}
    assert w.viz_stack.currentWidget() is w.table_page and w._current_spec['fig'] == 'revision_compare'
    assert w.table_title.text() == 'Revision comparison (Core): v2 against v1, cell for cell'
    rows = {r[0]: r for r in _table(w)}
    assert [w.geo_table.horizontalHeaderItem(c).text() for c in range(10)] == w.REVISION_HEADS
    assert rows['PORO'][1:7] == ['property', '87', '28', '59', '0', '28']        # layer 3's 28 active cells
    assert rows['PORO'][7] == rows['PORO'][9] == '0.01'
    assert rows['SATNUM'][1:6] == ['region', '87', '1', '86', '0'] and rows['SATNUM'][6:] == ['', '', '', '']
    assert 'region keyword' in w.geo_table.item(_row(w, 'SATNUM'), 6).toolTip()
    assert rows['PERMX'][3] == '0' and rows['PERMX'][6] == ''
    notes = w.table_notes.text().splitlines()
    assert notes[0] == 'Active cells: in both 87 · only in this version 0 · only in the base 1 · in neither 2'
    assert notes[1].startswith('Changed: two values are equal when they agree to 5 significant digits')
    assert 'Unit: not recorded by Core' in notes and w.revision_bar.isVisibleTo(w)
    assert not w.diff_map_btn.isEnabled()
    assert w.basis_label.text() == 'Table view: rows as Core gives them (no plot)'


def test_a_row_opens_its_diff_map_and_core_s_line_is_shown(qtbot, imported):
    w = _workbench(qtbot, imported)
    _compare(w)
    w._on_geo_table_clicked(_row(w, 'PORO'), 0)
    assert w.diff_map_btn.isEnabled()
    w.diff_map_btn.click()
    assert imported.views()[-1] == {'fig': 'diff_map', 'version_id': 2, 'base_version_id': 1, 'kw': 'PORO',
                                    'layer': 1}
    assert w.viz_stack.currentWidget() is w.canvas and w.picture_filter_label.isVisibleTo(w)
    assert w.picture_filter_label.text() == ('Changed: 0 of 30 cells active in both versions · active in one '
                                             'version only: 0 · Δ min 0, mean 0, max 0')
    assert 'the cells of the layer active in both versions' in w.picture_filter_label.toolTip()
    w._arg_widgets['layer'].setValue(2)                       # (4, 3, 2): active in v1 only, in grey
    assert 'active in one version only: 1' in w.picture_filter_label.text()
    grey = [t for t in w._core_figure['data'] if (t.get('meta') or {}).get('role') == 'activity_changed']
    assert len(grey) == 1 and grey[0]['showscale'] is False
    assert w.canvas._colorbar is not None and w.canvas._colorbar.title.startswith('Δ')
    w._arg_widgets['layer'].setValue(3)
    assert w.picture_filter_label.text().startswith('Changed: 28 of 28 cells active in both versions')


def test_a_cell_active_in_one_version_only(qtbot, imported):
    w = _workbench(qtbot, imported)
    _compare(w)
    w._on_geo_table_clicked(_row(w, 'PORO'), 0)
    w.open_diff_map_of_row()
    w._arg_widgets['layer'].setValue(2)
    c = imported.calls
    loc = next(x for x in c if x['path'] == '/api/locate')
    w._on_canvas_clicked('layer', loc['body']['point'])
    assert w._active_anchor == {'cell': [4, 3, 2], 'kw': 'PORO'}
    assert w.cell_info_label.text().startswith('Core cell (I 4, J 3, K 2) · inactive (ACTNUM 0) · '
                                               'active only in the base')


def test_a_rebuild_and_cores_refusal(qtbot, built):
    w = _workbench(qtbot, built)
    _compare(w)
    rows = {r[0]: r for r in _table(w)}
    assert rows['PERMZ'][3] == '500' and all(rows[k][3] == '0' for k in ('NTG', 'PERMX', 'PERMY', 'PORO'))
    w._on_geo_table_clicked(_row(w, 'PERMZ'), 0)
    w.open_diff_map_of_row()
    assert w.picture_filter_label.text().startswith('Changed: 100 of 100 cells active in both versions')
    _compare(w, base=3)                                        # the layering changed: Core refuses, said as Core says
    assert built.views()[-1]['base_version_id'] == 3
    assert w.viz_stack.currentWidget() is w.canvas and not w.picture_filter_label.isVisibleTo(w)


def test_presence_lines_a_model_with_no_other_version_and_an_older_core(qtbot, imported):
    for c in imported.calls:
        if (c['body'] or {}).get('spec', {}).get('fig') == 'revision_compare':
            c['response'] = copy.deepcopy(c['response'])
            c['response']['stats']['rows'].append({'keyword': 'FACIES', 'kind': 'region', 'presence': 'base'})
    w = _workbench(qtbot, imported)
    _compare(w)
    rows = {r[0]: r for r in _table(w)}
    assert rows['FACIES'][2] == 'only in the base' and w.geo_table.columnSpan(_row(w, 'FACIES'), 2) == 8
    w._on_geo_table_clicked(_row(w, 'FACIES'), 0)
    assert not w.diff_map_btn.isEnabled()                      # a keyword in one version has no diff map

    for c in imported.calls:                                   # this model's only version
        if c['path'].startswith('/api/meta') or c['path'].startswith('/api/comments'):
            c['response'] = copy.deepcopy(c['response'])
            c['response']['versions'] = [v for v in c['response'].get('versions') or [] if v['version_id'] == 2]
    w2 = _workbench(qtbot, imported)
    n = len(imported.views())
    w2.view_combo.setCurrentText('revision_compare')
    assert len(imported.views()) == n                          # nothing sent
    assert w2.table_title.text() == 'Revision comparison (Core): This model has no other version'
    assert not w2._arg_widgets['base_version_id'].isEnabled()

    for c in imported.calls:                                   # a Core before agugun/arsnt#524
        if c['path'].startswith('/api/meta'):
            c['response']['views'] = [v for v in c['response']['views'] if v != 'revision_compare']
    w3 = _workbench(qtbot, imported)
    assert w3.view_combo.findText('revision_compare') < 0


@pytest.mark.real_core
def test_live_core_revision_compare(qtbot, tmp_path):
    """Core's live ReviewApp on the synthetic grid imported twice: the table, then PORO's diff map at layer 3."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_revisions_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, v1, v2 = rec._imported(tmp_path)
    app = ReviewApp(cfg, v2, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v2)
        _compare(w, v1)
        rows = {r[0]: r for r in _table(w)}
        assert rows['PORO'][3] == '28' and rows['SATNUM'][3] == '1'
        w._on_geo_table_clicked(_row(w, 'PORO'), 0)
        w.open_diff_map_of_row()
        w._arg_widgets['layer'].setValue(3)
        assert w.picture_filter_label.text().startswith('Changed: 28 of 28 cells active in both versions')
    finally:
        srv.shutdown()
        app.con.close()
