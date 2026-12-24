"""Acceptance tests for #152: filled rect shapes (fill, alpha, opacity, outline, layer) and layout annotations."""
from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QPainter

from arsnt_studio.plot_canvas import NativePlotCanvas


def _render(qtbot, fig: dict, width: int = 560, height: int = 380):
    canvas = NativePlotCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(width, height)
    canvas.set_figure(fig)
    img = canvas.grab().toImage()
    return canvas, img


def _capture_drawn_texts(monkeypatch, qtbot, fig: dict, width: int = 560, height: int = 380):
    recorded: list[tuple[object, str]] = []
    orig = QPainter.drawText

    def spy(self, *args, **kwargs):
        if args:
            recorded.append((args[0], str(args[-1])))
        return orig(self, *args, **kwargs)

    monkeypatch.setattr(QPainter, 'drawText', spy)
    canvas, img = _render(qtbot, fig, width=width, height=height)
    return canvas, img, recorded


def test_rect_data_and_paper_refs_fill_alpha_and_no_outline(qtbot):
    fig = {
        'data': [{'type': 'scatter', 'x': [0.0, 10.0], 'y': [0.0, 10.0], 'mode': 'markers'}],
        'layout': {
            'xaxis': {'range': [0.0, 10.0]},
            'yaxis': {'range': [0.0, 10.0]},
            'shapes': [
                # Data-referenced rect with rgba fill and line.width=0 (no outline)
                {
                    'type': 'rect',
                    'x0': 2.0, 'x1': 5.0, 'y0': 2.0, 'y1': 8.0,
                    'fillcolor': 'rgba(255, 0, 0, 0.5)',
                    'line': {'width': 0, 'color': '#0000FF'},
                },
                # Paper-referenced rect with explicit opacity and visible blue outline
                {
                    'type': 'rect',
                    'xref': 'paper', 'x0': 0.6, 'x1': 0.9, 'y0': 2.0, 'y1': 8.0,
                    'fillcolor': '#00FF00',
                    'opacity': 1.0,
                    'line': {'width': 2, 'color': '#0000FF'},
                },
            ],
        },
    }
    canvas, img = _render(qtbot, fig)
    sp = canvas._subplots[0]

    # Inside data rect (x=3.5, y=5): blended red, and its border has no blue outline
    p_in = canvas._data_to_px(sp, 3.5, 5.0)
    c_in = img.pixelColor(int(round(p_in.x())), int(round(p_in.y())))
    assert c_in.red() > 230 and 90 < c_in.green() < 160
    p_edge = canvas._data_to_px(sp, 2.0, 5.0)
    c_edge = img.pixelColor(int(round(p_edge.x())), int(round(p_edge.y())))
    assert not (c_edge.blue() > 200 and c_edge.red() < 50)

    # Inside paper rect (0.75 paper x, y=5): pure green; on its left border (0.6 paper x): blue outline
    px_mid = int(round(sp.rect.left() + 0.75 * sp.rect.width()))
    px_left = int(round(sp.rect.left() + 0.6 * sp.rect.width()))
    py_mid = int(round(p_in.y()))
    c_green = img.pixelColor(px_mid, py_mid)
    assert (c_green.red(), c_green.green(), c_green.blue()) == (0, 255, 0)
    c_outline = img.pixelColor(px_left, py_mid)
    assert c_outline.blue() > 200 and c_outline.green() < 80


def test_rect_layer_above_default_vs_below_traces(qtbot):
    def make_fig(layer: str | None) -> dict:
        sh = {
            'type': 'rect', 'xref': 'paper', 'x0': 0.0, 'x1': 1.0, 'y0': 2.0, 'y1': 8.0,
            'fillcolor': '#FF0000', 'opacity': 1.0, 'line': {'width': 0},
        }
        if layer is not None:
            sh['layer'] = layer
        return {
            'data': [{
                'type': 'scatter', 'x': [0.0, 10.0], 'y': [5.0, 5.0],
                'mode': 'lines', 'line': {'color': '#0000FF', 'width': 6},
            }],
            'layout': {'xaxis': {'range': [0.0, 10.0]}, 'yaxis': {'range': [0.0, 10.0]}, 'shapes': [sh]},
        }

    c_above, img_above = _render(qtbot, make_fig(None))
    c_below, img_below = _render(qtbot, make_fig('below'))
    pt = c_above._data_to_px(c_above._subplots[0], 5.0, 5.0)
    px, py = int(round(pt.x())), int(round(pt.y()))

    # Default layer ('above') paints the opaque red rect on top of the blue trace
    col_above = img_above.pixelColor(px, py)
    assert (col_above.red(), col_above.green(), col_above.blue()) == (255, 0, 0)
    # layer='below' paints the opaque red rect underneath the blue trace
    col_below = img_below.pixelColor(px, py)
    assert (col_below.red(), col_below.green(), col_below.blue()) == (0, 0, 255)


def test_core_vertical_profile_bands_and_zone_annotations_on_log_reversed_axes(monkeypatch, qtbot):
    """Mirrors Core PR #511's vertical profile figure: inactive grey band, missing red band, zone-top annotation."""
    fig = {
        'data': [{
            'type': 'scatter',
            'x': [10.0, 10.0, None, 100.0, 100.0, None],
            'y': [1500.0, 1510.0, None, 1530.0, 1540.0, None],
            'mode': 'lines',
            'name': 'PERMX model cells',
            'line': {'color': '#1f77b4', 'width': 2},
        }],
        'layout': {
            'title': {'text': 'PERMX vertical profile'},
            'xaxis': {'type': 'log', 'range': [1.0, 1000.0], 'title': {'text': 'log10 axis, PERMX'}},
            'yaxis': {'autorange': 'reversed', 'range': [1540.0, 1500.0], 'title': {'text': 'TVD (m)'}},
            'shapes': [
                {
                    'type': 'rect', 'xref': 'paper', 'x0': 0, 'x1': 1, 'y0': 1510.0, 'y1': 1520.0,
                    'fillcolor': 'rgba(150, 150, 150, 0.35)', 'line': {'width': 0}, 'name': 'layer 2 inactive',
                },
                {
                    'type': 'rect', 'xref': 'paper', 'x0': 0, 'x1': 1, 'y0': 1520.0, 'y1': 1530.0,
                    'fillcolor': 'rgba(214, 39, 40, 0.35)', 'line': {'width': 0}, 'name': 'layer 3 missing',
                },
                {
                    'type': 'line', 'xref': 'paper', 'x0': 0, 'x1': 1, 'y0': 1520.0, 'y1': 1520.0,
                    'line': {'color': 'black', 'width': 0.8, 'dash': 'dot'},
                },
            ],
            'annotations': [
                {
                    'text': 'Zone B',
                    'x': 1.0, 'xref': 'x domain',
                    'y': 1520.0, 'yref': 'y',
                    'xanchor': 'right', 'yanchor': 'bottom',
                    'showarrow': False,
                    'font': {'color': '#111111', 'size': 10},
                },
            ],
        },
    }
    canvas, img, drawn = _capture_drawn_texts(monkeypatch, qtbot, fig)
    sp = canvas._subplots[0]

    # Sample both left and right edges inside the red missing band (y=1525) and grey inactive band (y=1515)
    x_left = int(round(sp.rect.left() + 8))
    x_right = int(round(sp.rect.right() - 8))
    y_red = int(round(canvas._data_to_px(sp, 10.0, 1525.0).y()))
    y_grey = int(round(canvas._data_to_px(sp, 10.0, 1515.0).y()))
    y_clear = int(round(canvas._data_to_px(sp, 10.0, 1505.0).y()))

    for x_px in (x_left, x_right):
        c_red = img.pixelColor(x_px, y_red)
        c_grey = img.pixelColor(x_px, y_grey)
        c_clear = img.pixelColor(x_px, y_clear)
        assert c_red.red() > c_red.blue() + 20
        assert c_grey.rgb() != c_clear.rgb()
        assert abs(c_grey.red() - c_grey.blue()) <= 5

    # Zone B annotation drawn right-anchored at y=1520 inside sp.rect
    hits = [rect for rect, txt in drawn if txt == 'Zone B']
    assert len(hits) == 1
    rect = hits[0]
    expected_y = canvas._data_to_px(sp, 10.0, 1520.0).y()
    assert sp.rect.right() - 12.0 <= rect.right() <= sp.rect.right()
    assert rect.bottom() == pytest.approx(expected_y, abs=4.0)


def test_annotation_showarrow_draws_leader_line_and_anchors_work(monkeypatch, qtbot):
    fig = {
        'data': [{'type': 'scatter', 'x': [0.0, 10.0], 'y': [0.0, 10.0], 'mode': 'markers'}],
        'layout': {
            'xaxis': {'range': [0.0, 10.0]},
            'yaxis': {'range': [0.0, 10.0]},
            'annotations': [
                {
                    'text': 'Peak',
                    'x': 5.0, 'xref': 'x', 'y': 5.0, 'yref': 'y',
                    'showarrow': True, 'ax': 0, 'ay': -30,
                    'arrowcolor': '#FF0000', 'arrowwidth': 2.0,
                },
            ],
        },
    }
    canvas, img, drawn = _capture_drawn_texts(monkeypatch, qtbot, fig)
    sp = canvas._subplots[0]
    pt = canvas._data_to_px(sp, 5.0, 5.0)
    # Leader line is painted in red halfway between (px, py) and (px, py - 30)
    c_arrow = img.pixelColor(int(round(pt.x())), int(round(pt.y() - 15)))
    assert c_arrow.red() > 200 and c_arrow.green() < 50 and c_arrow.blue() < 50
    hits = [rect for rect, txt in drawn if txt == 'Peak']
    assert len(hits) == 1 and hits[0].bottom() < pt.y() - 25


def test_multi_subplot_refs_and_malformed_entries_do_not_leak_or_raise(monkeypatch, qtbot):
    fig = {
        'data': [
            {'type': 'scatter', 'x': [1.0, 2.0], 'y': [10.0, 20.0], 'xaxis': 'x', 'yaxis': 'y'},
            {'type': 'scatter', 'x': [1.0, 2.0], 'y': [100.0, 200.0], 'xaxis': 'x2', 'yaxis': 'y2'},
        ],
        'layout': {
            'xaxis': {'domain': [0.0, 0.45], 'range': [1.0, 2.0]},
            'yaxis': {'domain': [0.0, 1.0], 'range': [10.0, 20.0]},
            'xaxis2': {'domain': [0.55, 1.0], 'range': [1.0, 2.0]},
            'yaxis2': {'domain': [0.0, 1.0], 'range': [100.0, 200.0]},
            'annotations': [
                {'text': 'LeftOnly', 'x': 1.5, 'xref': 'x', 'y': 15.0, 'yref': 'y', 'showarrow': False},
                {'text': 'RightOnly', 'x': 1.0, 'xref': 'x2 domain', 'y': 150.0, 'yref': 'y2',
                 'xanchor': 'right', 'showarrow': False},
                {'text': 'OutOfRange', 'x': 1.5, 'xref': 'x', 'y': 999.0, 'yref': 'y', 'showarrow': False},
                {'text': '', 'x': 1.5, 'y': 15.0},
                {'text': 'NoCoords'},
                'not-a-dict',
            ],
            'shapes': [
                {'type': 'rect', 'xref': 'x2 domain', 'x0': 0, 'x1': 1, 'y0': 120.0, 'y1': 180.0, 'yref': 'y2'},
                {'type': 'rect', 'x0': 'bad', 'x1': 2, 'y0': 0, 'y1': 1},
            ],
        },
    }
    canvas, _, drawn = _capture_drawn_texts(monkeypatch, qtbot, fig)
    sp_left, sp_right = canvas._subplots[0], canvas._subplots[1]
    left_hits = [rect for rect, txt in drawn if txt == 'LeftOnly']
    right_hits = [rect for rect, txt in drawn if txt == 'RightOnly']
    assert len(left_hits) == 1 and sp_left.rect.contains(left_hits[0].center())
    assert len(right_hits) == 1 and sp_right.rect.contains(right_hits[0].center())
    assert not any(txt in ('OutOfRange', 'NoCoords') for _, txt in drawn)
