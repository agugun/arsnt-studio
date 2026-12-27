"""Imported grids' sections by depth, and faults on layer maps and sections (M0D.14, #202; G01/G02, rule Geo.GRID).

Core's own answers (tools/record_geo_depth_sections_fixture.py, agugun/arsnt#535) for two models:
  imported  Core's synthetic 6x5x3 corner-point grid through Core's grid import: rotated, leaning pillars, a throw
            between i 3 and i 4, FAULTS F1 on the X face of i 3 (J 1-5, K 1-3, and again J 1, K 1), MULTFLT 0.1
  built     a model Core builds from its synthetic tops and logs: layer depths, no faults
Studio draws Core's figure and shows Core's served basis and faults; it computes none of them.
"""
import copy
import importlib.util
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF

from arsnt_studio.plot_canvas import NativePlotCanvas, _cell_edges, _evenly_spaced
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_sections import Replay

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-depth-sections.json.gz'
TOOLS = Path(__file__).parents[1] / 'tools'
ALONG_X = {'fig': 'section', 'kw': 'PORO', 'cell': [1, 2], 'along': 'x'}
ALONG_Y = {'fig': 'section', 'kw': 'PORO', 'cell': [1, 1], 'along': 'y'}


def _replay(model, edit=None):
    r = Replay(FIXTURE)
    r.calls = [c for c in r.calls if c['model'] == model]
    if edit:
        r.calls = copy.deepcopy(r.calls)
        for c in r.calls:
            edit(c)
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
    """A view as Studio's controls send it (the recorder's steps)."""
    w._building_controls = True
    w.view_combo.setCurrentText(spec['fig'])
    w._building_controls = False
    w._rebuild_view_controls()
    w._restore_controls(w._checked_selection(spec, w._meta or {}, False))
    w._fetch_and_render_view()
    assert all((w._current_spec or {}).get(k) == v for k, v in spec.items()), w._current_spec


def _role(fig, role):
    return next(t for t in fig['data'] if (t.get('meta') or {}).get('role') == role)


def _clicks(canvas):
    got = []
    canvas.point_clicked.connect(lambda role, point: got.append((role, point)))
    return got


# ---------------------------------------------------------------- D3, D4: Core's basis and faults
def test_a_section_by_depth_says_so_and_lists_its_faults(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, ALONG_X)
    assert w.basis_label.text() == ('By depth from the cell geometry · horizontal: distance along row j (m) · '
                                    'vertical: depth (m)')
    assert 'layers by index' not in w.basis_label.text() and 'cell indices' not in w.basis_label.text()
    assert w.basis_label.toolTip() == 'Core: by depth from the cell geometry; length unit m'
    assert w.picture_faults_label.isVisible() and w.picture_faults_label.text() == 'Faults drawn: F1 (1 record)'
    _show(w, ALONG_Y)                                            # X faces don't cross a column: Core's empty list
    assert w.picture_faults_label.text() == 'No FAULTS cross this section'
    assert w.basis_label.text().endswith('horizontal: distance along column i (m) · vertical: depth (m)')


def test_layer_maps_list_the_faults_on_their_layer(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, {'fig': 'layer_map', 'kw': 'PORO', 'layer': 1})
    assert w.picture_faults_label.text() == 'Faults drawn: F1 (2 records)'
    assert w.basis_label.text().startswith('Grid-index view (i, j: cell indices, not distances)')
    f = _role(w._core_figure, 'faults')
    assert 'F1 (X) · MULTFLT 0.1' in [t for t in f['text'] if t]
    _show(w, {'fig': 'layer_map', 'kw': 'PORO', 'layer': 3})
    assert w.picture_faults_label.text() == 'Faults drawn: F1 (1 record)'


def test_a_built_model_and_an_earlier_core_keep_todays_wording(qtbot, built):
    w = _workbench(qtbot, built)
    _show(w, {'fig': 'section', 'kw': 'PORO', 'cell': [2, 2], 'along': 'x'})
    assert w.basis_label.text().startswith('Physical coordinates (Core areal grid)')
    assert 'layers by index' not in w.basis_label.text()
    assert not w.picture_faults_label.isVisible()


def test_an_earlier_core_without_a_basis_says_layers_by_index(qtbot):
    def strip(c):
        st = (c['response'] or {}).get('stats')
        if isinstance(st, dict):
            for k in ('basis', 'length_unit', 'faults'):
                st.pop(k, None)
    core = _replay('imported', strip)
    try:
        w = _workbench(qtbot, core)
        _show(w, ALONG_X)
        assert w.basis_label.text().startswith('Grid-index view') and \
            w.basis_label.text().endswith('layers by index: no depths in this model')
        assert not w.picture_faults_label.isVisible()
    finally:
        core.close()


# ---------------------------------------------------------------- D2: clicks
def test_a_click_on_the_section_reaches_cores_cell(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, ALONG_X)
    w._on_canvas_clicked('section', {'x': 300, 'y': 2024})       # the recorded click: cell (4, 2, 1)
    assert w._active_anchor == {'cell': [4, 2, 1], 'kw': 'PORO'}
    assert w.section_i_btn.isVisible() and w.section_j_btn.isVisible()


def test_layer_lines_dont_take_a_click(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, ALONG_X)
    c = w.canvas
    c.grab()                                                     # painted: the subplot as drawn
    sp = c._subplots[0]
    line = next(t for t in w._core_figure['data'] if (t.get('meta') or {}).get('role') == 'skip'
                and t.get('mode') == 'lines')
    vertex = c._data_to_px(sp, float(line['x'][3]), float(line['y'][3]))
    got = _clicks(c)
    c._emit_click_anchor(sp, QPointF(vertex.x(), vertex.y() + 3))  # 3 px below a layer top, inside the cell
    assert [r for r, _ in got] == ['section']


def test_a_click_on_a_fault_shows_its_text_and_pins_nothing(qtbot, imported):
    w = _workbench(qtbot, imported)
    _show(w, ALONG_X)
    c = w.canvas
    c.grab()                                                     # painted: the subplot as drawn
    sp = c._subplots[0]
    f = _role(w._core_figure, 'faults')
    a = c._data_to_px(sp, float(f['x'][0]), float(f['y'][0]))
    b = c._data_to_px(sp, float(f['x'][1]), float(f['y'][1]))
    mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)        # the middle of the line, far from its ends
    got = _clicks(c)
    asked = len(imported.asked)
    c._emit_click_anchor(sp, mid)
    assert got[-1][0] == 'faults' and got[-1][1]['text'] == 'F1 (X) · MULTFLT 0.1'
    assert w.selection_notice.text() == 'Fault: F1 (X) · MULTFLT 0.1 (nothing pinned)'
    assert w._active_anchor is None and len(imported.asked) == asked      # Core not asked: it has no anchor
    c._emit_click_anchor(sp, QPointF(mid.x() + 12, mid.y()))      # beside the line: the cell below
    assert got[-1][0] == 'section'


# ---------------------------------------------------------------- D1: uneven heatmap columns
def test_cell_edges_and_even_spacing():
    assert _evenly_spaced([1.0, 2.0, 3.0]) and _evenly_spaced([0.0, 100.0]) and not _evenly_spaced([0.0, 1.0, 3.0])
    assert _cell_edges([0.0, 1.0, 3.0]) == [-0.5, 0.5, 2.0, 4.0]
    assert _cell_edges([5.0]) == [4.5, 5.5]


def _colour_at(canvas, x, y):
    sp = canvas._subplots[0]
    p = canvas._data_to_px(sp, x, y).toPoint()
    return canvas.grab().toImage().pixelColor(p.x(), p.y()).name()


def test_uneven_columns_are_drawn_between_their_midpoints(qtbot):
    c = NativePlotCanvas()
    qtbot.addWidget(c)
    c.resize(600, 400)
    c.show()
    fig = {'data': [{'type': 'heatmap', 'x': [0.0, 1.0, 3.0], 'y': [0.0, 1.0], 'z': [[0.0, 0.5, 1.0], [0.0, 0.5, 1.0]],
                     'colorscale': 'Viridis', 'showscale': False}],
           'layout': {'xaxis': {'range': [-0.5, 4.0]}, 'yaxis': {'range': [-0.5, 1.5]}}}
    c.set_figure(fig)
    c.grab()                                                     # painted: the subplot as drawn
    col1 = _colour_at(c, 1.0, 0.5)
    assert _colour_at(c, 0.7, 0.5) == col1                       # past the midpoint 0.5: column 2 (an even image
    assert _colour_at(c, 1.8, 0.5) == col1                       # would end column 1 at 0.83)
    assert _colour_at(c, 2.2, 0.5) == _colour_at(c, 3.0, 0.5) != col1   # past 2.0: column 3 (even: 2.17)
    assert _colour_at(c, 0.3, 0.5) == _colour_at(c, 0.0, 0.5) != col1


# ---------------------------------------------------------------- live Core
@pytest.mark.real_core
def test_live_core_section_by_depth(qtbot, tmp_path):
    """Core's live ReviewApp on its synthetic imported grid: the section by depth and the fault it crosses."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('rec', TOOLS / 'record_geo_depth_sections_fixture.py')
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
        _show(w, ALONG_X)
        assert w.basis_label.text().startswith('By depth from the cell geometry')
        assert w.picture_faults_label.text() == 'Faults drawn: F1 (1 record)'
    finally:
        srv.shutdown()
        app.con.close()
