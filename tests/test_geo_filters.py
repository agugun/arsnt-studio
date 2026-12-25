"""One cell filter across the statistics views, with Core's numbers (M0D.8, #157; agugun/arsnt#514).

Core's own answers (tools/record_geo_filters_fixture.py, Core 1df8cc2), recorded by driving this workbench against
Core's live ReviewApp, so every spec is one Studio sends:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import: SATNUM 1 and 2, no zones, no wells
  built     a model Core builds from its synthetic tops and logs: zones TopRes and MidRes, wells, no region keyword
Studio sends the filter set in its controls and shows Core's line on what it left; it filters nothing itself.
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

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-filters.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'
FILTER_VIEWS = ['distributions', 'poroperm', 'volumes', 'grid_quality']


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


def _meta(core):
    return next(c['response'] for c in core.calls if c['path'].startswith('/api/meta'))


def _rows(w):
    t = w.stats_table
    return [t.topLevelItem(i).text(0) for i in range(t.topLevelItemCount())]


def _check(w, n):
    w.filter_region_ids.item(n).setCheckState(Qt.Checked)


def test_the_controls_are_cores_choices(qtbot, imported, built):
    w = _workbench(qtbot, imported)
    assert w.filter_group.isVisibleTo(w)
    assert (w.filter_first.minimum(), w.filter_first.maximum(), w.filter_last.value()) == (1, 3, 3)
    assert not w.filter_zone.isVisibleTo(w)                                         # no zones in this grid
    assert [w.filter_region_kw.itemText(i) for i in range(w.filter_region_kw.count())] == ['any', 'SATNUM']
    w.filter_region_kw.setCurrentText('SATNUM')
    assert [w.filter_region_ids.item(i).text() for i in range(w.filter_region_ids.count())] == ['1', '2']
    b = _workbench(qtbot, built)
    assert [b.filter_zone.itemText(i) for i in range(b.filter_zone.count())] == ['any', 'TopRes', 'MidRes']
    assert not b.filter_region_kw.isVisibleTo(b) and b.filter_last.maximum() == 5   # no region keyword


def test_one_filter_is_sent_on_every_statistics_view_and_none_on_a_map(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('distributions')
    w.filter_region_kw.setCurrentText('SATNUM')
    assert 'filter' not in imported.views()[-1] and w.filter_note.text() == \
        'No region ID chosen: the region is not applied'
    _check(w, 0)
    sent = {'region': {'kw': 'SATNUM', 'ids': [1]}}
    assert imported.views()[-1]['filter'] == sent and not w.filter_note.text()
    for fig in ('poroperm', 'volumes', 'grid_quality'):
        w.view_combo.setCurrentText(fig)
        assert imported.views()[-1]['fig'] == fig and imported.views()[-1]['filter'] == sent
    w.view_combo.setCurrentText('layer_map')
    assert 'filter' not in imported.views()[-1]
    assert not w.filter_layers_chk.isEnabled() and w.filter_note.text() == "The filter doesn't apply to this view"
    w.view_combo.setCurrentText('distributions')
    assert imported.views()[-1]['filter'] == sent and w.filter_layers_chk.isEnabled()


def test_fields_combine_and_the_stats_panel_leads_with_cores_line(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('distributions')
    w.filter_region_kw.setCurrentText('SATNUM')
    _check(w, 0)
    assert not w.filter_first.isEnabled()                                           # Layers not checked
    w.filter_layers_chk.setChecked(True)
    assert w.filter_first.isEnabled() and imported.views()[-1]['filter']['layers'] == [1, 3]
    w.filter_first.setValue(2)
    w.filter_last.setValue(3)
    assert imported.views()[-1]['filter'] == {'layers': [2, 3], 'region': {'kw': 'SATNUM', 'ids': [1]}}
    assert w.filter_last.minimum() == 2                                             # first never below last
    assert _rows(w)[0] == 'Cell filter: 28 of 88 active cells pass the filter (layers 2–3, SATNUM 1)'
    assert w.stats_table.topLevelItem(0).isFirstColumnSpanned()
    _check(w, 1)
    w.filter_region_ids.item(0).setCheckState(Qt.Unchecked)
    assert imported.views()[-1]['filter']['region'] == {'kw': 'SATNUM', 'ids': [2]}
    w.view_combo.setCurrentText('volumes')                                          # a several-column table too
    w._arg_widgets['by'].setCurrentIndex(w._arg_widgets['by'].findData('SATNUM'))
    assert imported.views()[-1]['by'] == 'SATNUM'
    assert _rows(w)[0] == 'Cell filter: 30 of 88 active cells pass the filter (layers 2–3, SATNUM 2)'
    assert w.stats_table.topLevelItem(0).isFirstColumnSpanned() and w.stats_table.columnCount() > 2
    w.clear_filter()
    assert imported.views()[-1] == {'fig': 'volumes', 'version_id': 1, 'by': 'SATNUM'}
    assert not _rows(w)[0].startswith('Cell filter') and not w.filter_layers_chk.isChecked()


def test_a_filter_that_keeps_no_active_cell_says_so(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('distributions')
    w.filter_zone.setCurrentText('TopRes')
    w.filter_layers_chk.setChecked(True)
    w.filter_first.setValue(5)
    assert built.views()[-1]['filter'] == {'layers': [5, 5], 'zone': 'TopRes'}
    first = w.stats_table.topLevelItem(0)
    assert first.text(0) == 'Cell filter: no active cell passes the filter (layer 5, zone TopRes)'
    assert first.font(0).bold()
    w.view_combo.setCurrentText('poroperm')
    rows = _rows(w)
    assert rows[0].startswith('Cell filter: no active cell') and rows[1].startswith('Not filtered: the log samples')


def test_a_comment_and_cores_echo_restore_the_filter(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('distributions')
    w.filter_zone.setCurrentText('TopRes')
    w.comment_input.setText('TopRes porosity is narrower')
    w._post_comment()
    (posted,) = built.posted
    assert posted['view']['filter'] == {'zone': 'TopRes'}
    echo = next(c['response']['spec'] for c in built.calls if c['path'] == '/api/view'
                and c['body']['spec'].get('filter') == {'layers': [5, 5], 'zone': 'TopRes'}
                and c['body']['spec']['fig'] == 'grid_quality')
    w.view_combo.setCurrentText('grid_quality')
    w._restore_controls(echo)
    assert w._filter_spec() == {'layers': [5, 5], 'zone': 'TopRes'} and w.filter_layers_chk.isChecked()
    w._restore_controls({'fig': 'grid_quality', 'metric': 'bulk_volume'})     # a view saved without one: cleared
    assert w._filter_spec() == {}
    w._restore_controls({'fig': 'section', 'kw': 'PORO'})                     # a view that takes none: kept as is
    assert w._filter_spec() == {}


def test_a_revision_without_a_field_drops_it_and_says_so(qtbot, imported, built):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    mi, mb = _meta(imported), _meta(built)
    f = {'layers': [4, 5], 'zone': 'TopRes', 'region': {'kw': 'SATNUM', 'ids': [1, 3]}}
    assert w._checked_selection({'fig': 'distributions', 'filter': f}, mi, True) == \
        {'fig': 'distributions', 'filter': {'region': {'kw': 'SATNUM', 'ids': [1]}}}
    text = w.selection_notice.text()
    assert 'filter layers 4-5 are outside this revision (1..3)' in text
    assert 'filter zone TopRes is not in this revision' in text and 'SATNUM ID(s) 3 are not in this revision' in text
    assert w._checked_selection({'fig': 'volumes', 'filter': f}, mb, True) == \
        {'fig': 'volumes', 'filter': {'layers': [4, 5], 'zone': 'TopRes'}}
    assert 'filter region keyword SATNUM is not in this revision' in w.selection_notice.text()
    older = {k: v for k, v in mb.items() if k != 'filter'}
    assert w._checked_selection({'fig': 'volumes', 'filter': f}, older, True) == {'fig': 'volumes'}
    assert 'this Core predates agugun/arsnt#514' in w.selection_notice.text()


def test_the_filter_is_carried_to_another_revision(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('distributions')
    w.filter_zone.setCurrentText('TopRes')
    w.view_combo.setCurrentText('surfaces')                         # a view without one: carried by reload_session
    w.reload_session()
    assert w._filter_spec() == {'zone': 'TopRes'}
    meta = next(c for c in built.calls if c['path'].startswith('/api/meta'))
    meta['response'] = copy.deepcopy(meta['response'])
    meta['response']['filter']['zones'] = ['MidRes']
    w.reload_session()
    assert w._filter_spec() == {} and 'Previous cell filter not kept: filter zone TopRes is not in this revision' \
        in w.selection_notice.text()


def test_an_older_core_shows_no_filter(qtbot, imported):
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response'] = {k: v for k, v in c['response'].items() if k != 'filter'}
    w = _workbench(qtbot, imported)
    assert not w.filter_group.isVisibleTo(w)
    w.view_combo.setCurrentText('distributions')
    assert 'filter' not in imported.views()[-1] and w._filter_spec() == {}


@pytest.mark.real_core
def test_live_core_filter(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: SATNUM 2 on the distributions, carried to volumes."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_filters_fixture.py')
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
        w.view_combo.setCurrentText('distributions')
        w.filter_region_kw.setCurrentText('SATNUM')
        _check(w, 1)
        assert w._current_spec['filter'] == {'region': {'kw': 'SATNUM', 'ids': [2]}}
        assert _rows(w)[0] == 'Cell filter: 45 of 88 active cells pass the filter (SATNUM 2)'
        w.view_combo.setCurrentText('volumes')
        assert w._current_spec['filter'] == {'region': {'kw': 'SATNUM', 'ids': [2]}}
    finally:
        srv.shutdown()
        app.con.close()
