"""Native geo I/J sections, map-to-section navigation and Core cell identity (M0D.1).

Core's own review-API answers for a synthetic 2x2x2 model (tools/record_geo_section_fixture.py) are replayed:
  v1  PORO and PERMX, cell (2, 2, 2) inactive          v2  PORO only (PERMX missing), all active
Both are read by Core from the database alone, so the views are on grid-index axes and sections are by layer.
Studio never turns a click into IJK itself: the cell is Core's answer to /api/locate.
"""
import base64
import gzip
import importlib.util
import json
import math
import struct
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from arsnt_studio.plot_canvas import NativePlotCanvas, TypedArrayError, decode_figure, decode_typed_array
from arsnt_studio.review_client import ReviewClient, ReviewClientError
from arsnt_studio.workbench import NativeQCWorkbench

FIXTURE = Path(__file__).parent / 'fixtures' / 'geo-section-2x2x2.json.gz'
RECORDER = Path(__file__).parents[1] / 'tools' / 'record_geo_section_fixture.py'


def recorded(fixture: Path = FIXTURE):
    with gzip.open(fixture, 'rt') as f:
        return json.load(f)


def _same_spec(a: dict, b: dict) -> bool:
    return {k: v for k, v in a.items()} == {k: v for k, v in b.items()}


class Replay:
    """Core's recorded answers, served on loopback; a request it has no answer for fails the test loudly."""

    def __init__(self, fixture: Path = FIXTURE):
        self.calls = recorded(fixture)['calls']
        self.asked: list[tuple[str, str, dict | None]] = []
        self.posted: list[dict] = []
        replay = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, code, obj):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                replay.asked.append(('GET', self.path, None))
                u = urlparse(self.path)
                vid = int(parse_qs(u.query).get('version_id', ['1'])[-1])
                for c in replay.calls:
                    cu = urlparse(c['path'])
                    if c['method'] == 'GET' and cu.path == u.path and \
                            int(parse_qs(cu.query).get('version_id', ['0'])[-1]) == vid:
                        return self._send(c['status'], c['response'])
                self._send(599, {'ok': False, 'message': f'not recorded: GET {self.path}'})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                replay.asked.append(('POST', self.path, body))
                if self.path == '/api/comments':
                    replay.posted.append(body)
                    return self._send(200, {'ok': True, 'feedback': {'id': len(replay.posted)}})
                for c in replay.calls:
                    if c['method'] != 'POST' or c['path'] != self.path:
                        continue
                    if self.path == '/api/view' and _same_spec(c['body']['spec'], body.get('spec') or {}):
                        return self._send(c['status'], c['response'])
                    if self.path == '/api/locate' and _same_spec(c['body']['spec'], body.get('spec') or {}) \
                            and c['body']['role'] == body.get('role') \
                            and (c['body']['point']['x'], c['body']['point']['y']) in \
                            ((round(body['point']['x']), round(body['point']['y'])),     # a map or section cell
                             (body['point']['x'], body['point']['y'])):                  # a crossplot point, exact
                        return self._send(c['status'], c['response'])
                self._send(599, {'ok': False, 'message': f'not recorded: POST {self.path} {json.dumps(body)}'})

            def log_message(self, *_):
                pass

        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = ReviewClient(f'http://127.0.0.1:{self.server.server_address[1]}', 'T')

    def views(self):
        return [b['spec'] for m, p, b in self.asked if p == '/api/view']

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def core():
    r = Replay()
    yield r
    r.close()


@pytest.fixture
def wb(qtbot, core):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1200, 760)
    w.show()
    w.attach_client(core.client, 1)
    return w


def _view(w, fig):
    w.view_combo.setCurrentText(fig)


def _click_cell(w, i, j):
    """A click on the layer map at cell (i, j): the canvas's own payload; Core answers which cell it is."""
    w._on_canvas_clicked('layer', {'x': float(i) + 0.2, 'y': float(j) - 0.3, 'curveNumber': 0})


# ------------------------------------------------------------------ typed arrays
def test_plotly_typed_arrays_decode_to_the_same_values():
    def typed(code, dtype, values, shape=None):
        out = {'dtype': dtype, 'bdata': base64.b64encode(struct.pack('<' + code * len(values), *values)).decode()}
        return {**out, 'shape': shape} if shape else out
    assert decode_typed_array(typed('b', 'i1', [1, 2])) == [1, 2]
    assert decode_typed_array(typed('H', 'u2', [7, 65535])) == [7, 65535]
    z = decode_typed_array(typed('d', 'f8', [0.1, 0.2, 0.3, math.nan], '2, 2'))
    assert z[0] == [0.1, 0.2] and z[1][0] == 0.3 and math.isnan(z[1][1])
    assert decode_typed_array(typed('f', 'f4', [1.5, 2.5, 3.5, 4.5, 5.5, 6.5], [3, 2])) == [[1.5, 2.5], [3.5, 4.5],
                                                                                            [5.5, 6.5]]
    plain = {'data': [{'type': 'heatmap', 'z': [[1, 2]], 'meta': {'role': 'layer'}}], 'layout': {'title': 'x'}}
    assert decode_figure(plain) == plain
    for bad, match in [({'dtype': 'c16', 'bdata': ''}, 'dtype'), ({'dtype': 'f8', 'bdata': '!!'}, 'base64'),
                       ({'dtype': 'f8', 'bdata': base64.b64encode(b'123').decode()}, 'whole number'),
                       ({**typed('d', 'f8', [1.0, 2.0]), 'shape': '3, 1'}, 'does not hold')]:
        with pytest.raises(TypedArrayError, match=match):
            decode_typed_array(bad)


def test_cores_real_layer_map_is_drawn_and_its_inactive_cell_left_blank(qtbot):
    """Core (plotly 6) sends typed arrays: before M0D.1 the canvas drew no cells at all."""
    fig = next(c['response']['figure'] for c in recorded()['calls'] if c['path'] == '/api/view'
               and c['body']['spec'] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'PORO', 'layer': 2, 'log': False})
    z = decode_figure(fig)['data'][0]['z']
    assert z[0] == [0.2, 0.21] and z[1][0] == 0.22 and math.isnan(z[1][1])      # (2, 2, 2) inactive: NaN
    canvas = NativePlotCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(420, 360)
    canvas.set_figure(fig)
    canvas.show()
    img = canvas.grab().toImage()
    colours = {img.pixelColor(x, y).name() for x in range(0, 420, 3) for y in range(0, 360, 3)}
    assert {'#440154', '#fde725'} <= colours                    # Viridis ends: the active cells' min and max
    bad = {'data': [{'type': 'heatmap', 'z': {'dtype': 'c16', 'bdata': ''}}], 'layout': {}}
    canvas.set_figure(bad)
    assert 'cannot read' in canvas._empty_text and canvas._figure is None


# ------------------------------------------------------------------ section selection
def test_a_model_without_wells_gets_bounded_cell_selectors(wb, core):
    assert wb.view_combo.currentText() == 'layer_map'
    assert 'Grid-index view' in wb.basis_label.text()
    _view(wb, 'section')
    through = wb._arg_widgets['through']
    assert [through.itemData(n) for n in range(through.count())] == ['cell']       # no wells: no well mode
    for name in ('cell_i', 'cell_j'):
        spin = wb._arg_widgets[name]
        assert (spin.minimum(), spin.maximum(), spin.value()) == (1, 2, 2)         # Core's 2x2 grid, 1-based
    assert 'well' not in wb._arg_widgets
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PERMX', 'along': 'x', 'cell': [2, 2],
                                'log': False}
    assert wb._current_spec['cell'] == [2, 2]
    assert 'vertical: layer' in wb.basis_label.text() and 'no depths in this model' in wb.basis_label.text()
    wb._arg_widgets['along'].setCurrentIndex(wb._arg_widgets['along'].findData('y'))
    wb._arg_widgets['cell_i'].setValue(1)
    assert core.views()[-1]['along'] == 'y' and core.views()[-1]['cell'] == [1, 2]
    assert 'horizontal: j' in wb.basis_label.text()
    assert wb.canvas._figure['layout']['title']['text'].startswith('PERMX section along y (column i 1)')


def test_a_well_model_keeps_well_sections_and_the_well_view_its_well(qtbot):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w._meta = {'kind': 'geo', 'views': ['section', 'well'], 'keywords': ['PORO'], 'grid': [3, 4, 2],
               'wells': ['W1', 'W2']}
    w._version_id = 9
    w.view_combo.addItems(['section', 'well'])
    w.view_combo.setCurrentText('section')
    w._rebuild_view_controls()
    assert w._arg_widgets['through'].currentData() == 'well'                  # as before: through a well first
    assert not w._arg_widgets['cell_i'].isEnabled()
    assert w._build_spec() == {'fig': 'section', 'version_id': 9, 'kw': 'PORO', 'along': 'x', 'well': 'W1',
                               'log': False}
    w._building_controls = True                 # no Core here: only the spec is checked
    w._arg_widgets['through'].setCurrentIndex(w._arg_widgets['through'].findData('cell'))
    w._sync_section_mode()
    assert w._arg_widgets['cell_i'].isEnabled() and not w._arg_widgets['well'].isEnabled()
    assert w._arg_widgets['cell_i'].maximum() == 3 and w._arg_widgets['cell_j'].maximum() == 4
    assert w._build_spec()['cell'] == [2, 3] and 'well' not in w._build_spec()
    w.view_combo.setCurrentText('well')
    w._rebuild_view_controls()
    assert w._build_spec() == {'fig': 'well', 'version_id': 9, 'well': 'W1'}


# ------------------------------------------------------------------ map-to-section navigation
def test_a_pinned_map_cell_opens_its_sections_with_cores_identity(wb, core):
    wb._arg_widgets['kw'].setCurrentText('PORO')
    wb._arg_widgets['layer'].setValue(2)
    assert not wb.section_i_btn.isVisible()
    _click_cell(wb, 2, 2)
    assert wb._active_anchor == {'cell': [2, 2, 2], 'kw': 'PORO'}                   # Core's answer
    assert wb.cell_info_label.text() == 'Core cell (I 2, J 2, K 2) · inactive (ACTNUM 0) · PORO 0.23'
    assert wb.section_i_btn.isVisible() and wb.section_j_btn.isVisible()
    wb.section_j_btn.click()
    assert wb.view_combo.currentText() == 'section'
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PORO', 'along': 'y', 'cell': [2, 2],
                                'log': False}
    assert wb._current_spec['cell'] == [2, 2] and wb._current_spec['along'] == 'y'
    assert wb._active_anchor == {'cell': [2, 2, 2], 'kw': 'PORO'}                  # still pinned for the comment
    wb.section_i_btn.click()
    assert core.views()[-1]['along'] == 'x' and core.views()[-1]['cell'] == [2, 2]
    assert 'row j 2' in wb.canvas._figure['layout']['title']['text']

    wb.comment_input.setText('Inactive cell: check the pinch-out')
    wb.post_comment_btn.click()
    assert core.posted[-1]['anchor'] == {'cell': [2, 2, 2], 'kw': 'PORO'}
    assert core.posted[-1]['view']['cell'] == [2, 2] and core.posted[-1]['view']['fig'] == 'section'
    assert not wb.section_i_btn.isVisible() and wb.cell_info_label.text() == ''   # posted: the pin is cleared


def test_every_cell_of_the_map_reaches_the_cell_core_names(wb, core):
    wb._arg_widgets['kw'].setCurrentText('PORO')
    for layer in (1, 2):
        wb._arg_widgets["layer"].setValue(layer)
        for i in (1, 2):
            for j in (1, 2):
                _click_cell(wb, i, j)
                assert wb._active_anchor['cell'] == [i, j, layer]
                active = 'inactive (ACTNUM 0)' if (i, j, layer) == (2, 2, 2) else 'active'
                assert f'Core cell (I {i}, J {j}, K {layer}) · {active}' in wb.cell_info_label.text()


def test_a_property_core_lists_no_value_for_is_said_not_shown_as_zero(wb, core):
    describe = next(c['response']['describe'] for c in recorded()['calls'] if c['path'] == '/api/locate'
                    and c['body']['spec']['version_id'] == 2)
    wb._show_cell_actions({'cell': describe['cell']['ijk'], 'kw': 'PERMX'}, describe)
    assert 'PERMX: not in this revision' in wb.cell_info_label.text()
    assert 'active' not in wb.cell_info_label.text()                             # v2 has no ACTNUM: not stated


def test_a_describe_of_another_shape_shows_cores_anchor_alone(wb):
    for describe in ({'cell': [3, 4, 2], 'PORO': 0.31}, 'cell (3,4,2)', None, {'cell': {'ijk': 'x'}}):
        wb._show_cell_actions({'cell': [2, 1, 2], 'kw': 'PORO'}, describe)
        assert wb.cell_info_label.text() == 'Core cell (I 2, J 1, K 2)'


def test_a_different_section_from_core_is_not_drawn(wb):
    asked = {'fig': 'section', 'cell': [1, 2], 'along': 'x'}
    assert wb._section_mismatch(asked, {'fig': 'section', 'cell': [1, 2], 'along': 'x'}) is None
    assert 'cell [2, 2], asked [1, 2]' in wb._section_mismatch(asked, {'cell': [2, 2], 'along': 'x'})
    assert 'along' in wb._section_mismatch(asked, {'cell': [1, 2], 'along': 'y'})
    assert wb._section_mismatch({'fig': 'layer_map', 'layer': 1}, {'layer': 2}) is None


def test_cores_refusal_of_a_cell_outside_the_grid_is_shown(core):
    with pytest.raises(ReviewClientError, match='cell i 3 is outside 1..2'):
        core.client.view({'fig': 'section', 'version_id': 1, 'kw': 'PORO', 'along': 'x', 'cell': [3, 1],
                          'log': False})


# ------------------------------------------------------------------ revision switching
def test_switching_revision_keeps_the_section_and_says_what_it_lacks(wb, core):
    _view(wb, 'section')
    wb._arg_widgets['cell_i'].setValue(1)
    wb._arg_widgets['along'].setCurrentIndex(wb._arg_widgets['along'].findData('y'))
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PERMX', 'along': 'y', 'cell': [1, 2],
                                'log': False}
    _click_cell_on_section = {'cell': [1, 2, 1], 'kw': 'PERMX'}
    wb._set_anchor(_click_cell_on_section, 'cell 1,2,1')
    wb._show_cell_actions(_click_cell_on_section)

    wb._reset_session_view()                        # what open_model_workbench does for another revision
    wb.attach_client(core.client, 2)
    assert wb.view_combo.currentText() == 'section'
    assert core.views()[-1] == {'fig': 'section', 'version_id': 2, 'kw': 'PORO', 'along': 'y', 'cell': [1, 2],
                                'log': False}
    assert wb.selection_notice.isVisible()
    assert 'PERMX is not in this revision (PORO)' in wb.selection_notice.text()
    assert wb._active_anchor is None and not wb.section_i_btn.isVisible()      # v1's pin is not v2's
    assert [wb._arg_widgets['kw'].itemText(n) for n in range(wb._arg_widgets['kw'].count())] == ['PORO']

    wb._reset_session_view()                        # and back: nothing missing, no notice
    wb.attach_client(core.client, 1)
    assert core.views()[-1] == {'fig': 'section', 'version_id': 1, 'kw': 'PORO', 'along': 'y', 'cell': [1, 2],
                                'log': False}
    assert not wb.selection_notice.isVisible()


def test_a_cell_outside_the_new_grid_is_reported_not_clamped(wb):
    spec = wb._checked_selection({'fig': 'section', 'kw': 'PORO', 'cell': [3, 1], 'along': 'x', 'layer': 4},
                                 {'keywords': ['PORO'], 'grid': [2, 2, 2]}, True)
    assert 'cell' not in spec and 'layer' not in spec and spec['kw'] == 'PORO'
    text = wb.selection_notice.text()
    assert 'cell (3, 1) is outside the grid of this revision (2 x 2)' in text and 'layer 4 is outside' in text


def test_refresh_keeps_the_zoom_of_the_same_section(wb, core):
    _view(wb, 'section')
    wb.canvas.restore_ranges([(1.2, 1.8, 1.1, 1.9)])
    wb.reload_session()
    assert wb.canvas.view_ranges() == [(1.2, 1.8, 1.1, 1.9)]
    assert not wb.selection_notice.isVisible()


# ------------------------------------------------------------------ live Core (opt-in)
@pytest.mark.real_core
def test_live_core_review_app_drives_the_same_navigation(qtbot, tmp_path):
    """The same flow against Core's own ReviewApp on a fresh 2x2x2 model (needs ARSNT Core importable)."""
    pytest.importorskip('arsnt')
    from arsnt.geo.review_app import ReviewApp, make_server
    spec = importlib.util.spec_from_file_location('record_geo_section_fixture', RECORDER)
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    cfg, (v1, v2) = rec.build(tmp_path)
    app = ReviewApp(cfg, v1, token='T')
    srv = make_server(app, 0)
    app.allowed_hosts = {f'127.0.0.1:{srv.server_address[1]}'}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        w = NativeQCWorkbench()
        qtbot.addWidget(w)
        w.show()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v1)
        w._arg_widgets['kw'].setCurrentText('PORO')
        w._arg_widgets['layer'].setValue(2)
        img = w.canvas.grab().toImage()
        assert len({img.pixelColor(x, y).name() for x in range(0, img.width(), 5)
                    for y in range(0, img.height(), 5)}) > 10             # cells drawn from Core's typed arrays
        _click_cell(w, 2, 2)
        assert w._active_anchor == {'cell': [2, 2, 2], 'kw': 'PORO'}
        assert 'inactive (ACTNUM 0) · PORO 0.23' in w.cell_info_label.text()
        w.section_j_btn.click()
        assert w._current_spec['cell'] == [2, 2] and w._current_spec['along'] == 'y'
        w._reset_session_view()
        w.attach_client(ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', 'T'), v2)
        assert w._current_spec == {'fig': 'section', 'version_id': v2, 'kw': 'PORO', 'along': 'y', 'cell': [2, 2],
                                   'log': False}
    finally:
        srv.shutdown()
        srv.server_close()
        app.con.close()
