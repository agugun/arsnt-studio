"""Acceptance tests for #155: proportional ISO date axes on NativePlotCanvas (M0E.1 canvas prep)."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter

from arsnt_studio.plot_canvas import NativePlotCanvas, _parse_iso_date


def _render(qtbot, fig: dict, width: int = 560, height: int = 380):
    canvas = NativePlotCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(width, height)
    canvas.set_figure(fig)
    img = canvas.grab().toImage()
    return canvas, img


def test_iso_date_axis_spaces_irregular_dates_proportionally(qtbot):
    """2020-01-31 is 30/365 of the way from 2020-01-01 to 2020-12-31, never 50% as a category index."""
    fig = {
        'data': [{
            'type': 'scatter',
            'x': ['2020-01-01', '2020-01-31', '2020-12-31'],
            'y': [100.0, 120.0, 80.0],
            'mode': 'lines+markers',
            'name': 'Oil rate',
        }],
        'layout': {
            'title': {'text': 'P1 history'},
            'xaxis': {'range': ['2020-01-01', '2020-12-31']},
            'yaxis': {'title': {'text': 'sm3/d'}},
        },
    }
    canvas, _ = _render(qtbot, fig)
    sp = canvas._subplots[0]
    assert sp.x_date is True and sp.y_date is False
    assert sp.x_categories == []

    px0 = canvas._data_to_px(sp, _parse_iso_date('2020-01-01'), 100.0).x()
    px1 = canvas._data_to_px(sp, _parse_iso_date('2020-01-31'), 120.0).x()
    px2 = canvas._data_to_px(sp, _parse_iso_date('2020-12-31'), 80.0).x()
    frac = (px1 - px0) / (px2 - px0)
    assert frac == pytest.approx(30.0 / 365.0, abs=0.01)

    ticks = canvas._axis_ticks(sp, 'x')
    assert len(ticks) >= 2
    assert all(len(lbl) == 10 and lbl.startswith('2020-') for _, lbl in ticks)


def test_date_axis_shapes_annotations_and_explicit_tickvals(monkeypatch, qtbot):
    recorded: list[str] = []
    orig = QPainter.drawText

    def spy(self, *args, **kwargs):
        if args:
            recorded.append(str(args[-1]))
        return orig(self, *args, **kwargs)

    monkeypatch.setattr(QPainter, 'drawText', spy)

    fig = {
        'data': [
            {'type': 'scatter', 'x': ['2019-01-01', '2021-01-01'], 'y': [10.0, 20.0], 'mode': 'lines', 'name': 'Deck'},
            {'type': 'scatter', 'x': ['2019-06-15T12:00:00', '2020-07-01'], 'y': [12.0, 18.0], 'mode': 'markers',
             'name': 'Measured'},
        ],
        'layout': {
            'xaxis': {
                'type': 'date',
                'range': ['2019-01-01', '2021-01-01'],
                'tickvals': ['2019-01-01', '2020-01-01', '2021-01-01'],
                'ticktext': ['2019', '2020', '2021'],
            },
            'shapes': [
                {'type': 'line', 'x0': '2020-01-01', 'x1': '2020-01-01', 'yref': 'paper', 'y0': 0, 'y1': 1,
                 'line': {'color': '#D62728', 'dash': 'dash'}},
            ],
            'annotations': [
                {'text': 'Forecast start', 'x': '2020-01-01', 'xref': 'x', 'y': 0.9, 'yref': 'paper',
                 'showarrow': False},
            ],
        },
    }
    canvas, _ = _render(qtbot, fig)
    sp = canvas._subplots[0]
    assert [lbl for _, lbl in canvas._axis_ticks(sp, 'x')] == ['2019', '2020', '2021']
    assert 'Forecast start' in recorded


def test_schedule_date_x_categorical_y_click_and_hover_emit_iso_dates(qtbot):
    fig = {
        'data': [{
            'type': 'scatter',
            'x': ['2020-01-01', '2020-06-01', '2020-12-01'],
            'y': ['P1', 'P1', 'I1'],
            'mode': 'markers',
            'meta': {'role': 'schedule'},
        }],
        'layout': {'title': {'text': 'Well schedule'}},
    }
    canvas, _ = _render(qtbot, fig)
    sp = canvas._subplots[0]
    assert sp.x_date is True and sp.y_date is False
    assert sp.y_categories == ['P1', 'I1']

    clicked: list[tuple[str, dict]] = []
    canvas.point_clicked.connect(lambda role, payload: clicked.append((role, payload)))

    # Click directly on the second point ('2020-06-01', 'P1')
    pt = canvas._data_to_px(sp, _parse_iso_date('2020-06-01'), 0.0)
    canvas._emit_click_anchor(sp, pt)
    assert len(clicked) == 1
    role, payload = clicked[0]
    assert role == 'schedule'
    assert payload['x'] == '2020-06-01'
    assert payload['y'] == 'P1'

    # Hover emits ISO date text on X
    hovers: list[str] = []
    canvas.hover_changed.connect(hovers.append)
    canvas.show()
    qtbot.mouseMove(canvas, pt.toPoint())
    assert hovers and 'X: 2020-06-' in hovers[-1]


def test_non_date_or_invalid_date_strings_remain_categorical_without_raising(qtbot):
    fig = {
        'data': [{'type': 'scatter', 'x': ['2020-02-30', 'P1', 'I1'], 'y': [1.0, 2.0, 3.0], 'mode': 'markers'}],
        'layout': {},
    }
    canvas, _ = _render(qtbot, fig)
    sp = canvas._subplots[0]
    assert sp.x_date is False
    assert sp.x_categories == ['2020-02-30', 'P1', 'I1']
