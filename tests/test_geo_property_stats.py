"""Core's property statistics table (M0D.12, #187; agugun/arsnt#526, GT03 of #98).

Core's own answers (tools/record_geo_property_stats_fixture.py, Core b0a5b21), recorded by driving this workbench
against Core's live ReviewApp, so every spec is one Studio sends:
  imported  Core's synthetic 6x5x3 corner-point grid: SATNUM 1 (I 1-3) and 2 (I 4-6), by cell only
  built     a model Core builds from its synthetic tops and logs: zones TopRes and MidRes, pore-volume weight
Studio shows Core's rows as Core gives them: no statistic of its own, a value Core leaves out blank, never 0.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-property-stats.json.gz'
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


def _view(w, fig, **controls):
    w.view_combo.setCurrentText(fig)
    for name, value in controls.items():
        box = w._arg_widgets[name]
        i = box.findData(value)
        box.setCurrentIndex(i if i >= 0 else box.findText(str(value)))


def _heads(w):
    return [w.geo_table.horizontalHeaderItem(c).text() for c in range(w.geo_table.columnCount())]


def _row(w, n):
    return [w.geo_table.item(n, c).text() for c in range(w.geo_table.columnCount())]


def _find(w, kw, rid=None):
    return next(n for n, r in enumerate(w._table_rows)
                if r['keyword'] == kw and (rid is None or (r.get('region') or {}).get('id') == rid))


def _filtered(w):
    w.filter_layers_chk.setChecked(True)
    w.filter_first.setValue(2)
    w.filter_region_kw.setCurrentText('SATNUM')
    w.filter_region_ids.item(0).setCheckState(Qt.Checked)
    w.filter_region_ids.item(1).setCheckState(Qt.Checked)


def test_the_whole_version_shows_cores_rows(qtbot, imported):
    w = _workbench(qtbot, imported)
    assert 'property_stats' in w.TABLE_VIEWS and w.view_combo.findText('property_stats') >= 0
    _view(w, 'property_stats')
    assert w.viz_stack.currentWidget() is w.table_page and imported.views()[-1] == \
        {'fig': 'property_stats', 'version_id': 1, 'weight': 'cells'}
    assert [w._arg_widgets['by'].itemText(i) for i in range(w._arg_widgets['by'].count())] == ['None', 'SATNUM']
    assert [w._arg_widgets['weight'].itemData(i) for i in range(w._arg_widgets['weight'].count())] == ['cells']
    assert _heads(w) == ['Keyword', 'Count', 'Missing', 'Inactive', 'Min', 'Max', 'Mean', 'Std', 'P10', 'P50', 'P90',
                         'Outside QC limits']
    assert w.table_title.text() == 'Property statistics (Core): every property, by cell'
    core = w._table_rows
    assert [r['keyword'] for r in core] == ['PERMX', 'PERMY', 'PERMZ', 'PORO']
    poro = _row(w, _find(w, 'PORO'))
    want = core[_find(w, 'PORO')]
    assert poro[:4] == ['PORO', '88', '0', '2'] and poro[4] == w._fmt_core(want['min'])
    assert poro[8:11] == [w._fmt_core(want[k]) for k in ('P10', 'P50', 'P90')]
    lim = w.geo_table.item(_find(w, 'PORO'), 11)
    assert lim.text() == '0, 0' and "above 0.4 (check 'Porosity within 0-0.4')" in lim.toolTip()
    perm = w.geo_table.item(_find(w, 'PERMY'), 11)
    assert perm.text() == '' and perm.toolTip() == w.NO_QC_LIMIT              # no check limits PERMY
    notes = w.table_notes.text().splitlines()
    assert notes[0] == 'Weight: By cell' and notes[1].startswith('Percentiles: Pn: n % of the cells below (P10 low)')
    assert notes[2].startswith('Basis: over the active cells with a value')
    assert not w.table_filter_label.isVisibleTo(w) and w.stats_bar.isVisibleTo(w)
    assert not w.histogram_btn.isEnabled()


def test_by_region_has_a_row_per_property_and_id(qtbot, imported):
    w = _workbench(qtbot, imported)
    _view(w, 'property_stats', by='SATNUM')
    assert imported.views()[-1]['by'] == 'SATNUM'
    assert _heads(w)[:3] == ['Keyword', 'Region', 'Count']
    assert w.table_title.text() == 'Property statistics (Core): every property, by SATNUM ID, by cell'
    assert [(r[0], r[1]) for r in (_row(w, n) for n in range(w.geo_table.rowCount()))] == \
        [(k, i) for i in ('1', '2') for k in ('PERMX', 'PERMY', 'PERMZ', 'PORO')]
    assert int(_row(w, _find(w, 'PORO', 1))[2]) + int(_row(w, _find(w, 'PORO', 2))[2]) == 88
    _view(w, 'property_stats', by='')                     # None: the whole version, no `by` sent
    assert 'by' not in imported.views()[-1] and 'Region' not in _heads(w)


def test_the_filter_line_and_a_region_rows_histogram(qtbot, imported):
    w = _workbench(qtbot, imported)
    _view(w, 'property_stats', by='SATNUM')
    _filtered(w)
    assert imported.views()[-1]['filter'] == {'layers': [2, 3], 'region': {'kw': 'SATNUM', 'ids': [1, 2]}}
    assert w.table_filter_label.text() == 'Cell filter: 58 of 88 active cells pass the filter (layers 2–3, SATNUM 1, 2)'
    w._on_geo_table_clicked(_find(w, 'PORO', 2), 0)
    assert w.histogram_btn.isEnabled()
    w.open_histogram_of_row()
    sent = imported.views()[-1]
    assert sent['fig'] == 'distributions' and sent['kw'] == 'PORO' and sent['weight'] == 'cells'
    assert sent['filter'] == {'layers': [2, 3], 'region': {'kw': 'SATNUM', 'ids': [2]}}   # region replaced, layers kept
    assert w.viz_stack.currentWidget() is w.canvas and w.view_combo.currentText() == 'distributions'
    assert w._checked_ids() == [2] and w.filter_layers_chk.isChecked() and w.filter_first.value() == 2


def test_pore_volume_and_a_zone_on_a_built_model(qtbot, built):
    w = _workbench(qtbot, built)
    _view(w, 'property_stats', weight='pore_volume')
    w.filter_zone.setCurrentText('MidRes')
    assert built.views()[-1] == {'fig': 'property_stats', 'version_id': 1, 'weight': 'pore_volume',
                                 'filter': {'zone': 'MidRes'}}
    assert w.table_title.text() == 'Property statistics (Core): every property, pore volume'
    assert w.table_notes.text().splitlines()[0] == 'Weight: Pore volume'
    assert 'pore volume below' in w.table_notes.text()
    assert w.table_filter_label.text() == 'Cell filter: 200 of 500 active cells pass the filter (zone MidRes)'
    assert {_row(w, n)[0] for n in range(w.geo_table.rowCount())} == {r['keyword'] for r in w._table_rows}
    w._on_geo_table_clicked(_find(w, 'PERMX'), 0)
    w.open_histogram_of_row()
    sent = built.views()[-1]
    assert (sent['fig'], sent['kw'], sent['weight'], sent['filter']) == \
        ('distributions', 'PERMX', 'pore_volume', {'zone': 'MidRes'})


def test_a_statistic_core_leaves_out_is_blank(qtbot, imported):
    for c in imported.calls:                              # D4: a row with no active cell with a value
        if c['path'].startswith('/api/view') and (c['response'].get('spec') or {}).get('fig') == 'property_stats':
            c['response'] = copy.deepcopy(c['response'])
            r = c['response']['stats']['rows'][0]
            for k in ('min', 'max', 'mean', 'std', 'P10', 'P50', 'P90', 'median'):
                r.pop(k, None)
            r['count'] = 0
    w = _workbench(qtbot, imported)
    _view(w, 'property_stats')
    row = _row(w, 0)
    assert row[1] == '0' and row[4:11] == [''] * 7
    assert w.geo_table.item(0, 4).toolTip() == w.NO_STATISTIC


def test_an_older_core_has_no_table(qtbot, imported):
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response'] = copy.deepcopy(c['response'])
            c['response']['views'] = [v for v in c['response']['views'] if v != 'property_stats']
    w = _workbench(qtbot, imported)
    assert w.view_combo.findText('property_stats') < 0
    w._render_table('property_stats', None)
    assert w.table_title.text().endswith('(this Core predates agugun/arsnt#526)')


def test_a_region_keyword_not_in_this_revision_is_dropped(qtbot, imported):
    w = _workbench(qtbot, imported)
    kept = w._checked_selection({'fig': 'property_stats', 'by': 'FACIES'}, w._meta, True)
    assert 'by' not in kept and 'statistics by FACIES are not available in this revision' in w.selection_notice.text()


@pytest.mark.real_core
def test_live_core_property_stats(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: the table by SATNUM and a row's histogram."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_property_stats_fixture.py')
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
        _view(w, 'property_stats', by='SATNUM')
        assert w._current_spec['by'] == 'SATNUM' and w.geo_table.rowCount() == 8
        w._on_geo_table_clicked(_find(w, 'PORO', 2), 0)
        w.open_histogram_of_row()
        assert w._current_spec['fig'] == 'distributions'
        assert w._current_spec['filter'] == {'region': {'kw': 'SATNUM', 'ids': [2]}}
    finally:
        srv.shutdown()
        app.con.close()
