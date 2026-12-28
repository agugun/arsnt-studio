"""Native curve presentation: exact Core points, never recompute violations."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from arsnt_studio import backend, fluid_review_data as fr
from arsnt_studio.fluid_review_curve import SCOPE, prepare_curve, MAX_POINTS
from arsnt_studio.fluid_review_workspace import FluidReviewWorkspace
from tests.test_fluid_review_adapter import capture  # noqa: F401
from tests.test_fluid_review_workspace import _summary, _evidence


def source(capture, rule):
    s = fr.selected_scope(capture['summary'], SCOPE)
    finding = next(f for f in s['findings'] if f['rule']['rule_id'].startswith(rule))
    refs = finding['evidence']
    doc = json.loads(next(e['evidence']['canonical_json'] for e in capture['evidence'] if e['evidence']['scope'] == SCOPE))
    request = SimpleNamespace(scope=SCOPE, rule_id=finding['rule']['rule_id'])
    return request, [fr.resolve_pointer(doc, r['anchor']) for r in refs]


@pytest.mark.parametrize('rule,axis,unit,violations', [
    ('fluid.curve.pvto.undersaturated_bo', 'Pressure', 'rm3/sm3', True),
    ('fluid.curve.pvto.undersaturated_mu', 'Pressure', 'cP', True),
    ('fluid.curve.pvto.saturated_bo', 'Solution GOR (Rs)', 'rm3/sm3', False),
    ('fluid.curve.pvdg.viscosity_increasing', 'Pressure', 'cP', False),
])
def test_exact_core_points_and_pairs(capture, rule, axis, unit, violations):
    request, anchored = source(capture, rule)
    curve = prepare_curve(request, anchored)
    assert curve is not None
    e = anchored[0]['evidence']
    data = curve.figure['data']
    assert data[0]['x'] == [p['axis'] for p in e['points']]
    assert data[0]['y'] == [p['value'] for p in e['points']]
    assert curve.headers[0] == f'{axis} ({e["axis_unit"]})'
    assert unit in curve.headers[1]
    assert len(curve.rows) == len(e['points'])
    assert 'PVTNUM' in curve.note
    if violations:
        assert len(data) == 2
        assert data[1]['x'] == [v for pair in e['violating_pairs'] for v in (pair[0]['axis'], pair[1]['axis'], None)]
        assert 'Rs branch' in curve.note
        assert any(row[2] == 'Reported pair' for row in curve.rows)
    else:
        assert len(data) == 1
        assert all(row[2] == '—' for row in curve.rows)


@pytest.mark.parametrize('problem', ['rule', 'unit', 'point', 'region', 'pair', 'oversized', 'invalid', 'multiple'])
def test_unsupported_or_invalid_plot_refuses(capture, problem):
    request, anchored = source(capture, 'fluid.curve.pvto.undersaturated_bo')
    e = anchored[0]['evidence']
    if problem == 'rule':
        request.rule_id = 'something-else'
    elif problem == 'unit':
        e['axis_unit'] = None
    elif problem == 'point':
        e['points'][0]['axis'] = float('inf')
    elif problem == 'region':
        e['region'] = 999
    elif problem == 'pair':
        e['violating_pairs'][0][0] = deepcopy(e['violating_pairs'][0][0])
        e['violating_pairs'][0][0]['axis'] = -10
    elif problem == 'oversized':
        e['points'] = e['points'] * (MAX_POINTS + 1)
    elif problem == 'invalid':
        e['invalid_inputs'] = ['unavailable']
    else:
        anchored.append(anchored[0])
    assert prepare_curve(request, anchored) is None


def test_native_plot_row_drilldown_and_invalidation(qtbot, workspace, monkeypatch, capture):
    view = FluidReviewWorkspace()
    qtbot.addWidget(view)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary',
                        lambda _, version, rid: _summary(capture, version, rid))
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence',
                        lambda _, summary, scope: _evidence(capture, summary, scope))
    view.set_target(workspace, 1)
    view.activate()
    panel = view.panel
    qtbot.waitUntil(lambda: panel.model.rowCount() > 0)
    row = next(i for i, (s, f) in enumerate(panel.model.rows)
               if s == SCOPE and f['rule']['rule_id'].startswith('fluid.curve.pvto.undersaturated_bo'))
    panel.table.selectRow(row)
    panel.inspect.click()
    qtbot.waitUntil(lambda: panel.evidence_tabs.isTabEnabled(1))
    assert panel.evidence_tabs.currentWidget() is panel.curve_view
    assert 'Anchor:' in panel.evidence.toPlainText()
    assert panel.curve_view.model.rowCount() == 2
    panel.curve_view.canvas.point_clicked.emit('review_curve', {'curveNumber': 1, 'pointNumber': 1})
    assert panel.curve_view.table.selectionModel().selectedRows()[0].row() == 1
    panel.table.selectRow(next(i for i, (s, _) in enumerate(panel.model.rows) if s != SCOPE))
    assert not panel.evidence_tabs.isTabEnabled(1)
    assert panel.curve_view.model.rowCount() == 0
    panel.inspect.click()
    qtbot.waitUntil(lambda: panel.inspect.isEnabled())
    assert not panel.evidence_tabs.isTabEnabled(1)
    assert 'Anchor:' in panel.evidence.toPlainText()
    view.refresh()
    assert panel.curve_view.model.rowCount() == 0
    qtbot.waitUntil(lambda: panel.model.rowCount() > 0)
    assert not panel.evidence_tabs.isTabEnabled(1)


def test_late_curve_result_cannot_reopen_after_selection_change(qtbot, capture):
    from arsnt_studio.fluid_review_panel import FluidReviewPanel
    panel = FluidReviewPanel()
    qtbot.addWidget(panel)
    panel.set_summary(capture['summary'])
    row = next(i for i, (s, f) in enumerate(panel.model.rows)
               if s == SCOPE and f['rule']['rule_id'].startswith('fluid.curve.pvto.undersaturated_bo'))
    panel.table.selectRow(row)
    with qtbot.waitSignal(panel.evidence_requested, timeout=1000) as emitted:
        panel.inspect.click()
    request = emitted.args[0]
    _, anchored = source(capture, 'fluid.curve.pvto.undersaturated_bo')
    curve = prepare_curve(request, anchored)
    assert curve
    panel.table.selectRow(next(i for i, (s, _) in enumerate(panel.model.rows) if s != SCOPE))
    assert not panel.set_evidence_result(request, text='old', curve=curve)
    assert not panel.evidence_tabs.isTabEnabled(1)
    assert panel.curve_view.model.rowCount() == 0
