"""Acceptance tests for #149: paper-referenced rect shapes and layout annotations on NativePlotCanvas."""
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


@pytest.mark.parametrize('x_type, xs', [
    ('linear', [0.10, 0.25, 0.30]),
    ('log', [1.0, 50.0, 500.0]),
], ids=['linear-x', 'log-x'])
def test_paper_rect_band_spans_full_subplot_width_on_linear_and_log_axes(qtbot, x_type, xs):
    """Core PR #511 draws missing/inactive depth bands with xref='paper', x0=0, x1=1 on reversed TVD y-axes."""
    fig = {
        'data': [{'type': 'scatter', 'x': xs, 'y': [1500.0, 1520.0, 1540.0], 'mode': 'lines'}],
        'layout': {
            'title': {'text': 'Vertical profile'},
            'xaxis': {'type': x_type, 'title': {'text': 'PERMX' if x_type == 'log' else 'PORO'}},
            'yaxis': {'autorange': 'reversed', 'range': [1540.0, 1500.0], 'title': {'text': 'TVD (m)'}},
            'shapes': [
                {
                    'type': 'rect',
                    'xref': 'paper',
                    'x0': 0,
                    'x1': 1,
                    'y0': 1510.0,
                    'y1': 1520.0,
                    'fillcolor': 'rgba(214, 39, 40, 0.35)',
                    'line': {'width': 0},
                },
            ],
        },
    }
    canvas, img = _render(qtbot, fig)
    sp = canvas._subplots[0]

    # Sample pixels near left edge and right edge inside the red depth band (y = 1515) vs outside (y = 1535)
    y_in = int(round(canvas._data_to_px(sp, xs[0], 1515.0).y()))
    y_out = int(round(canvas._data_to_px(sp, xs[0], 1535.0).y()))
    x_left = int(round(sp.rect.left() + 8))
    x_right = int(round(sp.rect.right() - 8))

    bg_left = img.pixelColor(x_left, y_out)
    bg_right = img.pixelColor(x_right, y_out)
    band_left = img.pixelColor(x_left, y_in)
    band_right = img.pixelColor(x_right, y_in)

    # Both left and right edges inside the band are tinted red relative to the unshaded background
    assert band_left.red() > band_left.blue() + 20
    assert band_right.red() > band_right.blue() + 20
    assert band_left.rgb() != bg_left.rgb()
    assert band_right.rgb() != bg_right.rgb()


def test_rect_shape_honours_explicit_opacity_and_rgba_alpha(qtbot):
    def make_fig(shape_extra: dict) -> dict:
        return {
            'data': [{'type': 'scatter', 'x': [0.0, 10.0], 'y': [0.0, 10.0], 'mode': 'markers'}],
            'layout': {
                'xaxis': {'range': [0.0, 10.0]},
                'yaxis': {'range': [0.0, 10.0]},
                'shapes': [{
                    'type': 'rect', 'xref': 'paper', 'x0': 0, 'x1': 1, 'y0': 2.0, 'y1': 8.0,
                    **shape_extra,
                }],
            },
        }

    c_full, img_full = _render(qtbot, make_fig({'fillcolor': '#FF0000', 'opacity': 1.0}))
    c_half, img_half = _render(qtbot, make_fig({'fillcolor': 'rgba(255, 0, 0, 0.5)'}))
    sp = c_full._subplots[0]
    px = int(round(sp.rect.left() + 10))
    py = int(round(sp.rect.center().y()))

    # Full opacity #FF0000 paints pure red; 0.5 rgba blends with light plot background
    col_full = img_full.pixelColor(px, py)
    col_half = img_half.pixelColor(px, py)
    assert (col_full.red(), col_full.green(), col_full.blue()) == (255, 0, 0)
    assert col_half.red() > 230 and 90 < col_half.green() < 160


@pytest.mark.parametrize('xref', ['paper', 'x domain'])
def test_layout_annotations_draw_zone_top_labels_at_expected_position(monkeypatch, qtbot, xref):
    """Plotly fig.add_hline(..., annotation_text=..., annotation_position='right') uses xref='x domain' or 'paper'."""
    fig = {
        'data': [{'type': 'scatter', 'x': [0.1, 0.3], 'y': [1500.0, 1600.0], 'mode': 'lines'}],
        'layout': {
            'xaxis': {'range': [0.0, 0.4]},
            'yaxis': {'autorange': 'reversed', 'range': [1600.0, 1500.0]},
            'shapes': [
                {'type': 'line', 'xref': xref, 'x0': 0, 'x1': 1, 'y0': 1540.0, 'y1': 1540.0,
                 'line': {'color': 'black', 'width': 0.8, 'dash': 'dot'}},
            ],
            'annotations': [
                {
                    'text': 'Zone B',
                    'x': 1.0,
                    'xref': xref,
                    'y': 1540.0,
                    'yref': 'y',
                    'xanchor': 'right',
                    'yanchor': 'bottom',
                    'showarrow': False,
                },
            ],
        },
    }
    canvas, img, drawn = _capture_drawn_texts(monkeypatch, qtbot, fig)
    sp = canvas._subplots[0]

    hits = [(rect, txt) for rect, txt in drawn if txt == 'Zone B']
    assert len(hits) == 1
    rect, _ = hits[0]
    expected_y = canvas._data_to_px(sp, 0.2, 1540.0).y()
    assert rect.right() <= sp.rect.right()
    assert rect.right() >= sp.rect.right() - 12.0
    assert rect.bottom() == pytest.approx(expected_y, abs=4.0)

    # Pixel check: foreground ink is painted inside the annotation rect
    bg_rgb = QColor('#FAFBFC').rgb()
    x0, x1 = max(0, int(rect.left())), min(img.width() - 1, int(rect.right()))
    y0, y1 = max(0, int(rect.top())), min(img.height() - 1, int(rect.bottom()))
    assert any(img.pixel(x, y) != bg_rgb for y in range(y0, y1 + 1) for x in range(x0, x1 + 1))


def test_annotations_and_shapes_respect_subplot_refs_and_ignore_malformed(monkeypatch, qtbot):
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
                {'text': 'LeftOnly', 'x': 1.5, 'xref': 'x', 'y': 15.0, 'yref': 'y'},
                {'text': 'RightOnly', 'x': 1.0, 'xref': 'x2 domain', 'y': 150.0, 'yref': 'y2', 'xanchor': 'right'},
                {'text': 'OutOfRange', 'x': 1.5, 'xref': 'x', 'y': 999.0, 'yref': 'y'},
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
