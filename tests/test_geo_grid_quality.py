"""Grid quality, geometry flags and geometry layer maps with Core's numbers (M0D.6, #146; G09, rule Geo.GRID).

Core's own answers (tools/record_geo_grid_quality_fixture.py, agugun/arsnt#506) for three models:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import: no geometry flag
  flagged   a synthetic 4x3x3 corner-point grid with an inverted, a collapsed and an inactive pinched-out cell and a
            thin cell, imported with PINCH 1 and MINPV 500
  built     a model Core builds from its synthetic tops and logs
Studio lists Core's metrics, statistics and flags and passes Core's figures through; it computes none of them. How
the canvas draws the active map's two categories is #144's.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest

from arsnt_studio.plot_canvas import decode_figure
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-grid-quality.json.gz'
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
def flagged():
    r = _replay('flagged')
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


def _items(box):
    return [(box.itemText(i), box.itemData(i)) for i in range(box.count())]


def _rows(w):
    t = w.stats_table
    return [[t.topLevelItem(i).text(c) for c in range(t.columnCount())] for i in range(t.topLevelItemCount())]


def _recorded(core, **spec):
    return next(c['response'] for c in core.calls if c['path'] == '/api/view'
                and all(c['body']['spec'].get(k) == v for k, v in spec.items()))


def _fmt(v):
    return f'{v:,}' if isinstance(v, int) else (f'{v:,.6g}' if abs(v) < 1e6 else f'{v:,.0f}')


def _grid_quality(w, metric):
    w.view_combo.setCurrentText('grid_quality')
    box = w._arg_widgets['metric']
    box.setCurrentIndex(box.findData(metric))


def _flag_item(w, flag):
    t = w.stats_table
    return next(t.topLevelItem(i) for i in range(t.topLevelItemCount())
                if isinstance(t.topLevelItem(i).data(0, 0x0100), dict)
                and t.topLevelItem(i).data(0, 0x0100).get('flag') == flag)


def test_the_metric_box_is_cores_metrics_labels_and_units(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('grid_quality')
    assert _items(w._arg_widgets['metric']) == [
        ('bulk volume (m3)', 'bulk_volume'), ('DX (m)', 'dx'), ('DY (m)', 'dy'), ('DZ (thickness) (m)', 'dz'),
        ('cell centre depth (m)', 'depth'), ('aspect ratio max(DX, DY) / |DZ|', 'aspect_hv'),
        ('lateral aspect ratio max(DX, DY) / min(DX, DY)', 'aspect_lateral')]
    assert imported.views()[-1] == {'fig': 'grid_quality', 'version_id': 1, 'metric': 'bulk_volume'}   # Core's default
    _grid_quality(w, 'dz')
    assert imported.views()[-1] == {'fig': 'grid_quality', 'version_id': 1, 'metric': 'dz'}


def test_the_panel_is_cores_statistics_and_no_flag(qtbot, imported):
    w = _workbench(qtbot, imported)
    _grid_quality(w, 'dz')
    st = _recorded(imported, fig='grid_quality', metric='dz')['stats']
    rows = _rows(w)
    assert rows[0] == ['DZ (thickness)', 'unit m']
    got = {r[0].strip(): r[1] for r in rows}
    assert got['Active cells with a value'] == '88' and got['Inactive cells'] == '2'
    assert got['Active cells missing a value'] == '0'
    for label, key in (('Min', 'min'), ('Max', 'max'), ('Mean', 'mean'), ('P10', 'P10'), ('P90', 'P90')):
        assert got[label] == _fmt(st['stats'][key])
    assert ['  no geometry flag', ''] in rows
    assert [r for r in rows if r[0].startswith('  active cells with bulk volume')] == \
        [['  active cells with bulk volume at or below 0', '0']]
    assert w.stats_table.isVisible()
    assert [t['type'] for t in decode_figure(w.canvas._figure)['data']] == ['bar']           # Core's bins
    w.canvas.grab()


def test_a_ratio_has_no_unit_and_counts_undefined_cells(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    _grid_quality(w, 'aspect_hv')
    rows = _rows(w)
    assert rows[0] == ['aspect ratio max(DX, DY) / |DZ|', 'no unit (a ratio)']
    got = {r[0].strip(): r[1] for r in rows}
    assert got['Active cells with no defined ratio'] == '1' and got['Active cells with a value'] == '34'
    assert 'Active cells missing a value' not in got


def test_flags_are_listed_as_core_gives_them_with_information_marked(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    _grid_quality(w, 'dz')
    rows = _rows(w)
    flags = rows[rows.index(['Geometry flags (Core)', 'Cells']) + 1:]
    assert [r[1] for r in flags] == ['1', '1', '1', '1', '2', '2']
    assert flags[1][0].startswith('  active cells with DZ below 0') and '(information)' not in flags[1][0]
    assert flags[3][0].startswith('  inactive cells thinner than') and 'not invalid' in flags[3][0]
    assert flags[4][0].endswith('Flow pinches them out (information)')
    assert flags[5][0].endswith('Flow deactivates them (information)')
    assert ['  no geometry flag', ''] not in rows


def test_selecting_a_flag_steps_through_its_cells_as_a_geometry_flag(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    _grid_quality(w, 'dz')
    item = _flag_item(w, 'below_pinch')
    w.stats_table.itemClicked.emit(item, 0)
    assert [w.finding_target_combo.itemText(i) for i in range(w.finding_target_combo.count())] == \
        ['Cell I 3, J 2, K 2', 'Cell I 4, J 3, K 3']
    assert w.finding_nav.isVisibleTo(w)
    text = w.finding_affects_label.text()
    assert text.startswith('Geometry flag (Core grid quality, not a QC finding): active cells thinner than')
    assert 'About: 2 cells' in text
    w._step_finding_target(1)                                                      # first cell: its layer map
    assert w.view_combo.currentText() == 'layer_map' and flagged.views()[-1]['layer'] == 2
    assert w._active_anchor['cell'] == [3, 2, 2]
    assert w._pinned['source'].startswith('ARSNT geometry flag active cells thinner than')
    assert '1 of the listed cells on layer 2' in w.finding_affects_label.text()   # #140's mark, on Core's map
    w._step_finding_target(1)
    assert flagged.views()[-1]['layer'] == 3 and w._active_anchor['cell'] == [4, 3, 3]
    assert '1 of the listed cells on layer 3' in w.finding_affects_label.text()


def test_a_flag_with_no_cells_cannot_be_selected(qtbot, imported):
    w = _workbench(qtbot, imported)
    _grid_quality(w, 'dz')
    t = w.stats_table
    for i in range(t.topLevelItemCount()):
        assert t.topLevelItem(i).data(0, 0x0100) is None                          # no flag lists a cell
    w.stats_table.itemClicked.emit(t.topLevelItem(t.topLevelItemCount() - 1), 0)
    assert not w.finding_nav.isVisibleTo(w)


def test_geometry_keywords_are_offered_on_layer_maps_only(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    w.view_combo.setCurrentText('layer_map')
    box = w._arg_widgets['kw']
    items = _items(box)
    assert [t for t, _ in items[:4]] == ['PERMX', 'PERMY', 'PERMZ', 'PORO'] and items[4] == ('', None)   # separator
    assert items[5:] == [('DZ (thickness)', 'DZ'), ('Depth (cell centre)', 'DEPTH'), ('Bulk volume', 'BULK_VOLUME'),
                         ('Active cells', 'ACTIVE')]
    box.setCurrentIndex(box.findData('ACTIVE'))
    assert flagged.views()[-1] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'ACTIVE', 'layer': 1, 'log': False}
    hm = decode_figure(w.canvas._figure)['data'][0]
    sent = decode_figure(_recorded(flagged, fig='layer_map', kw='ACTIVE', layer=1)['figure'])['data'][0]
    for key in ('colorscale', 'zmin', 'zmax', 'colorbar'):
        assert hm[key] == sent[key]
    assert hm['colorbar']['ticktext'] == ['inactive', 'active']
    w.canvas.grab()
    for view in ('section', 'diff_map'):
        w.view_combo.setCurrentText(view)
        kw = w._arg_widgets.get('kw')
        assert kw is None or 'DZ' not in [kw.itemData(i) for i in range(kw.count())]


def test_a_click_on_a_geometry_map_does_not_claim_the_value_is_missing(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    w.view_combo.setCurrentText('layer_map')
    w._arg_widgets['layer'].setValue(2)
    box = w._arg_widgets['kw']
    box.setCurrentIndex(box.findData('DZ'))
    w._on_canvas_clicked('layer', {'x': 2, 'y': 1})
    assert w._active_anchor == {'cell': [2, 1, 2], 'kw': 'DZ'}
    text = w.cell_info_label.text()
    assert text.startswith('Core cell (I 2, J 1, K 2)') and 'not in this revision' not in text


def test_a_metric_or_geometry_keyword_the_revision_lacks_is_said(qtbot, flagged):
    meta = next(c['response'] for c in flagged.calls if c['path'].startswith('/api/meta'))
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    assert w._checked_selection({'fig': 'grid_quality', 'metric': 'skewness'}, meta, True) == {'fig': 'grid_quality'}
    assert 'grid quality metric skewness is not available in this revision' in w.selection_notice.text()
    assert w._checked_selection({'fig': 'layer_map', 'kw': 'DZ'}, meta, True) == {'fig': 'layer_map', 'kw': 'DZ'}
    assert w._checked_selection({'fig': 'section', 'kw': 'DZ'}, meta, True) == {'fig': 'section'}
    old = {k: v for k, v in meta.items() if k not in ('geometry_keywords', 'grid_quality')}
    assert w._checked_selection({'fig': 'layer_map', 'kw': 'DZ'}, old, True) == {'fig': 'layer_map'}


def test_an_older_core_shows_nothing_new(qtbot, flagged):
    for c in flagged.calls:
        if c['path'].startswith('/api/meta'):
            c['response'] = copy.deepcopy(c['response'])
            for k in ('geometry_keywords', 'grid_quality'):
                c['response'].pop(k)
        if c['path'] == '/api/view' and c['body']['spec'].get('metric') == 'bulk_volume':
            c['body'] = {'spec': {'fig': 'grid_quality', 'version_id': 1}}       # asked without a metric
            c['response'] = copy.deepcopy(c['response'])
            del c['response']['stats']                                         # a Core without #506's stats
    w = _workbench(qtbot, flagged)
    w.view_combo.setCurrentText('grid_quality')
    assert 'metric' not in w._arg_widgets
    w.view_combo.setCurrentText('layer_map')
    assert 'DZ' not in [w._arg_widgets['kw'].itemData(i) for i in range(w._arg_widgets['kw'].count())]
    w.view_combo.setCurrentText('grid_quality')
    assert _rows(w) == [['Grid quality', 'not given by Core (this Core predates #506)']]


def test_a_built_model_shows_its_constant_dx(qtbot, built):
    w = _workbench(qtbot, built)
    _grid_quality(w, 'dx')
    st = _recorded(built, fig='grid_quality', metric='dx')['stats']['stats']
    got = {r[0].strip(): r[1] for r in _rows(w)}
    assert got['Min'] == got['Max'] == _fmt(st['min']) and st['min'] == st['max']


def test_comments_on_a_grid_quality_view_store_cores_spec(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    _grid_quality(w, 'aspect_hv')
    w.comment_input.setText('Aspect ratio 100 at the thin cell')
    w._post_comment()
    (posted,) = flagged.posted
    assert posted['view'] == {'fig': 'grid_quality', 'version_id': 1, 'metric': 'aspect_hv'} \
        and 'flags' not in str(posted)


@pytest.mark.real_core
def test_live_core_grid_quality(qtbot, tmp_path):
    """Core's live ReviewApp on the flagged grid: the flags, a flag's cells and the active map."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_grid_quality_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, vid = rec.build(tmp_path)['flagged']
    app = ReviewApp(cfg, vid, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), vid)
        _grid_quality(w, 'dz')
        w.stats_table.itemClicked.emit(_flag_item(w, 'inverted'), 0)
        assert w.finding_target_combo.itemText(0) == 'Cell I 2, J 1, K 2'
        w.view_combo.setCurrentText('layer_map')
        box = w._arg_widgets['kw']
        box.setCurrentIndex(box.findData('ACTIVE'))
        assert decode_figure(w.canvas._figure)['data'][0]['colorbar']['ticktext'] == ['inactive', 'active']
    finally:
        srv.shutdown()
        app.con.close()
