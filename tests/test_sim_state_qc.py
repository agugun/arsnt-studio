"""The geo model's QC findings on the restart state slice (#231), from Core's own recorded answers (agugun/arsnt#578).

tests/fixtures/sim-state.json.gz (tools/record_sim_state_fixture.py): the main run's geo version has Core's own test
QC summary, of which Core passes through, in order: a fail finding on cells (1, 1, 1) and (3, 2, 2); a warn finding on
layer K 2; a warn finding listing 1 of 1,500 cells, (2, 1, 1), truncated, and naming layer K 1. `same` has no summary;
`dims` has other dimensions.
"""
import copy
import json

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

import test_sim_state as tss
from test_sim_state import REC, RUN, _ask_args, _idle, _view, core  # noqa: F401  (core is a fixture)
from arsnt_studio import sim_state_data as ssd
from arsnt_studio.plot_canvas import NativePlotCanvas

FAIL = 'fail · geometry: nonpositive bulk volume'
POROSITY = 'warn · petrophysics: porosity range'
THIN = 'warn · geometry: thin cells'


def _listing(mutate=None, answer=None):
    out = (answer or tss._answer([])).stdout if not isinstance(answer, str) else answer
    if mutate is not None:
        d = json.loads(out)
        mutate(d)
        out = json.dumps(d)
    return ssd.parse_listing(out, 0, RUN)


def _slice(step, kw, axis, index):
    a = tss._answer(_ask_args(step, kw, axis, index))
    return ssd.parse_slice(a.stdout, 0, RUN, step, kw, axis, index)


def _geo_run(name):
    g = REC['geo_runs'][name]
    return ssd.parse_listing(g['listing']['stdout'], 0, g['run_id'])


# ---- Core's findings, checked and said

def test_core_s_findings_and_why_there_are_none():
    assert ssd.qc_off(_listing()) == ''
    assert ssd.qc_off(_geo_run('same')).startswith('Not given by Core: the geo version has no QC summary (')
    assert ssd.qc_off(_geo_run('dims')) == (
        "Not given by Core: the dimensions differ: the geo model's QC cells aren't the run's cells")
    assert ssd.qc_off(_listing(lambda d: d['geo']['geo'].pop('qc'))) == ssd.NO_QC_FIELD
    assert ssd.qc_off(_listing(lambda d: d.pop('geo'))) == ssd.NO_QC_FIELD
    assert ssd.qc_off(_listing(lambda d: d.update(geo={'deck_id': 1, 'geo': None,
                                                       'reason': 'the deck names no geo version'}))) == (
        'No geo model: the deck names no geo version')


def _status(d):
    d['geo']['geo']['qc']['findings'][0]['status'] = 'pass'


def _outside(d):
    d['geo']['geo']['qc']['findings'][0]['cells']['ijk'][0] = [4, 1, 1]


def _layer(d):
    d['geo']['geo']['qc']['findings'][1]['layers'] = [3]


def _count(d):
    d['geo']['geo']['qc']['findings'][0]['cells']['count'] = 1


def _neither(d):
    d['geo']['geo']['qc']['findings'][1].pop('layers')


def _null(d):
    d['geo']['geo']['qc'] = None


@pytest.mark.parametrize('mutate, says', [
    (_status, 'warn or fail'), (_outside, 'inside the grid'), (_layer, 'inside the grid'), (_count, 'with count'),
    (_neither, 'name cells or layers'), (_null, 'a null geo qc needs a reason'),
])
def test_findings_that_don_t_hold_together_are_refused(mutate, says):
    with pytest.raises(ValueError, match=says):
        _listing(mutate)


def test_the_panel_lists_core_s_findings_with_what_of_each_is_in_this_slice():
    lst = _listing()
    assert ssd.qc_text(lst, _slice(0, 'PRESSURE', 'layer', 1)).split('\n') == [
        "3 of 7 findings in the geo model's QC summary",
        f'{FAIL} — 1 of 2 listed cells in this slice',
        f'{POROSITY} — layer K 2',
        f'{THIN} — 1 of 1 listed cells in this slice; 1 of 1,500 cells listed by the QC: only those are marked; '
        'layer K 1']
    assert ssd.qc_text(lst, None).split('\n')[1] == f'{FAIL} — 2 listed cells'
    assert ssd.qc_text(_geo_run('dims'), None) == ssd.qc_off(_geo_run('dims'))


def _marks(lst, sl):
    return {t['meta']['qc']: sorted(zip(t['x'], t['y'])) for t in ssd.qc_traces(lst, sl)}


def test_the_marks_are_in_core_s_cells_red_for_fail_amber_for_warn():
    lst = _listing()
    every = sorted((c, r) for r in (1, 2) for c in (1, 2, 3))
    assert _marks(lst, _slice(0, 'PRESSURE', 'layer', 1)) == {'warn': every, 'fail': [(1, 1)]}   # layer K 1 whole
    assert _marks(lst, _slice(0, 'PRESSURE', 'layer', 2)) == {'warn': every, 'fail': [(3, 2)]}
    assert _marks(lst, _slice(0, 'PRESSURE', 'row', 1)) == {'warn': every, 'fail': [(1, 1)]}     # K rows 1 and 2
    assert _marks(lst, _slice(0, 'PRESSURE', 'column', 2)) == {'warn': sorted((c, r) for r in (1, 2) for c in (1, 2))}
    traces = ssd.qc_traces(lst, _slice(0, 'PRESSURE', 'layer', 1))
    assert [t['meta']['qc'] for t in traces] == ['warn', 'fail']                                  # fail on top
    assert [t['marker']['color'] for t in traces] == [ssd.QC_COLOURS['warn'], ssd.QC_COLOURS['fail']]
    assert all(t['marker']['symbol'] == 'square-open' and t['meta']['role'] == 'skip' for t in traces)
    assert ssd.qc_traces(_geo_run('same'), _slice(0, 'PRESSURE', 'layer', 1)) == []


def test_a_cell_s_findings_are_core_s():
    lst = _listing()
    assert [ssd.qc_finding_text(f) for f in ssd.qc_at(lst, [1, 1, 1])] == [FAIL, THIN]
    assert [ssd.qc_finding_text(f) for f in ssd.qc_at(lst, [3, 2, 2])] == [FAIL, POROSITY]
    assert [ssd.qc_finding_text(f) for f in ssd.qc_at(lst, [2, 1, 2])] == [POROSITY]


# ---- the view

def _qc_traces(v):
    return [t for t in v.canvas._figure['data'] if (t.get('meta') or {}).get('qc')]


def test_the_view_marks_core_s_findings_and_the_checkbox_hides_them(qtbot, core):
    v = _view(qtbot, core)
    assert v.qc_check.isEnabled() and v.qc_check.isChecked()
    assert [t['meta']['qc'] for t in _qc_traces(v)] == ['warn', 'fail']
    assert v.fields['Geo QC findings'].text().startswith("3 of 7 findings in the geo model's QC summary\n")
    assert v.fields['Geo model'].toolTip().startswith('QC summary: <workspace>/main/files/qc/')
    roles = [(t.get('meta') or {}) for t in v.canvas._figure['data']]
    first_qc = next(i for i, m in enumerate(roles) if m.get('qc'))
    first_well = next(i for i, m in enumerate(roles) if m.get('connections'))
    assert first_qc < first_well                                                   # under the wells
    v.pin(v.canvas.cell_at(1, 1))
    assert (v.canvas._figure['data'][-1].get('marker') or {}).get('symbol') == 'diamond'   # and the pin
    assert v.pin_label.text().startswith(f'I 1  J 1  K 1   PRESSURE 0 barsa   {FAIL}   {THIN}')
    v.qc_check.setChecked(False)
    assert _qc_traces(v) == [] and v.pinned is not None
    assert v.canvas.cell_text(v.canvas.cell_at(1, 1)).startswith(f'I 1  J 1  K 1   PRESSURE 0 barsa   {FAIL}')
    v.qc_check.setChecked(True)
    assert len(_qc_traces(v)) == 2


def test_the_panel_follows_the_slice(qtbot, core):
    v = _view(qtbot, core)
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    assert v.fields['Geo QC findings'].text().split('\n')[1] == f'{FAIL} — 1 of 2 listed cells in this slice'
    assert sorted(zip(_qc_traces(v)[1]['x'], _qc_traces(v)[1]['y'])) == [(3, 2)]


def test_an_older_core_or_no_findings_switch_the_marks_off(qtbot, core, monkeypatch):
    answer = tss._answer

    def older(ask):
        a = copy.copy(answer(ask))
        if not ask:
            d = json.loads(a.stdout)
            d['geo']['geo'].pop('qc')
            a.stdout = json.dumps(d)
        return a
    monkeypatch.setattr(tss, '_answer', older)
    v = _view(qtbot, core)
    assert not v.qc_check.isEnabled() and _qc_traces(v) == []
    assert v.fields['Geo QC findings'].text() == v.qc_check.toolTip() == ssd.NO_QC_FIELD
    assert v.canvas.cell_text(v.canvas.cell_at(1, 1)) == (
        'I 1  J 1  K 1   PRESSURE 0 barsa   PROD connection · open (ICON status 1)')


# ---- the canvas's square

def test_an_open_square_is_an_outline_in_its_colour(qtbot):
    c = NativePlotCanvas()
    qtbot.addWidget(c)
    c.resize(400, 300)
    c.show()
    c.set_figure({'data': [{'type': 'scatter', 'mode': 'markers', 'x': [2], 'y': [1],
                            'marker': {'symbol': 'square-open', 'size': 18, 'color': '#E03131'}}],
                  'layout': {'xaxis': {'range': [0, 4]}, 'yaxis': {'range': [0, 2]}}})
    img = c.grab().toImage()
    scale = img.devicePixelRatio()
    pt = c._data_to_px(c._subplots[0], 2, 1)
    at = lambda dx, dy: QColor(img.pixel(int((pt.x() + dx) * scale), int((pt.y() + dy) * scale)))  # noqa: E731
    inside = at(3, 3)
    assert max(inside.red(), inside.green(), inside.blue()) - min(inside.red(), inside.green(), inside.blue()) < 30
    edges = [at(9 + d, 4).name() for d in (-1, 0, 1)] + [at(4, 9 + d).name() for d in (-1, 0, 1)]
    assert '#e03131' in edges                                       # the square's right and bottom sides
