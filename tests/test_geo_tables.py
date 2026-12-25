"""Grid summary and cell property tables, natively, with Core's rows (M0D.9, #162; agugun/arsnt#516).

Core's own answers (tools/record_geo_tables_fixture.py, Core db0d5d7), recorded by driving this workbench against
Core's live ReviewApp, so every spec is one Studio sends:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import, with MAPAXES: 2 inactive cells, SATNUM
  built     a model Core builds from its synthetic tops and logs: 10x10x5, zones TopRes and MidRes
Studio shows Core's rows in Core's order: no value of its own, no sorting, a missing value left empty.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette

from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-tables.json.gz'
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


def _workbench(qtbot, core, vid=1):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1300, 860)
    w.show()
    w.set_active(True)
    w.attach_client(core.client, vid)
    return w


def _heads(w):
    t = w.geo_table
    return [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]


def _row(w, n):
    t = w.geo_table
    return [t.item(n, c).text() for c in range(t.columnCount())]


def _go(w, i, j, k):
    w.cells_go_i.setValue(i)
    w.cells_go_j.setValue(j)
    w.cells_go_k.setValue(k)
    w.go_to_cell()


def test_the_grid_summary_is_cores_rows(qtbot, imported):
    w = _workbench(qtbot, imported)
    assert w.view_combo.findText('grid_summary') >= 0 and w.view_combo.findText('cells') >= 0
    w.view_combo.setCurrentText('grid_summary')
    assert imported.views()[-1] == {'fig': 'grid_summary', 'version_id': 1}
    assert w.viz_stack.currentWidget() is w.table_page and not w.stats_table.isVisibleTo(w)
    assert not w.cells_bar.isVisibleTo(w) and w.table_title.text() == 'Grid summary (Core)'
    assert _heads(w) == ['Item', 'Value', 'Unit', 'Source']
    rows = {_row(w, n)[0]: _row(w, n) for n in range(w.geo_table.rowCount())}
    assert w.geo_table.rowCount() == 27 and _row(w, 0)[0] == 'Model'           # Core's order
    assert rows['Active cells'] == ['Active cells', '88', '', 'ACTNUM > 0']
    assert rows['MAPAXES'][1] == '0.0 1.0 0.0 0.0 1.0 0.0' and rows['GRIDUNIT'][1] == 'METRES'
    assert rows['Depth convention'][1:3] == ['positive down (true vertical depth)', 'm']
    n = next(n for n in range(w.geo_table.rowCount()) if _row(w, n)[0] == 'Coordinate reference system')
    assert _row(w, n)[1:] == ['not recorded', '', 'Core records none (D3)'] and w.geo_table.item(n, 1).font().italic()
    assert not w.geo_table.item(0, 1).font().italic()
    assert rows['PORO'][1] == 'imported file PORO.INC'
    assert w.basis_label.text() == 'Table view: rows as Core gives them (no plot)'
    w.view_combo.setCurrentText('layer_map')                                   # back to a plot
    assert w.viz_stack.currentWidget() is w.canvas


def test_the_cell_table_columns_units_and_inactive_cells(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    assert imported.views()[-1] == {'fig': 'cells', 'version_id': 1, 'limit': 200, 'offset': 0}
    assert _heads(w) == ['I', 'J', 'K', 'Global index', 'Active index', 'Active', 'Depth (m)', 'Bulk volume (m3)',
                         'Pore volume (rm3)', 'PERMX', 'PERMY', 'PERMZ', 'PORO', 'SATNUM']
    t = w.geo_table
    assert t.horizontalHeaderItem(12).toolTip() == 'imported file PORO.INC (Core)'
    assert t.horizontalHeaderItem(3).toolTip() == 'i + nx * (j + ny * k), 0-based (i, j, k from 0)'
    assert t.rowCount() == 90 and w.cells_rows_label.text() == 'Rows 1–90 of 90 (Core)'
    assert not w.cells_prev_btn.isEnabled() and not w.cells_next_btn.isEnabled()
    assert _row(w, 1)[:6] == ['2', '1', '1', '1', '1', 'yes']
    inactive = next(n for n in range(90) if _row(w, n)[5] == 'no (ACTNUM 0)')
    assert t.item(inactive, 4).text() == '' and t.item(inactive, 4).toolTip() == 'no value (Core)'
    grey = w.palette().brush(QPalette.Disabled, QPalette.Text).color()
    assert t.item(inactive, 12).foreground().color() == grey and t.item(inactive, 12).text() != ''   # stored, shown
    assert t.item(1, 12).foreground().color() != grey
    assert t.editTriggers() == t.EditTrigger.NoEditTriggers and not t.isSortingEnabled()


def test_a_missing_value_is_empty_never_zero(qtbot, imported):
    c = next(c for c in imported.calls if c['path'] == '/api/view' and c['body']['spec'].get('fig') == 'cells'
             and c['body']['spec'].get('limit') == 200)
    c['response'] = copy.deepcopy(c['response'])
    st = c['response']['stats']
    st['rows'][1]['values']['PORO'] = None
    st.update(geometry=False, units={'depth': None, 'bulk_volume': None, 'pore_volume': None})
    for r in st['rows']:
        r.update(depth=None, bulk_volume=None, pore_volume=None)
    st['sources']['PORO'] = {'kind': 'constant', 'value': 0.2}
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    t = w.geo_table
    assert t.item(1, 12).text() == '' and t.item(1, 12).toolTip() == 'no value (Core)'
    assert t.item(1, 6).text() == '' and _heads(w)[6:9] == ['Depth (unit not recorded)',
                                                             'Bulk volume (unit not recorded)',
                                                             'Pore volume (unit not recorded)']
    assert w.table_title.text() == 'Cell properties (Core): no cell geometry in this revision, so no depth or volumes'
    assert t.horizontalHeaderItem(12).toolTip() == 'constant 0.2 (Core)'


def test_paging_sends_cores_pages(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    w.cells_limit.setValue(10)
    w.cells_page(1)
    w.cells_page(1)
    assert w.cells_rows_label.text() == 'Rows 21–30 of 90 (Core)' and _row(w, 0)[3] == '20'
    w.cells_page(-1)
    assert [v['offset'] for v in imported.views()[-4:]] == [0, 10, 20, 10]
    assert all(v['limit'] == 10 for v in imported.views()[-4:])
    assert w.geo_table.rowCount() == 10 and w.cells_prev_btn.isEnabled() and w.cells_next_btn.isEnabled()
    assert 'Not recorded' not in w.selection_notice.text()


def test_going_to_a_cell_opens_its_page_and_selects_it(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    assert (w.cells_go_i.maximum(), w.cells_go_j.maximum(), w.cells_go_k.maximum()) == (6, 5, 3)
    w.cells_limit.setValue(10)
    _go(w, 1, 1, 3)
    assert imported.views()[-1] == {'fig': 'cells', 'version_id': 1, 'limit': 10, 'cell': [1, 1, 3]}
    assert w._current_spec['offset'] == 60 and w.cells_rows_label.text() == 'Rows 61–70 of 90 (Core)'
    (sel,) = {i.row() for i in w.geo_table.selectedItems()}
    assert _row(w, sel)[:6] == ['1', '1', '3', '60', '', 'no (ACTNUM 0)']
    assert w._active_anchor is None                                           # selected, not pinned
    w.cells_page(1)                                                           # paging leaves the cell
    assert 'cell' not in w._build_spec() and w._build_spec()['offset'] == 70


def test_the_cell_filter_applies_from_the_first_page(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    assert w.filter_group.isVisibleTo(w) and w.filter_group.isEnabled()
    w.cells_limit.setValue(10)
    w.cells_page(1)
    w.filter_region_kw.setCurrentText('SATNUM')
    w.filter_region_ids.item(0).setCheckState(Qt.Checked)
    assert imported.views()[-1] == {'fig': 'cells', 'version_id': 1, 'limit': 10, 'offset': 0,
                                    'filter': {'region': {'kw': 'SATNUM', 'ids': [1]}}}
    assert w.table_filter_label.text() == 'Cell filter: 43 of 88 active cells pass the filter (SATNUM 1)'
    assert w.table_filter_label.isVisibleTo(w) and w.cells_rows_label.text() == 'Rows 1–10 of 45 (Core)'
    w.clear_filter()
    assert 'filter' not in imported.views()[-1] and not w.table_filter_label.isVisibleTo(w)


def test_a_row_pins_its_cell_and_opens_the_layer_map_at_its_layer(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    w.cells_limit.setValue(10)
    _go(w, 2, 3, 2)
    row = next(n for n in range(w.geo_table.rowCount()) if _row(w, n)[:3] == ['2', '3', '2'])
    qtbot.mouseClick(w.geo_table.viewport(), Qt.LeftButton,
                     pos=w.geo_table.visualItemRect(w.geo_table.item(row, 1)).center())
    assert w._active_anchor == {'cell': [2, 3, 2]} and w._pinned['figure'] == 'cells'
    assert w.cell_info_label.text() == 'Core cell (I 2, J 3, K 2) · active'
    assert w.layer_map_btn.isVisibleTo(w) and w.profile_btn.isVisibleTo(w)
    assert w.section_i_btn.isVisibleTo(w)
    w.layer_map_btn.click()
    assert imported.views()[-1] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'PERMX', 'layer': 2, 'log': False}
    assert w.viz_stack.currentWidget() is w.canvas and not w.layer_map_btn.isVisibleTo(w)
    assert w._active_anchor == {'cell': [2, 3, 2]}


def test_a_comment_and_cores_echo_restore_the_page(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('cells')
    w.cells_limit.setValue(10)
    _go(w, 1, 1, 3)
    echo = dict(w._current_spec)
    w.comment_input.setText('This inactive cell has stored porosity')
    w._post_comment()
    (posted,) = imported.posted
    assert posted['view'] == echo and echo['cell'] == [1, 1, 3] and echo['offset'] == 60
    w.view_combo.setCurrentText('grid_summary')
    w.view_combo.setCurrentText('cells')                                     # a new table: its first page
    assert imported.views()[-1]['offset'] == 0 and w.cells_limit.value() == 10
    n = len(imported.views())
    w._restore_controls(echo)
    w._fetch_and_render_view()
    assert imported.views()[n:] == [{'fig': 'cells', 'version_id': 1, 'limit': 10, 'cell': [1, 1, 3]}]
    assert (w.cells_go_i.value(), w.cells_go_j.value(), w.cells_go_k.value()) == (1, 1, 3)
    assert w.cells_rows_label.text() == 'Rows 61–70 of 90 (Core)'


def test_a_revision_without_the_cell_drops_it_and_says_so(qtbot, imported):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    meta = dict(next(c['response'] for c in imported.calls if c['path'].startswith('/api/meta')), grid=[6, 5, 2])
    assert w._checked_selection({'fig': 'cells', 'limit': 10, 'cell': [1, 1, 3]}, meta, True) == \
        {'fig': 'cells', 'limit': 10}
    assert 'cell (1, 1, 3) is outside the layers of this revision (1..2)' in w.selection_notice.text()
    assert w._checked_selection({'fig': 'cells', 'limit': 10, 'offset': 60}, meta, True) == \
        {'fig': 'cells', 'limit': 10}
    assert 'row 61 is beyond the 60 cells of this revision' in w.selection_notice.text()
    assert w._checked_selection({'fig': 'cells', 'limit': 10, 'offset': 50, 'cell': [6, 5, 2]}, meta, True) == \
        {'fig': 'cells', 'limit': 10, 'offset': 50, 'cell': [6, 5, 2]}
    assert w.selection_notice.text() == ''


def test_a_built_model_with_its_zone(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('grid_summary')
    rows = {_row(w, n)[0]: _row(w, n)[1] for n in range(w.geo_table.rowCount())}
    assert rows['Origin'] == 'built by ARSNT from tops and logs' and rows['Zones'].startswith('TopRes (layers')
    w.view_combo.setCurrentText('cells')
    assert w.cells_rows_label.text() == 'Rows 1–200 of 500 (Core)' and w.cells_next_btn.isEnabled()
    w.filter_zone.setCurrentText('MidRes')
    assert built.views()[-1]['filter'] == {'zone': 'MidRes'}
    assert w.cells_rows_label.text() == 'Rows 1–200 of 200 (Core)' and not w.cells_next_btn.isEnabled()
    assert w.table_filter_label.text().startswith('Cell filter: 200 of 500 active cells pass the filter (zone MidRes')


def test_an_older_core_offers_no_table(qtbot, imported):
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response'] = dict(c['response'], views=[v for v in c['response']['views']
                                                       if v not in ('grid_summary', 'cells')])
    w = _workbench(qtbot, imported)
    assert w.view_combo.findText('cells') < 0 and w.view_combo.findText('grid_summary') < 0
    assert w.viz_stack.currentWidget() is w.canvas


@pytest.mark.real_core
def test_live_core_tables(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: the summary, then the page holding an inactive cell."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_tables_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, vid = rec.build(tmp_path)['imported']
    app = ReviewApp(cfg, vid, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), vid)
        w.view_combo.setCurrentText('grid_summary')
        assert w.viz_stack.currentWidget() is w.table_page and w.geo_table.rowCount() == 27
        w.view_combo.setCurrentText('cells')
        w.cells_limit.setValue(10)
        _go(w, 1, 1, 3)
        assert w._current_spec['offset'] == 60 and w.cells_rows_label.text() == 'Rows 61–70 of 90 (Core)'
    finally:
        srv.shutdown()
        app.con.close()
