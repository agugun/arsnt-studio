"""Well connections on the restart state slice (#226), from Core's own recorded answers (agugun/arsnt#558).

tests/fixtures/sim-state.json.gz (tools/record_sim_state_fixture.py): the main run's restart file has Core's own test
wells, so each slice carries Core's connections in it: PROD open at (1, 1, 1) and shut at (1, 1, 2) (ICON status
-1000), INJ open at (3, 2, 2) (status 2). `slices.unread`: a run whose ICON is missing, which Core says it can't read.
"""
import json

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

import test_sim_state as tss
from test_sim_state import REC, RUN, _ask_args, _idle, _view, core  # noqa: F401  (core is a fixture)
from arsnt_studio import sim_state_data as ssd
from arsnt_studio.plot_canvas import NativePlotCanvas


def _slice(ask, mutate=None, answer=None):
    a = answer or tss._answer(_ask_args(*ask))
    out = a['stdout'] if isinstance(a, dict) else a.stdout
    if mutate is not None:
        d = json.loads(out)
        mutate(d)
        out = json.dumps(d)
    return ssd.parse_slice(out, 0, RUN, *ask)


LAYER1, LAYER2, ROW1, COLUMN2 = (0, 'PRESSURE', 'layer', 1), (0, 'PRESSURE', 'layer', 2), \
    (0, 'PRESSURE', 'row', 1), (0, 'PRESSURE', 'column', 2)


def _unread():
    u = REC['slices']['unread']
    return ssd.parse_slice(u['slice']['stdout'], 0, u['run_id'], *LAYER1)


# ---- Core's connections, checked and said

def test_the_panel_says_core_s_connections_per_well():
    assert ssd.wells_text(_slice(LAYER1)) == '1 connection: PROD (1 open, 0 shut)'
    assert ssd.wells_text(_slice(LAYER2)) == '2 connections: PROD (0 open, 1 shut), INJ (1 open, 0 shut)'
    assert ssd.wells_text(_slice(ROW1)) == '2 connections: PROD (1 open, 1 shut)'
    assert ssd.wells_text(_slice(COLUMN2)) == 'No well connections in this slice'
    assert ssd.wells_text(_unread()) == ('Not read by Core: report step 0: INTEHEAD gives 2 wells but the file has '
                                         'no ICON: connections not read')
    older = _slice(LAYER1, mutate=lambda d: d.pop('connections'))
    assert not older['connections_given'] and ssd.wells_text(older) == ssd.NO_CONNECTIONS_FIELD
    lgr = _slice(LAYER1, mutate=lambda d: d.update(
        connections_note='the restart file has local grids: connections in them are not read'))
    assert ssd.wells_text(lgr) == ('1 connection: PROD (1 open, 0 shut) · the restart file has local grids: '
                                   'connections in them are not read')


def _move(d):
    d['connections'][0]['k'] = 2


def _outside(d):
    d['connections'][0]['i'] = 9


def _label(d):
    d['connections'][0]['status_label'] = 'closed'


def _null(d):
    d['connections'] = None


@pytest.mark.parametrize('mutate, says', [
    (_move, 'in this slice'), (_outside, 'inside the grid'), (_label, 'status_label'),
    (_null, 'null connections need a reason'),
])
def test_connections_that_don_t_hold_together_are_refused(mutate, says):
    with pytest.raises(ValueError, match=says):
        _slice(LAYER1, mutate=mutate)


def test_open_is_filled_shut_is_hollow_and_each_well_is_named_once():
    opened, shut, names = ssd.overlay_traces(_slice(LAYER2))      # a layer: columns I, rows J
    assert (opened['x'], opened['y'], opened['marker']['symbol']) == ([3], [2], 'circle')
    assert (shut['x'], shut['y'], shut['marker']['symbol']) == ([1], [1], 'circle-open')
    assert names['mode'] == 'text' and names['text'] == ['PROD', 'INJ'] and (names['x'], names['y']) == ([1, 3],
                                                                                                         [1, 2])
    opened, shut, names = ssd.overlay_traces(_slice(ROW1))        # a row: columns I, rows K
    assert (opened['x'], opened['y'], shut['x'], shut['y']) == ([1], [1], [1], [2])
    assert names['text'] == ['PROD'] and (names['x'], names['y']) == ([1], [1])    # beside its first connection
    assert all(t['meta']['role'] == 'skip' for t in ssd.overlay_traces(_slice(LAYER2)))   # clicks still pin cells
    assert ssd.overlay_traces(_slice(COLUMN2)) == [] and ssd.overlay_traces(_unread()) == []


def test_a_connected_cell_says_core_s_facts():
    sl = _slice(LAYER2)
    assert ssd.connections_at(sl, [3, 2, 2]) == [{'well': 'INJ', 'i': 3, 'j': 2, 'k': 2, 'status': 2,
                                                  'status_label': 'open'}]
    assert ssd.connection_text(ssd.connections_at(sl, [1, 1, 2])[0]) == 'PROD connection · shut (ICON status -1000)'
    assert ssd.connections_at(sl, [2, 1, 2]) == []


# ---- the view

def _overlay(v):
    return [t for t in v.canvas._figure['data'] if (t.get('meta') or {}).get('connections')]


def _show(qtbot, v, axis_index):
    v.index_spin.setValue(axis_index)
    _idle(qtbot, v)


def test_the_view_draws_core_s_connections_and_the_checkbox_hides_them(qtbot, core):
    v = _view(qtbot, core)
    assert v.fields['Wells in slice'].text() == '1 connection: PROD (1 open, 0 shut)'
    assert [t['meta']['connections'] for t in _overlay(v)] == ['open', 'names']
    _show(qtbot, v, 2)
    assert v.fields['Wells in slice'].text() == '2 connections: PROD (0 open, 1 shut), INJ (1 open, 0 shut)'
    assert [t['meta']['connections'] for t in _overlay(v)] == ['open', 'shut', 'names']
    v.wells_check.setChecked(False)
    assert _overlay(v) == [] and v.fields['Wells in slice'].text().startswith('2 connections')
    v.wells_check.setChecked(True)
    assert len(_overlay(v)) == 3


def test_hover_and_the_pinned_cell_add_the_connections(qtbot, core):
    v = _view(qtbot, core)
    _show(qtbot, v, 2)
    cell = v.canvas.cell_at(3, 2)
    said = ('I 3  J 2  K 2   PRESSURE 11 barsa   fail · geometry: nonpositive bulk volume'    # #231: QC first
            '   warn · petrophysics: porosity range   INJ connection · open (ICON status 2)')
    assert v.canvas.cell_text(cell) == said
    v.pin(cell)
    assert v.pin_label.text() == said
    kinds = [(t.get('marker') or {}).get('symbol') for t in v.canvas._figure['data'] if t.get('type') == 'scatter']
    assert kinds[-1] == 'diamond' and 'circle' in kinds and 'circle-open' in kinds     # the pin drawn on top
    v.wells_check.setChecked(False)
    assert v.pinned is not None and _overlay(v) == []                                 # the pin stays


def test_an_older_core_s_slice_says_so(qtbot, core, monkeypatch):
    answer = tss._answer

    def older(ask):
        a = answer(ask)
        if ask:
            d = json.loads(a.stdout)
            d.pop('connections', None)
            a.stdout = json.dumps(d)
        return a
    monkeypatch.setattr(tss, '_answer', older)
    v = _view(qtbot, core)
    assert v.fields['Wells in slice'].text() == ssd.NO_CONNECTIONS_FIELD and _overlay(v) == []


# ---- the canvas's hollow marker

def _rgb(img, pt):
    return QColor(img.pixel(int(pt.x()), int(pt.y()))).name()


def test_a_hollow_marker_is_an_outline_and_a_filled_one_is_solid(qtbot):
    c = NativePlotCanvas()
    qtbot.addWidget(c)
    c.resize(400, 300)
    c.show()
    c.set_figure({'data': [
        {'type': 'scatter', 'mode': 'markers', 'x': [1], 'y': [1], 'marker': {'symbol': 'circle-open', 'size': 18,
                                                                               'color': '#E8590C'}},
        {'type': 'scatter', 'mode': 'markers', 'x': [3], 'y': [1], 'marker': {'symbol': 'circle', 'size': 18,
                                                                               'color': '#E8590C'}}],
        'layout': {'xaxis': {'range': [0, 4]}, 'yaxis': {'range': [0, 2]}}})
    img = c.grab().toImage()
    sp = c._subplots[0]
    hollow, filled = c._data_to_px(sp, 1, 1), c._data_to_px(sp, 3, 1)
    radius = 9.0 * img.devicePixelRatio()                    # size 18: the canvas's radius cap
    scale = img.devicePixelRatio()
    at = lambda p, dx=0.0: QPointF((p.x() + dx) * scale, p.y() * scale)  # noqa: E731
    for dx in (0, 3, -3):                                     # nothing inside the hollow one: no marker colour
        inside = QColor(img.pixel(int(at(hollow, dx).x()), int(at(hollow, dx).y())))
        assert max(inside.red(), inside.green(), inside.blue()) - min(inside.red(), inside.green(),
                                                                      inside.blue()) < 30
    assert _rgb(img, at(filled)) == '#e8590c'                 # the filled one is solid
    edge = [_rgb(img, QPointF(at(hollow).x() + radius + d, at(hollow).y())) for d in (-1, 0, 1)]
    assert '#e8590c' in edge                                  # the outline is in the marker's colour
