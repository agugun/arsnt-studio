"""Vertical property profiles with Core's numbers (M0D.7, #151; G06, rule Geo.PROP).

Core's own answers (tools/record_geo_profiles_fixture.py, agugun/arsnt#509) for three models:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import: no wells, two inactive cells in
            layer 3 (column 1, 1 among them), SATNUM regions
  flagged   #146's synthetic 4x3x3 grid: an inactive pinched-out cell at the top of column 1, 1
  built     a model Core builds from its synthetic tops and logs: wells A-D, zones
Studio lists Core's rows and passes Core's figure through; it computes none of them. How the canvas draws Core's
bands and zone names is #149's.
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

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-profiles.json.gz'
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


def _table(w):
    t = w.stats_table
    heads = [t.headerItem().text(c) for c in range(t.columnCount())]
    rows = [[t.topLevelItem(i).text(c) for c in range(t.columnCount())] for i in range(t.topLevelItemCount())]
    return heads, rows


def _recorded(core, **spec):
    return next(c['response'] for c in core.calls if c['path'] == '/api/view'
                and all(c['body']['spec'].get(k) == v for k, v in spec.items()))


def _profile(w, kw=None, column=None):
    w.view_combo.setCurrentText('profile')
    if column is not None:
        w._arg_widgets['through'].setCurrentIndex(w._arg_widgets['through'].findData('cell'))
        w._arg_widgets['cell_i'].setValue(column[0])
        w._arg_widgets['cell_j'].setValue(column[1])
    if kw is not None:
        w._arg_widgets['kw'].setCurrentText(kw)


def test_controls_are_cores_keywords_and_a_column_on_an_imported_grid(qtbot, imported):
    w = _workbench(qtbot, imported)
    w.view_combo.setCurrentText('profile')
    assert _items(w._arg_widgets['through']) == [('Column (I, J)', 'cell')]                 # no wells: no well option
    assert [t for t, _ in _items(w._arg_widgets['kw'])] == ['PERMX', 'PERMY', 'PERMZ', 'PORO', 'SATNUM']
    assert 'along' not in w._arg_widgets and 'DZ' not in [d for _, d in _items(w._arg_widgets['kw'])]
    assert imported.views()[-1] == {'fig': 'profile', 'version_id': 1, 'kw': 'PERMX', 'column': [4, 3], 'log': False}
    _profile(w, 'PORO', [1, 1])
    assert imported.views()[-1] == {'fig': 'profile', 'version_id': 1, 'kw': 'PORO', 'column': [1, 1], 'log': False}


def test_a_built_model_offers_its_wells_and_restores_cores_echo_as_a_well(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('profile')
    assert _items(w._arg_widgets['through']) == [('Well', 'well'), ('Column (I, J)', 'cell')]
    assert built.views()[-1] == {'fig': 'profile', 'version_id': 1, 'kw': 'NTG', 'well': 'A', 'log': False}
    echo = _recorded(built, kw='PORO', well='C')['spec']
    assert echo['column'] == [3, 9]
    w._restore_controls({**echo, 'fig': 'profile'})
    assert w._arg_widgets['through'].currentData() == 'well' and w._arg_widgets['well'].currentText() == 'C'
    w._fetch_and_render_view()
    assert built.views()[-1] == {'fig': 'profile', 'version_id': 1, 'kw': 'PORO', 'well': 'C', 'log': False}


def test_the_table_is_cores_rows_with_inactive_cells_never_shown_as_values(qtbot, imported):
    w = _workbench(qtbot, imported)
    _profile(w, 'PORO', [1, 1])
    st = _recorded(imported, kw='PORO', column=[1, 1])['stats']
    heads, rows = _table(w)
    assert heads == ['Layer', 'Top (m)', 'Base (m)', 'Thickness (m)', 'State', 'Pinched', 'PORO']
    r0 = st['rows'][0]
    assert rows[0] == ['1', f"{r0['top']:,.6g}", f"{r0['base']:,.6g}", f"{r0['thickness']:,.6g}", 'value', '',
                       f"{r0['value']:,.6g}"]
    assert rows[2][4] == 'inactive (ACTNUM 0)' and rows[2][6] == '—'                     # Core has a value: not shown
    assert st['rows'][2]['value'] is not None
    text = [r[0] for r in rows[3:]]
    assert text[0] == 'Cells with a value: 2 · inactive: 1 · active without a value: 0 · pinched: 0'
    assert text[1] == f"Depth: {st['depth_basis']}"
    assert any(t.startswith('Outside QC limit above 0.4') for t in text)
    assert f"Layer 1 to 2 at {st['transitions'][0]['depth']:,.6g}: {st['transitions'][0]['change']:,.6g}" in text
    assert 'Layer 2 to 3 at' in text[-1] and text[-1].endswith('a cell without a value on either side')
    assert w.stats_table.isVisible()


def test_a_missing_value_and_a_pinched_cell_say_so(qtbot, flagged):
    w = _workbench(qtbot, flagged)
    for c in flagged.calls:                     # no recorded column has an active cell without a value: answer edited
        if c['path'] == '/api/view' and c['body']['spec'].get('column') == [2, 1] and c['body']['spec']['kw'] == 'PORO':
            c['response'] = copy.deepcopy(c['response'])
            c['response']['stats']['rows'][0].update(state='missing', value=None)
    _profile(w, 'PORO', [2, 1])
    _, rows = _table(w)
    assert rows[0][4:] == ['active, no value', '', 'no value']
    _profile(w, 'PORO', [1, 1])
    _, rows = _table(w)
    assert rows[0][4:6] == ['inactive (ACTNUM 0)', 'yes']                               # #146's pinched-out cell


def test_a_row_pins_its_cell_and_offers_a_profile_through_this_column(qtbot, imported):
    w = _workbench(qtbot, imported)
    _profile(w, 'PORO', [1, 1])
    item = w.stats_table.topLevelItem(1)
    w.stats_table.itemClicked.emit(item, 0)
    assert w._active_anchor == {'cell': [1, 1, 2], 'kw': 'PORO'}
    assert w._pinned['source'] == 'ARSNT review workbench (Core profile row)'
    assert w.profile_btn.isVisibleTo(w) and w.section_i_btn.isVisibleTo(w)
    info = w.stats_table.topLevelItem(4)
    w.stats_table.itemClicked.emit(info, 0)                                              # an info row pins nothing
    assert w._active_anchor == {'cell': [1, 1, 2], 'kw': 'PORO'}
    _profile(w, 'PERMX', [4, 3])
    w._set_anchor({'cell': [1, 1, 2], 'kw': 'PORO'}, 'cell 1,1,2 PORO')
    w.open_profile_through_anchor()
    assert imported.views()[-1] == {'fig': 'profile', 'version_id': 1, 'kw': 'PORO', 'column': [1, 1], 'log': False}


def test_a_click_on_a_step_pins_the_cell_core_locates(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('profile')
    loc = next(c for c in built.calls if c['path'] == '/api/locate')
    w._on_canvas_clicked('profile', loc['body']['point'])
    assert w._active_anchor == {'cell': [2, 2, 1], 'kw': 'NTG', 'well': 'A'}


def test_cores_figure_reaches_the_canvas_unchanged(qtbot, imported):
    w = _workbench(qtbot, imported)
    _profile(w, 'PORO', [1, 1])
    drawn = decode_figure(w.canvas._figure)
    sent = decode_figure(_recorded(imported, kw='PORO', column=[1, 1])['figure'])
    assert drawn['layout']['shapes'] == sent['layout']['shapes']
    assert [s['name'] for s in sent['layout']['shapes'] if s['type'] == 'rect'] == ['layer 3 inactive']
    assert drawn['data'][0]['meta'] == {'role': 'profile', 'kw': 'PORO'}
    assert drawn['layout']['yaxis']['autorange'] == 'reversed'
    w.canvas.grab()


def test_a_column_or_well_the_revision_lacks_is_said(qtbot, imported, built):
    meta_i = next(c['response'] for c in imported.calls if c['path'].startswith('/api/meta'))
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    assert w._checked_selection({'fig': 'profile', 'column': [7, 1], 'kw': 'PORO'}, meta_i, True) == \
        {'fig': 'profile', 'kw': 'PORO'}
    assert 'column (7, 1) is outside the grid of this revision (6 x 5)' in w.selection_notice.text()
    echo = {'fig': 'profile', 'kw': 'PORO', 'well': 'A', 'column': [2, 2]}
    assert w._checked_selection(echo, meta_i, True) == {'fig': 'profile', 'kw': 'PORO', 'column': [2, 2]}
    assert 'well A is not in this revision' in w.selection_notice.text()
    meta_b = next(c['response'] for c in built.calls if c['path'].startswith('/api/meta'))
    assert w._checked_selection(echo, meta_b, True) == echo and not w.selection_notice.text()


def test_an_older_core_says_so(qtbot, imported):
    w = _workbench(qtbot, imported)
    for c in imported.calls:
        if c['path'] == '/api/view':
            c['response'] = copy.deepcopy(c['response'])
            c['response'].pop('stats', None)
    _profile(w, 'PORO', [1, 1])
    assert _table(w)[1] == [['Profile', 'not given by Core (this Core predates #509)']]
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response']['views'] = [v for v in c['response']['views'] if v != 'profile']
    o = _workbench(qtbot, imported)
    assert o.view_combo.findText('profile') < 0
    o._set_anchor({'cell': [1, 1, 1], 'kw': 'PORO'}, 'cell 1,1,1 PORO')
    o._show_cell_actions({'cell': [1, 1, 1], 'kw': 'PORO'})
    assert not o.profile_btn.isVisibleTo(o)


def test_comments_on_a_profile_store_cores_spec(qtbot, built):
    w = _workbench(qtbot, built)
    w.view_combo.setCurrentText('profile')
    w.comment_input.setText('NTG steps down at the zone top')
    w._post_comment()
    (posted,) = built.posted
    assert posted['view'] == {'fig': 'profile', 'version_id': 1, 'kw': 'NTG', 'log': False, 'well': 'A',
                              'column': [2, 2]} and 'rows' not in str(posted)


@pytest.mark.real_core
def test_live_core_profiles(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: a column profile through an inactive cell."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_profiles_fixture.py')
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
        _profile(w, 'PORO', [1, 1])
        heads, rows = _table(w)
        assert heads[1] == 'Top (m)' and [r[4] for r in rows[:3]] == ['value', 'value', 'inactive (ACTNUM 0)']
        w.stats_table.itemClicked.emit(w.stats_table.topLevelItem(0), 0)
        assert w._active_anchor == {'cell': [1, 1, 1], 'kw': 'PORO'}
    finally:
        srv.shutdown()
        app.con.close()
