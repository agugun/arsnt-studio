"""An imported grid's layer map in map coordinates (M0D.15, #208; G01, rule Geo.GRID).

Core's own answers (tools/record_geo_map_layer_fixture.py, agugun/arsnt#540) for two models:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import: i axis 30 degrees from east, a
            throw between i 3 and i 4, FAULTS F1 (MULTFLT 0.1), SATNUM 1 for i 1-3 and 2 for i 4-6
  built     a model Core builds from its synthetic tops and logs: no map choice
Studio draws Core's triangles flat and asks Core which cell a click is in; it computes no geometry.
"""
import importlib.util
import math
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF

from arsnt_studio.plot_canvas import NativePlotCanvas, _resolve_colorscale, _sample_stops
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_depth_sections import _clicks
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-map-layer.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'
MAP = {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1, 'axes': 'map'}
FILTERED = {**MAP, 'filter': {'region': {'kw': 'SATNUM', 'ids': [2]}}}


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


def _show(w, spec):
    w._building_controls = True
    w.view_combo.setCurrentText(spec['fig'])
    w._building_controls = False
    w._rebuild_view_controls()
    w._restore_controls(w._checked_selection(spec, w._meta or {}, False))
    w._fetch_and_render_view()


def _trace(fig, role):
    return next(t for t in fig['data'] if (t.get('meta') or {}).get('role') == role)


def _centre(tr, n):
    xs, ys = tr['x'][4 * n:4 * n + 4], tr['y'][4 * n:4 * n + 4]
    return sum(xs) / 4, sum(ys) / 4


def _pixel(c, x, y):
    sp = c._subplots[0]
    p = c._data_to_px(sp, x, y).toPoint()
    return c.grab().toImage().pixelColor(p.x(), p.y())


# ---------------------------------------------------------------- D1: the choice
def test_the_axes_choice_is_offered_only_where_core_lists_it(qtbot, imported, built):
    w = _workbench(qtbot, imported)
    _show(w, {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1})
    box = w._arg_widgets['axes']
    assert [(box.itemText(i), box.itemData(i)) for i in range(box.count())] == \
        [('Cell indices', 'index'), ('Map coordinates', 'map')]
    assert 'axes' not in w._current_spec                      # Core's default, not sent
    box.setCurrentIndex(1)
    assert w._current_spec['axes'] == 'map'
    w._arg_widgets['layer'].setValue(3)                       # kept when the layer changes
    assert w._current_spec == {**MAP, 'layer': 3, 'log': False, 'version_id': 1}
    b = _workbench(qtbot, built)
    _show(b, {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1})
    assert 'axes' not in b._arg_widgets
    kept = b._checked_selection(MAP, b._meta, True)          # a revision without the choice
    assert 'axes' not in kept and 'map coordinates are not available in this revision' in b.selection_notice.text()


# ---------------------------------------------------------------- D5: basis and faults lines
def test_the_basis_and_faults_lines(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, MAP)
    assert w.basis_label.text() == "Map coordinates (each cell's top face) · horizontal: x (m) · vertical: y (m)"
    assert w.basis_label.toolTip() == 'Core: axes map; length unit m'
    assert w.picture_faults_label.text() == 'Faults drawn: F1 (2 records)'
    _show(w, {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1})
    assert w.basis_label.text().startswith('Grid-index view')


# ---------------------------------------------------------------- D2, D3: drawing
def test_cores_triangles_are_filled_with_each_cells_colour(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, MAP)
    c = w.canvas
    c.grab()
    mesh = _trace(w._core_figure, 'layer')
    lut, stops = _resolve_colorscale(mesh.get('colorscale'))
    lo, hi = mesh['cmin'], mesh['cmax']
    for n in (0, 9, 29):                                      # three cells, three values
        v = mesh['intensity'][2 * n]
        t = (v - lo) / (hi - lo)
        want = lut[int(round(t * 255))] if lut is not None else _sample_stops(stops, t)
        got = _pixel(c, *_centre(mesh, n))
        assert (got.red(), got.green(), got.blue()) == pytest.approx(want, abs=2)
    assert c._colorbar is not None and c._colorbar.title == 'PORO'
    sp = c._subplots[0]
    assert (sp.x_title, sp.y_title) == ('x (m)', 'y (m)')


def test_left_out_cells_are_grey(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, FILTERED)
    c = w.canvas
    c.grab()
    out = _pixel(c, *_centre(_trace(w._core_figure, 'filtered_out'), 0))
    assert max(out.red(), out.green(), out.blue()) - min(out.red(), out.green(), out.blue()) <= 2   # Core's
    # translucent grey over the plot background (#FAFBFC: a tint of blue)
    kept = _pixel(c, *_centre(_trace(w._core_figure, 'layer'), 0))
    assert max(kept.red(), kept.green(), kept.blue()) - min(kept.red(), kept.green(), kept.blue()) > 20


def _scale(c):
    sp = c._subplots[0]
    a, b = c._data_to_px(sp, sp.x_min, sp.y_min), c._data_to_px(sp, sp.x_max, sp.y_max)
    return abs(b.x() - a.x()) / (sp.x_max - sp.x_min), abs(b.y() - a.y()) / (sp.y_max - sp.y_min)


def test_x_and_y_keep_one_scale_through_resizes_and_zoom(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, MAP)
    c = w.canvas
    for size in ((900, 380), (380, 900)):
        c.setFixedSize(*size)
        c.grab()
        sx, sy = _scale(c)
        assert sx == pytest.approx(sy, rel=1e-6)
    sp = c._subplots[0]
    sp.x_min, sp.x_max = sp.x_min + 100, sp.x_max - 100       # a zoom in x only
    c.grab()
    sx, sy = _scale(c)
    assert sx == pytest.approx(sy, rel=1e-6)


def test_a_figure_from_another_angle_is_refused(qtbot):
    c = NativePlotCanvas()
    qtbot.addWidget(c)
    mesh = {'type': 'mesh3d', 'x': [0, 1, 0], 'y': [0, 0, 1], 'z': [0, 0, 0], 'i': [0], 'j': [1], 'k': [2]}
    for camera in ({'eye': {'x': 1, 'y': 1, 'z': 1}, 'projection': {'type': 'orthographic'}},
                   {'eye': {'x': 0, 'y': 0, 'z': 2}, 'projection': {'type': 'perspective'}}, {}):
        c.set_figure({'data': [mesh], 'layout': {'scene': {'camera': camera}}})
        assert c._empty_text == 'ARSNT Core sent a 3D view Studio does not draw: not drawn.'
    c.set_figure({'data': [{**mesh, 'type': 'surface'}], 'layout': {}})
    assert c._empty_text.endswith('a 3D view Studio does not draw: not drawn.')
    c.set_figure({'data': [mesh], 'layout': {'scene': {'camera': {'eye': {'x': 0, 'y': 0, 'z': 2},
                                                                   'projection': {'type': 'orthographic'}}}}})
    assert c._subplots and c._figure is not None


# ---------------------------------------------------------------- D4: clicks
def test_a_click_in_a_cell_sends_the_point_never_a_corner(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, MAP)
    c = w.canvas
    c.grab()
    sp = c._subplots[0]
    mesh = _trace(w._core_figure, 'layer')
    x, y = _centre(mesh, 1 * 6 + 3)                           # cell (4, 2, 1)
    got = _clicks(c)
    c._emit_click_anchor(sp, c._data_to_px(sp, x, y))
    role, point = got[-1]
    assert role == 'layer'
    corners = list(zip(mesh['x'], mesh['y']))
    assert min(math.hypot(point['x'] - a, point['y'] - b) for a, b in corners) > 20     # a point, not a vertex
    w._on_canvas_clicked('layer', {'x': round(x), 'y': round(y)})   # the recorded click
    assert w._active_anchor == {'cell': [4, 2, 1], 'kw': 'PORO'}


def test_a_click_on_a_left_out_cell_and_on_a_fault(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, FILTERED)
    c = w.canvas
    c.grab()
    sp = c._subplots[0]
    x, y = _centre(_trace(w._core_figure, 'filtered_out'), 0)
    got = _clicks(c)
    c._emit_click_anchor(sp, c._data_to_px(sp, x, y))
    assert got[-1][0] == 'filtered_out'
    w._on_canvas_clicked('filtered_out', {'x': round(x), 'y': round(y)})
    assert w._active_anchor == {'cell': [1, 1, 1], 'kw': 'PORO'}
    f = _trace(w._core_figure, 'faults')
    a, b = c._data_to_px(sp, f['x'][0], f['y'][0]), c._data_to_px(sp, f['x'][1], f['y'][1])
    c._emit_click_anchor(sp, QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2))
    assert got[-1][0] == 'faults'
    assert w.selection_notice.text() == 'Fault: F1 (X) · MULTFLT 0.1 (nothing pinned)'


# ---------------------------------------------------------------- D6: finding markers
def test_finding_cells_are_not_marked_on_a_map_in_map_coordinates(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, MAP)
    w._finding_targets = [{'cell': [4, 2, 1]}]
    assert w._overlay_points(w._core_figure, w._current_spec) == \
        ([], [], 'cells are marked on layer maps on cell indices')


# ---------------------------------------------------------------- live Core
@pytest.mark.real_core
def test_live_core_map_layer(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: the map in map coordinates and a click in a cell."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_map_layer_fixture.py')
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
        _show(w, MAP)
        assert w.basis_label.text().startswith("Map coordinates (each cell's top face)")
        x, y = _centre(_trace(w._core_figure, 'layer'), 1 * 6 + 3)
        w._on_canvas_clicked('layer', {'x': x, 'y': y})
        assert w._active_anchor == {'cell': [4, 2, 1], 'kw': 'PORO'}
    finally:
        srv.shutdown()
        app.con.close()
