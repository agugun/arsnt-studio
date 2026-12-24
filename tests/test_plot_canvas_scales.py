"""Acceptance tests for #144: list colour scales, colour-bar ticks and axis tick labels on NativePlotCanvas."""
from __future__ import annotations

import base64
from array import array

import pytest
from PySide6.QtGui import QColor, QPainter

from arsnt_studio.plot_canvas import NativePlotCanvas, _colormap_lut, _nice_ticks, _tick_labels

# Core's ten cycling region colours (agugun/arsnt review_views.REGION_COLOURS after #505)
REGION_COLOURS = (
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
    '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf',
)


def _core_region_scale(ids: list[int]) -> tuple[list, float, float]:
    """Build Core's stepped region colorscale the way review_views._discrete_regions does."""
    lo, hi = float(min(ids)) - 0.5, float(max(ids)) + 0.5
    scale = []
    for v in range(min(ids), max(ids) + 1):
        c = REGION_COLOURS[int(v) % len(REGION_COLOURS)]
        a, b = (v - 0.5 - lo) / (hi - lo), (v + 0.5 - lo) / (hi - lo)
        scale += [[max(0.0, a), c], [min(1.0, b), c]]
    return scale, lo, hi


def _typed_f8(values: list[float], shape: str | None = None) -> dict:
    raw = array('d', values)
    out = {'dtype': 'f8', 'bdata': base64.b64encode(raw.tobytes()).decode('ascii')}
    if shape is not None:
        out['shape'] = shape
    return out


def _render(qtbot, fig: dict, width: int = 560, height: int = 380):
    canvas = NativePlotCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(width, height)
    canvas.set_figure(fig)
    img = canvas.grab().toImage()
    return canvas, img


def _cell_rgb(canvas: NativePlotCanvas, img, x: float, y: float) -> tuple[int, int, int]:
    pt = canvas._data_to_px(canvas._subplots[0], x, y)
    c = img.pixelColor(int(round(pt.x())), int(round(pt.y())))
    return (c.red(), c.green(), c.blue())


def _capture_drawn_texts(monkeypatch, qtbot, fig: dict, width: int = 560, height: int = 380):
    """Render fig and return list of (rect_or_point, text) drawn through QPainter.drawText."""
    recorded: list[tuple[object, str]] = []
    orig = QPainter.drawText

    def spy(self, *args, **kwargs):
        if args:
            recorded.append((args[0], str(args[-1])))
        return orig(self, *args, **kwargs)

    monkeypatch.setattr(QPainter, 'drawText', spy)
    canvas, img = _render(qtbot, fig, width=width, height=height)
    return canvas, img, recorded


def test_two_region_stepped_scale_exact_pixels_and_no_blending(qtbot):
    fig = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0],
            'y': [1.0],
            'z': [[1, 2]],
            'colorscale': [[0.0, '#ff7f0e'], [0.5, '#ff7f0e'], [0.5, '#2ca02c'], [1.0, '#2ca02c']],
            'zmin': 0.5,
            'zmax': 2.5,
            'colorbar': {'tickvals': [1.0, 2.0], 'ticktext': ['1', '2'], 'title': {'text': 'SATNUM'}},
        }],
        'layout': {'title': {'text': 'SATNUM'}},
    }
    canvas, img = _render(qtbot, fig)
    sp = canvas._subplots[0]

    assert _cell_rgb(canvas, img, 1.0, 1.0) == (0xff, 0x7f, 0x0e)
    assert _cell_rgb(canvas, img, 2.0, 1.0) == (0x2c, 0xa0, 0x2c)

    # Every pixel along the centre row between the two cells is strictly one of the two flat colours
    p1 = canvas._data_to_px(sp, 1.0, 1.0)
    p2 = canvas._data_to_px(sp, 2.0, 1.0)
    row_y = int(round(p1.y()))
    row_colours = {img.pixelColor(x, row_y).name() for x in range(int(round(p1.x())), int(round(p2.x())) + 1)}
    assert row_colours == {'#ff7f0e', '#2ca02c'}

    # Colourbar interior also uses the exact two flat colours with no blending
    bar_x = int(canvas.width() - 72.0 + 7)
    bar_top = 42
    bar_h = int(max(80.0, canvas.height() - 96.0))
    assert img.pixelColor(bar_x, bar_top + int(0.25 * bar_h)).name() == '#2ca02c'
    assert img.pixelColor(bar_x, bar_top + int(0.75 * bar_h)).name() == '#ff7f0e'
    cb_colours = {img.pixelColor(bar_x, y).name() for y in range(bar_top + 2, bar_top + bar_h - 2)}
    assert cb_colours == {'#ff7f0e', '#2ca02c'}


def test_eleven_region_scale_cycles_id_11_to_id_1_colour(qtbot):
    ids = list(range(1, 12))
    scale, lo, hi = _core_region_scale(ids)
    fig = {
        'data': [{
            'type': 'heatmap',
            'x': [float(i) for i in ids],
            'y': [1.0],
            'z': [ids],
            'colorscale': scale,
            'zmin': lo,
            'zmax': hi,
            'colorbar': {'tickvals': [float(i) for i in ids], 'ticktext': [str(i) for i in ids]},
        }],
        'layout': {'title': {'text': '11 regions'}},
    }
    canvas, img = _render(qtbot, fig, width=720, height=320)

    rgb_1 = _cell_rgb(canvas, img, 1.0, 1.0)
    rgb_11 = _cell_rgb(canvas, img, 11.0, 1.0)
    expected_1 = QColor(REGION_COLOURS[1])
    assert rgb_1 == (expected_1.red(), expected_1.green(), expected_1.blue())
    assert rgb_11 == rgb_1

    for i in ids:
        exp = QColor(REGION_COLOURS[i % len(REGION_COLOURS)])
        assert _cell_rgb(canvas, img, float(i), 1.0) == (exp.red(), exp.green(), exp.blue())


@pytest.mark.parametrize('cscale', [
    [[0, '#000000'], [1, '#ffffff']],
    [[0.0, 'rgb(0, 0, 0)'], [1.0, 'rgb(255, 255, 255)']],
])
def test_continuous_list_scale_interpolates_mid_grey(qtbot, cscale):
    fig = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0, 3.0],
            'y': [1.0],
            'z': [[0.0, 0.5, 1.0]],
            'colorscale': cscale,
            'zmin': 0.0,
            'zmax': 1.0,
        }],
        'layout': {'title': {'text': 'Linear list scale'}},
    }
    canvas, img = _render(qtbot, fig)
    assert _cell_rgb(canvas, img, 1.0, 1.0) == (0, 0, 0)
    mid = _cell_rgb(canvas, img, 2.0, 1.0)
    assert all(abs(ch - 127.5) <= 1.0 for ch in mid), f'expected mid grey, got {mid}'
    assert _cell_rgb(canvas, img, 3.0, 1.0) == (255, 255, 255)

    # Colourbar midpoint matches mid grey as well
    bar_x = int(canvas.width() - 72.0 + 7)
    bar_top = 42
    bar_h = int(max(80.0, canvas.height() - 96.0))
    cb_mid = img.pixelColor(bar_x, bar_top + bar_h // 2)
    assert all(abs(ch - 127.5) <= 2.0 for ch in (cb_mid.red(), cb_mid.green(), cb_mid.blue()))


def test_colorbar_ticks_explicit_and_default_and_out_of_range(monkeypatch, qtbot):
    fig = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0],
            'y': [1.0],
            'z': [[1, 2]],
            'colorscale': [[0.0, '#ff7f0e'], [0.5, '#ff7f0e'], [0.5, '#2ca02c'], [1.0, '#2ca02c']],
            'zmin': 0.5,
            'zmax': 2.5,
            'colorbar': {
                'tickvals': [0.0, 1.0, 2.0, 3.0],
                'ticktext': ['out-low', '1', '2', 'out-high'],
                'title': {'text': 'SATNUM'},
            },
        }],
        'layout': {},
    }
    canvas, img, drawn = _capture_drawn_texts(monkeypatch, qtbot, fig)
    cb_ticks = canvas._colorbar_ticks()
    assert cb_ticks == [(pytest.approx(0.75), '1'), (pytest.approx(0.25), '2')]

    # Drawn text inside colorbar label column contains only '1' and '2', never midpoint '1.5' or out-of-range labels
    bar_label_x = canvas.width() - 72.0 + 14.0 + 4.0
    cb_drawn = [(rect.center().y(), txt) for rect, txt in drawn
                if hasattr(rect, 'left') and abs(rect.left() - bar_label_x) < 1.0]
    assert [txt for _, txt in cb_drawn] == ['1', '2']
    bar_top = 42.0
    bar_h = max(80.0, canvas.height() - 96.0)
    assert cb_drawn[0][0] == pytest.approx(bar_top + 0.75 * bar_h, abs=0.5)
    assert cb_drawn[1][0] == pytest.approx(bar_top + 0.25 * bar_h, abs=0.5)

    # Pixel verification: midpoint label strip is pure background (no midpoint label drawn),
    # while label strips at 0.25 and 0.75 contain foreground ink.
    bg_rgb = QColor('#FFFFFF').rgb()
    lx0, lx1 = int(bar_label_x), int(bar_label_x + 28)

    def has_ink(center_y: float) -> bool:
        y0, y1 = int(center_y - 6), int(center_y + 6)
        return any(img.pixel(x, y) != bg_rgb for y in range(y0, y1 + 1) for x in range(lx0, lx1))

    assert has_ink(bar_top + 0.25 * bar_h)
    assert has_ink(bar_top + 0.75 * bar_h)
    assert not has_ink(bar_top + 0.50 * bar_h)

    # Without tickvals: keeps the three-value labels (zmax, midpoint, zmin)
    fig_default = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0],
            'y': [1.0],
            'z': [[1, 2]],
            'zmin': 0.5,
            'zmax': 2.5,
            'colorbar': {'title': {'text': 'SATNUM'}},
        }],
        'layout': {},
    }
    canvas_def, _, drawn_def = _capture_drawn_texts(monkeypatch, qtbot, fig_default)
    assert canvas_def._colorbar_ticks() == [(0.0, '2.5'), (0.5, '1.5'), (1.0, '0.5')]
    cb_def_texts = [txt for rect, txt in drawn_def
                    if hasattr(rect, 'left') and abs(rect.left() - bar_label_x) < 1.0]
    assert cb_def_texts == ['2.5', '1.5', '0.5']

    # Mismatched ticktext length falls back to formatted tickvals
    fig_mismatch = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0],
            'y': [1.0],
            'z': [[1, 2]],
            'zmin': 0.5,
            'zmax': 2.5,
            'colorbar': {'tickvals': [1.0, 2.0], 'ticktext': ['only-one']},
        }],
        'layout': {},
    }
    canvas_mm, _ = _render(qtbot, fig_mismatch)
    assert canvas_mm._colorbar_ticks() == [(pytest.approx(0.75), '1'), (pytest.approx(0.25), '2')]


def test_volume_bars_axis_tickvals_and_bar_rects_unchanged(monkeypatch, qtbot):
    bulk = {'type': 'bar', 'x': [0.73, 1.73, 2.73], 'y': [100.0, 200.0, 150.0], 'width': 0.25,
            'name': 'bulk', 'marker': {'color': '#7f7f7f'}}
    net = {'type': 'bar', 'x': [1.0, 2.0, 3.0], 'y': [80.0, 160.0, 120.0], 'width': 0.25,
           'name': 'net', 'marker': {'color': '#2ca02c'}}
    pore = {'type': 'bar', 'x': [1.27, 2.27, 3.27], 'y': [20.0, 40.0, 30.0], 'width': 0.25,
            'name': 'pore', 'marker': {'color': '#1f77b4'}}
    fig = {
        'data': [bulk, net, pore],
        'layout': {
            'title': {'text': 'Volumes by zone'},
            'xaxis': {'tickvals': [1.0, 2.0, 3.0], 'ticktext': ['Upper', 'Middle', 'Lower'], 'title': {'text': 'zone'}},
            'yaxis': {'title': {'text': 'volume'}},
        },
    }
    # _bar_rects geometry is untouched
    assert NativePlotCanvas._bar_rects(net) == [(0.875, 1.125, 80.0), (1.875, 2.125, 160.0), (2.875, 3.125, 120.0)]

    canvas, _, drawn = _capture_drawn_texts(monkeypatch, qtbot, fig)
    sp = canvas._subplots[0]
    assert canvas._axis_ticks(sp, 'x') == [(1.0, 'Upper'), (2.0, 'Middle'), (3.0, 'Lower')]

    # Drawn x-axis tick labels are exactly Upper, Middle, Lower centred at x = 1, 2, 3
    x_label_top = sp.rect.bottom() + 3.0
    x_drawn = [(rect.center().x(), txt) for rect, txt in drawn
               if hasattr(rect, 'top') and abs(rect.top() - x_label_top) < 1.0]
    assert [txt for _, txt in x_drawn] == ['Upper', 'Middle', 'Lower']
    for (cx, _), val in zip(x_drawn, (1.0, 2.0, 3.0)):
        assert cx == pytest.approx(canvas._data_to_px(sp, val, sp.y_min).x(), abs=0.5)


def test_axis_tickvals_log_axis_and_out_of_range_and_category_unchanged(qtbot):
    # Log x-axis: tickvals are data values placed on the log scale; <=0 and out-of-range excluded
    log_fig = {
        'data': [{'type': 'scatter', 'x': [1.0, 10.0, 100.0], 'y': [1.0, 2.0, 3.0], 'mode': 'lines'}],
        'layout': {
            'xaxis': {
                'type': 'log',
                'range': [1.0, 100.0],
                'tickvals': [-5.0, 0.0, 1.0, 10.0, 100.0, 1000.0],
                'ticktext': ['neg', 'zero', '1 mD', '10 mD', '100 mD', 'out'],
            },
            'yaxis': {
                'range': [0.0, 4.0],
                'tickvals': [-1.0, 1.0, 3.0, 9.0],
            },
        },
    }
    canvas, _ = _render(qtbot, log_fig)
    sp = canvas._subplots[0]
    assert canvas._axis_ticks(sp, 'x') == [(1.0, '1 mD'), (10.0, '10 mD'), (100.0, '100 mD')]
    assert canvas._axis_ticks(sp, 'y') == [(1.0, '1'), (3.0, '3')]

    # 10 sits halfway between 1 and 100 in pixel x on a log10 axis
    px1 = canvas._data_to_px(sp, 1.0, 1.0).x()
    px10 = canvas._data_to_px(sp, 10.0, 1.0).x()
    px100 = canvas._data_to_px(sp, 100.0, 1.0).x()
    assert px10 == pytest.approx((px1 + px100) / 2.0, abs=0.5)

    # Category axis keeps its category labels unchanged even if tickvals is present
    cat_fig = {
        'data': [{'type': 'scatter', 'x': ['A', 'B'], 'y': [1.0, 2.0], 'mode': 'markers'}],
        'layout': {
            'xaxis': {'category_labels': ['A', 'B'], 'tickvals': [0.0], 'ticktext': ['WRONG']},
        },
    }
    canvas_cat, _ = _render(qtbot, cat_fig)
    assert [lbl for _, lbl in canvas_cat._axis_ticks(canvas_cat._subplots[0], 'x')] == ['A', 'B']


def test_typed_arrays_decoded_in_region_and_volume_figures(qtbot):
    fig = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0],
            'y': [1.0],
            'z': _typed_f8([1.0, 2.0], '1,2'),
            'colorscale': [[0.0, '#ff7f0e'], [0.5, '#ff7f0e'], [0.5, '#2ca02c'], [1.0, '#2ca02c']],
            'zmin': 0.5,
            'zmax': 2.5,
            'colorbar': {'tickvals': _typed_f8([1.0, 2.0]), 'ticktext': ['1', '2']},
        }],
        'layout': {
            'xaxis': {'tickvals': _typed_f8([1.0, 2.0]), 'ticktext': ['Col 1', 'Col 2']},
        },
    }
    canvas, img = _render(qtbot, fig)
    assert _cell_rgb(canvas, img, 1.0, 1.0) == (0xff, 0x7f, 0x0e)
    assert _cell_rgb(canvas, img, 2.0, 1.0) == (0x2c, 0xa0, 0x2c)
    assert canvas._colorbar_ticks() == [(pytest.approx(0.75), '1'), (pytest.approx(0.25), '2')]
    assert canvas._axis_ticks(canvas._subplots[0], 'x') == [(1.0, 'Col 1'), (2.0, 'Col 2')]


def test_named_scale_and_no_tickvals_match_main_behavior(qtbot):
    viridis_fig = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0, 3.0],
            'y': [1.0],
            'z': [[0.0, 0.5, 1.0]],
            'colorscale': 'Viridis',
            'zmin': 0.0,
            'zmax': 1.0,
            'colorbar': {'title': {'text': 'PORO'}},
        }],
        'layout': {'title': {'text': 'Viridis'}, 'xaxis': {'title': {'text': 'X'}}},
    }
    canvas, img = _render(qtbot, viridis_fig)
    lut = _colormap_lut('Viridis')
    assert _cell_rgb(canvas, img, 1.0, 1.0) == lut[0]
    assert _cell_rgb(canvas, img, 2.0, 1.0) == lut[int(round(0.5 * 255))]
    assert _cell_rgb(canvas, img, 3.0, 1.0) == lut[255]

    # Without tickvals: uses _nice_ticks / _tick_labels and 3-value colorbar
    sp = canvas._subplots[0]
    expected_x = _nice_ticks(sp.x_min, sp.x_max, 5)
    assert canvas._axis_ticks(sp, 'x') == list(zip(expected_x, _tick_labels(expected_x)))
    assert canvas._colorbar_ticks() == [(0.0, '1'), (0.5, '0.5'), (1.0, '0')]

    # Named RdBu still maps via its LUT
    rdbu_fig = {
        'data': [{
            'type': 'heatmap',
            'x': [1.0, 2.0],
            'y': [1.0],
            'z': [[-1.0, 1.0]],
            'colorscale': 'RdBu',
            'zmin': -1.0,
            'zmax': 1.0,
        }],
        'layout': {},
    }
    canvas_rb, img_rb = _render(qtbot, rdbu_fig)
    rb_lut = _colormap_lut('RdBu')
    assert _cell_rgb(canvas_rb, img_rb, 1.0, 1.0) == rb_lut[0]
    assert _cell_rgb(canvas_rb, img_rb, 2.0, 1.0) == rb_lut[255]


@pytest.mark.parametrize('bad_scale', [
    [],
    [[0.0, '#ff0000']],
    [[0.8, '#ff0000'], [0.2, '#00ff00']],
    [[-0.1, '#ff0000'], [1.0, '#00ff00']],
    [[0.0, '#ff0000'], [1.1, '#00ff00']],
    [[0.0, 'not-a-colour'], [1.0, '#00ff00']],
    [[0.0, 'rgb(300, 0, 0)'], [1.0, '#00ff00']],
    [[0.0, '#ff0000', 'extra'], [1.0, '#00ff00']],
    [['bad', '#ff0000'], [1.0, '#00ff00']],
    [None, [1.0, '#00ff00']],
    12345,
])
def test_malformed_list_scale_falls_back_to_default_without_raising(qtbot, bad_scale):
    def make_fig(cscale):
        return {
            'data': [{
                'type': 'heatmap',
                'x': [1.0, 2.0, 3.0],
                'y': [1.0],
                'z': [[0.0, 0.5, 1.0]],
                'colorscale': cscale,
                'zmin': 0.0,
                'zmax': 1.0,
            }],
            'layout': {'title': {'text': 'Fallback check'}},
        }

    _, default_img = _render(qtbot, make_fig('Viridis'))
    _, bad_img = _render(qtbot, make_fig(bad_scale))
    assert bytes(bad_img.bits()) == bytes(default_img.bits())
