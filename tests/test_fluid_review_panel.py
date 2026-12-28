"""Native presentation/lifecycle tests; no Core or engineering decisions."""
from copy import deepcopy

import pytest
from PySide6.QtWidgets import QPushButton

from arsnt_studio.fluid_review_panel import FluidReviewPanel, SCOPE_LABELS


@pytest.fixture
def payload():
    # Presentation-only stand-in, not a policy or trusted evidence fixture.
    outcomes = [('mandatory', 'fail', 'mandatory_failed'),
                ('material', 'material_warning', 'material_warning_unacknowledged'),
                ('material', 'material_warning', 'material_warning_unacknowledged'),
                ('mandatory', 'pass', None), ('advisory', 'advisory', None),
                ('advisory', 'not_evaluated', None)]
    scopes = []
    for i, (scope, (severity, outcome, blocker)) in enumerate(zip(SCOPE_LABELS, outcomes), 1):
        digest = f'{i:x}' * 64
        finding = {'rule': {'rule_id': f'synthetic.{i}', 'description': f'Fixture finding {i}'},
                   'assessment': {'severity': severity, 'category': 'diagnostic' if i == 6 else 'physical',
                                  'outcome': outcome, 'blocker': blocker, 'finding_sha256': digest,
                                  'reason': 'capture_unavailable' if i == 6 else 'fixture'},
                   'evidence': [{'source': f'fixture:{i}', 'sha256': 'f' * 64, 'anchor': f'/outcomes/{i}'}]}
        scopes.append({'scope': scope, 'capture_state': 'recorded', 'findings': [finding]})
    return {'inventory_sha256': 'b' * 64, 'inventory': {
        'version_id': 42, 'review_id': 'test-review', 'revision_sha256': 'a' * 64,
        'engineering_acceptance': 'not_evaluated', 'scopes': scopes}}


@pytest.fixture
def panel(qtbot, payload):
    w = FluidReviewPanel()
    qtbot.addWidget(w)
    w.set_summary(payload)
    assert w.outcome_filter.currentData() == 'blocker'
    assert w.model.rowCount() == 3
    select_filter(w.outcome_filter, 'all')
    return w


def select_filter(combo, key):
    index = combo.findData(key)
    assert index >= 0
    combo.setCurrentIndex(index)


def test_scope_and_display(panel):
    assert panel.scope_filter.count() == 7
    assert panel.model.rowCount() == 6
    assert '6 of 6 scopes recorded' in panel.status.text()
    assert 'Engineering acceptance not evaluated' in panel.status.text()
    assert '1 mandatory failure' in panel.count.text()
    assert '2 material warnings' in panel.count.text()
    assert '1 not evaluated' in panel.count.text()
    assert 'Fluid revision #42' in panel.context.text()
    assert panel.model.data(panel.model.index(5, 4)) == 'Not evaluated'
    assert panel.model.data(panel.model.index(5, 5)) == 'capture unavailable'
    assert set(b.text() for b in panel.findChildren(QPushButton)) == {'Inspect evidence'}
    assert panel.evidence.isReadOnly()


def test_scope_and_outcome_filter_preserves_warning_identity(panel):
    select_filter(panel.outcome_filter, 'material_warning')
    assert panel.model.rowCount() == 2
    assert {f['assessment']['finding_sha256'] for _, f in panel.model.rows} == {'2' * 64, '3' * 64}
    select_filter(panel.scope_filter, tuple(SCOPE_LABELS)[2])
    assert panel.model.rowCount() == 1
    assert panel.model.rows[0][1]['assessment']['finding_sha256'] == '3' * 64
    select_filter(panel.outcome_filter, 'pass')
    assert panel.model.rowCount() == 0 and not panel.inspect.isEnabled()
    select_filter(panel.scope_filter, None)
    select_filter(panel.outcome_filter, 'blocker')
    assert panel.model.rowCount() == 3


def request(panel, qtbot, row):
    panel.table.selectRow(row)
    assert panel.inspect.isEnabled()
    with qtbot.waitSignal(panel.evidence_requested, timeout=1000) as event:
        panel.inspect.click()
    return event.args[0]


def test_request_and_late_success_error(panel, qtbot):
    a = request(panel, qtbot, 1)
    assert a.version_id == 42 and a.review_id == 'test-review'
    assert a.inventory_sha256 == 'b' * 64 and a.revision_sha256 == 'a' * 64
    assert a.scope == tuple(SCOPE_LABELS)[1] and a.rule_id == 'synthetic.2'
    assert a.finding_sha256 == '2' * 64
    assert a.evidence_refs == (('fixture:2', 'f' * 64, '/outcomes/2'),)
    assert not panel.inspect.isEnabled()
    b = request(panel, qtbot, 2)
    assert a != b
    assert not panel.set_evidence_result(a, text='late response')
    assert not panel.set_evidence_result(a, error='late error')
    assert 'late' not in panel.evidence.toPlainText()
    assert panel.set_evidence_result(b, text='Exact evidence <b>not HTML</b>')
    assert panel.evidence.toPlainText() == 'Exact evidence <b>not HTML</b>'
    assert panel.inspect.isEnabled()
    c = request(panel, qtbot, 2)
    assert c != b
    assert panel.set_evidence_result(c, error='inventory changed; refresh')
    assert 'inventory changed' in panel.evidence.toPlainText()
    assert not panel.set_evidence_result(c, text='late retry')


def test_refresh_and_clear_invalidate(panel, qtbot, payload):
    old = request(panel, qtbot, 1)
    updated = deepcopy(payload)
    updated['inventory']['version_id'] = 43
    updated['inventory_sha256'] = 'c' * 64
    panel.set_summary(updated)
    assert not panel.set_evidence_result(old, text='stale')
    current = request(panel, qtbot, 0)
    assert current.version_id == 43 and current.inventory_sha256 == 'c' * 64
    panel.clear('Loading another revision…')
    assert panel.model.rowCount() == 0 and not panel.inspect.isEnabled()
    assert not panel.set_evidence_result(current, error='stale')
    assert not panel.evidence.toPlainText()
    assert 'Loading another revision' in panel.context.text()


def test_unavailable_evidence_and_no_acceptance(panel, payload):
    payload['inventory']['scopes'][5]['findings'][0]['evidence'] = []
    panel.set_summary(payload)
    select_filter(panel.outcome_filter, 'all')
    panel.table.selectRow(5)
    assert not panel.inspect.isEnabled()
    assert 'No evidence reference recorded' in panel.evidence.toPlainText()
    payload['inventory']['engineering_acceptance'] = 'accepted'
    with pytest.raises(ValueError):
        panel.set_summary(payload)
    assert panel.model.rowCount() == 0
