"""Volumes by layer, zone and region with Core's numbers, and region maps (M0D.5, #143; G07/G08).

Core's own answers (tools/record_geo_region_volumes_fixture.py, agugun/arsnt#504) for two models:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import, twice (versions 1 and 2): two
            SATNUM regions, two inactive cells, no NTG
  built     a model Core builds from its synthetic tops and logs: volumes by zone
Studio lists Core's volumes and passes Core's figure through; it computes none of them. How the canvas draws Core's
region colours and axis labels is #144's.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest

from arsnt_studio.plot_canvas import NativePlotCanvas, decode_figure
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-region-volumes.json.gz'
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


def _items(box):
    return [(box.itemText(i), box.itemData(i)) for i in range(box.count())]


def _table(w):
    t = w.stats_table
    heads = [t.headerItem().text(c) for c in range(t.columnCount())]
    rows = [[t.topLevelItem(i).text(c) for c in range(t.columnCount())] for i in range(t.topLevelItemCount())]
    return heads, rows


def _recorded(core, **spec):
    return next(c['response'] for c in core.calls if c['path'] == '/api/view'
                and all(c['body']['spec'].get(k) == v for k, v in spec.items())
                and ('base_version_id' in spec or 'base_version_id' not in c['body']['spec']))


def _fmt(v):
    return f'{v:,}' if isinstance(v, int) else (f'{v:,.6g}' if abs(v) < 1e6 else f'{v:,.0f}')


def test_controls_offer_only_cores_groupings_and_versions(qtbot, imported, built):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('volumes')
    assert _items(w._arg_widgets['by']) == [('layer', 'layer'), ('SATNUM', 'SATNUM')]
    assert _items(w._arg_widgets['base_version_id']) == [('None', 0), ('v2', 2)]
    assert imported.views()[-1] == {'fig': 'volumes', 'version_id': 1, 'by': 'layer'}      # "None": no comparison
    b = _workbench(qtbot, built)
    b.view_combo.setCurrentText('volumes')
    assert _items(b._arg_widgets['by']) == [('layer', 'layer'), ('zone', 'zone')]
    assert not b._arg_widgets['base_version_id'].isEnabled()                              # one version only


def test_the_table_is_cores_rows_totals_units_and_notes(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('volumes')
    w._arg_widgets['by'].setCurrentIndex(1)                                             # SATNUM
    st = _recorded(imported, fig='volumes', version_id=1, by='SATNUM')['stats']
    heads, rows = _table(w)
    assert heads[:5] == ['Group by SATNUM', 'Active cells', 'Bulk (m3)', 'Net rock (m3)', 'Pore (rm3)']
    for r, got in zip(st['rows'], rows):
        assert got[:5] == [r['group'], _fmt(r['active_cells']), _fmt(r['bulk']), _fmt(r['net']), _fmt(r['pore'])]
        assert got[6] == '—'                                                            # no NTG: no count
    total = rows[len(st['rows'])]
    assert total[:5] == ['Total', '88', _fmt(st['totals']['bulk']), _fmt(st['totals']['net']),
                         _fmt(st['totals']['pore'])]
    text = [r[0] for r in rows]
    assert 'Inactive cells: 2 · active cells without a geometry: 0' in text
    assert f"Convention: {st['convention']}" in text and 'PORO taken as net porosity' in st['convention']
    assert 'Note: no NTG in this model: NTG 1, net rock volume equals bulk volume' in text
    assert w.stats_table.isVisible()
    w.view_combo.setCurrentText('layer_map')
    assert not w.stats_table.isVisible()


def test_a_comparison_lists_this_base_and_the_difference_by_group(qtbot, imported):
    w = _workbench(qtbot, imported, vid=2)
    w.view_combo.setCurrentText('volumes')
    w._arg_widgets['by'].setCurrentIndex(1)
    w._arg_widgets['base_version_id'].setCurrentIndex(1)                                # v1
    assert imported.views()[-1] == {'fig': 'volumes', 'version_id': 2, 'by': 'SATNUM', 'base_version_id': 1}
    heads, rows = _table(w)
    assert heads[:3] == ['Group by SATNUM', 'Version', 'Active cells']
    st = _recorded(imported, fig='volumes', version_id=2, by='SATNUM', base_version_id=1)['stats']
    c = st['compare'][0]
    assert rows[0][:4] == ['1', 'this version', _fmt(c['active_cells']['this']), _fmt(c['bulk']['this'])]
    assert rows[1][:4] == ['1', 'base v1', _fmt(c['active_cells']['base']), _fmt(c['bulk']['base'])]
    assert rows[2][:4] == ['1', 'difference', '0', '0']
    # a group in one version only, as Core marks it (the recorded versions share their groups: answer edited)
    for call in imported.calls:
        if call['path'] == '/api/view' and call['body']['spec'].get('base_version_id'):
            call['response'] = copy.deepcopy(call['response'])
            g = call['response']['stats']['compare'][1]
            g['in'] = 'this'
            for m in ('active_cells', 'bulk', 'net', 'pore'):
                g[m] = {'this': g[m]['this'], 'base': None, 'difference': None}
    w._fetch_and_render_view()
    _, rows = _table(w)
    assert rows[4][1:3] == ['base v1', 'not in the base version'] and rows[5][2] == 'not in both versions'
    assert rows[3][2] == _fmt(st['compare'][1]['active_cells']['this'])


def test_missing_keys_and_an_older_core_say_so(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('volumes')
    for c in imported.calls:
        if c['path'] == '/api/view' and c['body']['spec'] == {'fig': 'volumes', 'version_id': 1, 'by': 'layer'}:
            c['response'] = copy.deepcopy(c['response'])
            del c['response']['stats']['units']
            del c['response']['stats']['rows'][0]['bulk']
    w._fetch_and_render_view()
    heads, rows = _table(w)
    assert heads[2] == 'Bulk (unit not given by Core)' and rows[0][2] == 'not given by Core'
    for c in imported.calls:
        if c['path'] == '/api/view' and c['body']['spec'] == {'fig': 'volumes', 'version_id': 1, 'by': 'layer'}:
            del c['response']['stats']
    w._fetch_and_render_view()
    assert _table(w)[1] == [['Volumes', 'not given by Core (this Core predates #504)']]


def test_a_core_without_meta_volumes_gets_no_volume_controls(qtbot, imported):
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response'].pop('volumes')
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('volumes')
    assert 'by' not in w._arg_widgets and 'base_version_id' not in w._arg_widgets


def test_bars_and_axis_labels_are_cores(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('volumes')
    w._arg_widgets['by'].setCurrentIndex(1)                                             # zone
    res = _recorded(built, fig='volumes', by='zone')
    drawn, sent = decode_figure(w.canvas._figure), decode_figure(res['figure'])
    assert drawn['layout']['xaxis']['ticktext'] == sent['layout']['xaxis']['ticktext'] == \
        [r['group'] for r in res['stats']['rows']]                                      # zone names, Core's
    for d, s in zip(drawn['data'], sent['data']):
        assert NativePlotCanvas._bar_rects(d) == NativePlotCanvas._bar_rects(s) is not None
    w.canvas.grab()


def test_a_region_map_passes_cores_colours_through(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('layer_map')
    w._arg_widgets['kw'].setCurrentText('SATNUM')
    assert imported.views()[-1] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'SATNUM', 'layer': 1, 'log': False}
    hm = decode_figure(w.canvas._figure)['data'][0]
    sent = decode_figure(_recorded(imported, fig='layer_map', kw='SATNUM')['figure'])['data'][0]
    for key in ('colorscale', 'zmin', 'zmax', 'colorbar', 'hovertemplate'):
        assert hm[key] == sent[key]
    assert hm['colorbar']['tickvals'] == [1.0, 2.0] and len({c for _, c in hm['colorscale']}) == 2
    w.canvas.grab()


def test_a_bar_click_pins_its_layer_and_a_region_bar_pins_nothing(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('volumes')
    w._on_canvas_clicked('volumes', {'x': 2, 'y': 1, 'text': '2'})
    assert w._active_anchor == {'layer': 2}
    w._set_anchor(None, '')
    w._arg_widgets['by'].setCurrentIndex(1)
    w._on_canvas_clicked('volumes', {'x': 1, 'y': 1, 'text': '1'})
    assert w._active_anchor is None and 'no anchor for a region bar' in w.selection_notice.text()


def test_a_grouping_or_version_the_revision_lacks_is_said(qtbot, imported, built):
    meta_b = next(c['response'] for c in built.calls if c['path'].startswith('/api/meta'))
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    kept = w._checked_selection({'fig': 'volumes', 'by': 'SATNUM', 'base_version_id': 7}, meta_b, True)
    assert kept == {'fig': 'volumes'}                                                   # Core's default grouping
    note = w.selection_notice.text()
    assert 'volumes by SATNUM are not available in this revision' in note and 'version id 7' in note
    meta_i = next(c['response'] for c in imported.calls if c['path'].startswith('/api/meta'))
    spec = {'fig': 'volumes', 'by': 'SATNUM', 'base_version_id': 2}
    assert w._checked_selection(spec, meta_i, True) == spec and not w.selection_notice.text()


def test_comments_on_a_volumes_view_store_cores_spec(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('volumes')
    w.comment_input.setText('Region 2 pore volume looks high')
    w._post_comment()
    (posted,) = imported.posted
    assert posted['view'] == {'fig': 'volumes', 'version_id': 1, 'by': 'layer'} and 'stats' not in str(posted)


@pytest.mark.real_core
def test_live_core_region_volumes(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic corner-point grid: the volume totals and a region map."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_region_volumes_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    (cfg, v1, _v2), _built = rec.build(tmp_path)
    app = ReviewApp(cfg, v1, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v1)
        w.view_combo.setCurrentText('volumes')
        w._arg_widgets['by'].setCurrentText('SATNUM')
        heads, rows = _table(w)
        assert heads[4] == 'Pore (rm3)' and [r[0] for r in rows[:3]] == ['1', '2', 'Total'] and rows[2][1] == '88'
        w.view_combo.setCurrentText('layer_map')
        w._arg_widgets['kw'].setCurrentText('SATNUM')
        assert decode_figure(w.canvas._figure)['data'][0]['colorbar']['tickvals'] == [1.0, 2.0]
    finally:
        srv.shutdown()
        app.con.close()
