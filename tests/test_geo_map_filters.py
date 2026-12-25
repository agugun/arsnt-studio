"""Core's left-out cells on filtered layer maps, sections and profiles (M0D.10, #171; agugun/arsnt#520).

Core's own answers (tools/record_geo_map_filters_fixture.py, Core 6713b77), recorded by driving this workbench against
Core's live ReviewApp, so every spec is one Studio sends:
  imported  Core's synthetic 6x5x3 corner-point grid: SATNUM 1 (I 1-3) and 2 (I 4-6), sections by layer index
  built     a model Core builds from its synthetic tops and logs: zones TopRes and MidRes, sections by depth
Core draws the cells the filter leaves out in a grey trace of their own (role filtered_out, no scale); Studio draws
it, never lets it set the colour bar, names it in the hover, and shows Core's line and states. It filters nothing.
"""
import copy
import math
import importlib.util
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from arsnt_studio.plot_canvas import decode_figure
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-map-filters.json.gz'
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
        if hasattr(box, 'findText'):
            box.setCurrentText(str(value))
        else:
            box.setValue(value)


def _satnum2(w):
    w.filter_region_kw.setCurrentText('SATNUM')
    w.filter_region_ids.item(1).setCheckState(Qt.Checked)


def _traces(w):
    return [t for t in (w._core_figure or {}).get('data') or []]


def _role(w, role):
    return next(t for t in _traces(w) if (t.get('meta') or {}).get('role') == role)


def _hover(qtbot, w, x, y):
    c = w.canvas
    c._layout_rects()                                 # the subplots' rectangles, as a paint lays them out
    sp = c._subplots[0]
    got = []
    c.hover_changed.connect(got.append)
    qtbot.mouseMove(c, c._data_to_px(sp, x, y).toPoint())
    c.hover_changed.disconnect(got.append)
    return got[-1] if got else ''


def test_a_filtered_layer_map_draws_the_left_out_cells_and_keeps_the_colour_bar(qtbot, imported):
    w = _workbench(qtbot, imported)
    _view(w, 'layer_map', kw='PORO', layer=2)
    plain_bar = (w.canvas._colorbar.zmin, w.canvas._colorbar.zmax, w.canvas._colorbar.title)
    assert not w.picture_filter_label.isVisibleTo(w)
    _satnum2(w)
    assert imported.views()[-1]['filter'] == {'region': {'kw': 'SATNUM', 'ids': [2]}}
    out = _role(w, 'filtered_out')
    assert out['showscale'] is False and any(v is not None for r in out['z'] for v in r)
    bar = w.canvas._colorbar
    assert (bar.zmin, bar.zmax, bar.title) == plain_bar                       # D1: the main trace's, as before
    assert w.picture_filter_label.isVisibleTo(w)
    assert w.picture_filter_label.text() == 'Cell filter: 15 of 30 active cells in this layer pass the filter (SATNUM 2)'
    assert not w.picture_filter_label.font().bold()
    left = _hover(qtbot, w, out['x'][1], out['y'][2])                          # cell (2, 3): SATNUM 1, left out
    assert left.endswith('left out by the cell filter') and 'Z:' not in left
    kept = _hover(qtbot, w, out['x'][4], out['y'][2])                          # cell (5, 3): SATNUM 2, kept
    assert 'Z: ' in kept and 'left out' not in kept


def test_a_click_on_a_left_out_cell_says_it_is_outside_the_filter(qtbot, imported):
    w = _workbench(qtbot, imported)
    _view(w, 'layer_map', kw='PORO', layer=2)
    _satnum2(w)
    out = _role(w, 'filtered_out')
    w._on_canvas_clicked('layer', {'x': out['x'][1], 'y': out['y'][2]})        # as the canvas sends it: main role
    assert w._active_anchor == {'cell': [2, 3, 2], 'kw': 'PORO'}
    assert w.cell_info_label.text().startswith('Core cell (I 2, J 3, K 2) · active · outside the cell filter')


def test_a_layer_the_filter_keeps_nothing_of(qtbot, imported, built):
    for core, steps in ((imported, lambda w: (_view(w, 'profile', kw='PORO'), _satnum2(w),
                                              w.filter_layers_chk.setChecked(True), w.filter_first.setValue(2),
                                              _view(w, 'layer_map', kw='PORO', layer=1))),
                        (built, lambda w: (_view(w, 'section', kw='PORO'),
                                           w.filter_zone.setCurrentText('MidRes'),
                                           _view(w, 'layer_map', kw='PORO', layer=1)))):
        w = _workbench(qtbot, core)
        steps(w)
        main = _traces(w)[0]
        assert not any(math.isfinite(v) for r in main['z'] for v in r)        # nothing kept: Core's blank layer
        bar = w.canvas._colorbar
        assert bar is not None and bar.title == 'PORO'                         # D1: the main trace's set range
        assert (bar.zmin, bar.zmax) == (main['zmin'], main['zmax'])
        assert w.picture_filter_label.text().startswith('Cell filter: no active cell in this layer passes the filter')
        assert w.picture_filter_label.font().bold()


def test_a_trace_without_a_scale_never_sets_the_colour_bar(qtbot):
    from arsnt_studio.plot_canvas import NativePlotCanvas
    c = NativePlotCanvas()
    qtbot.addWidget(c)
    grey = {'type': 'heatmap', 'z': [[1, None], [None, 1]], 'showscale': False, 'zmin': 0, 'zmax': 1,
            'colorscale': [[0, 'rgba(150,150,150,0.55)'], [1, 'rgba(150,150,150,0.55)']],
            'hovertemplate': 'x %{x}<br>left out by the cell filter<extra></extra>'}
    c.set_figure({'data': [{'type': 'heatmap', 'z': [[None, None], [None, None]], 'colorbar': {'title': 'K'}}, grey]})
    assert c._colorbar is None                                                 # no kept cell, no range: none
    c.set_figure({'data': [grey]})
    assert c._colorbar is None


def test_a_section_by_layer_index_and_by_depth(qtbot, imported, built):
    w = _workbench(qtbot, imported)
    _view(w, 'section', kw='PORO')
    _satnum2(w)
    assert _role(w, 'filtered_out')['showscale'] is False
    assert w.picture_filter_label.text() == 'Cell filter: 9 of 18 active cells in this section pass the filter ' \
                                            '(SATNUM 2)'
    b = _workbench(qtbot, built)
    _view(b, 'section', kw='PORO')
    plain = (b.canvas._colorbar.zmin, b.canvas._colorbar.zmax)
    b.filter_zone.setCurrentText('MidRes')
    assert built.views()[-1]['filter'] == {'zone': 'MidRes'}
    assert _role(b, 'filtered_out') and (b.canvas._colorbar.zmin, b.canvas._colorbar.zmax) == plain
    assert b.picture_filter_label.text() == 'Cell filter: 20 of 50 active cells in this section pass the filter ' \
                                            '(zone MidRes)'


def _profile_rows(w):
    t = w.stats_table
    return [[t.topLevelItem(n).text(c) for c in range(t.columnCount())] for n in range(t.topLevelItemCount())]


def test_a_profile_shows_cores_left_out_state_and_count(qtbot, built):
    w = _workbench(qtbot, built)
    _view(w, 'profile', kw='PORO')
    w.filter_zone.setCurrentText('MidRes')
    rows = _profile_rows(w)
    states = [r[4] for r in rows if r[0].isdigit()]
    assert states == ['left out by the cell filter'] * 3 + ['value', 'value']
    left = next(r for r in rows if r[4] == 'left out by the cell filter')
    assert left[6] not in ('', 'no value')                                     # Core's value, shown greyed
    assert any(r[0].endswith('left out by the filter: 3') for r in rows)
    assert w.picture_filter_label.text().startswith('Cell filter: 2 of 5 active cells in this column pass the filter')
    assert 'Not filtered: the well' in w.picture_filter_label.text()           # the well's logs: all drawn
    bands = [s for s in (w._core_figure.get('layout') or {}).get('shapes') or []
             if str(s.get('name', '')).endswith('left out by the cell filter')]
    assert len(bands) == 3 and bands[0]['line']['dash'] == 'dot'


def test_no_filter_line_on_an_unfiltered_view_or_a_table(qtbot, built):
    w = _workbench(qtbot, built)
    _view(w, 'profile', kw='PORO')
    w.filter_zone.setCurrentText('MidRes')
    assert w.picture_filter_label.isVisibleTo(w)
    w.clear_filter()
    _view(w, 'layer_map', kw='PORO', layer=1)
    assert not w.picture_filter_label.isVisibleTo(w)
    assert not any((t.get('meta') or {}).get('role') == 'filtered_out' for t in _traces(w))


def test_an_older_core_sends_no_filter_on_a_map(qtbot, imported):
    for c in imported.calls:
        if c['path'].startswith('/api/meta'):
            c['response'] = copy.deepcopy(c['response'])
            c['response']['filter']['views'] = [v for v in c['response']['filter']['views']
                                                if v not in ('layer_map', 'section', 'profile')]
    w = _workbench(qtbot, imported)
    _view(w, 'layer_map', kw='PORO', layer=2)
    w.filter_region_kw.setCurrentText('SATNUM')
    assert not w.filter_group.isEnabled() or 'filter' not in imported.views()[-1]
    assert 'filter' not in imported.views()[-1] and not w.picture_filter_label.isVisibleTo(w)


@pytest.mark.real_core
def test_live_core_map_filter(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: SATNUM 2 on a layer map, its left-out cells drawn."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_map_filters_fixture.py')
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
        _view(w, 'layer_map', kw='PORO', layer=2)
        _satnum2(w)
        assert w._current_spec['filter'] == {'region': {'kw': 'SATNUM', 'ids': [2]}}
        assert _role(w, 'filtered_out')['showscale'] is False and w.canvas._colorbar.title == 'PORO'
        assert w.picture_filter_label.text().endswith('in this layer pass the filter (SATNUM 2)')
    finally:
        srv.shutdown()
        app.con.close()
