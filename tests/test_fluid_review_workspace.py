"""Native lifecycle tests with Core-produced synthetic summary and evidence."""
from copy import deepcopy
import json
import threading

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from arsnt_studio import backend, fluid_review_data as fr
from arsnt_studio.fluid_review_workspace import FluidReviewWorkspace, _preview
from arsnt_studio.fluid_view import FluidStoredView
from tests.test_fluid_qc import data
from tests.test_fluid_review_adapter import capture, rehash  # noqa: F401


def _summary(capture, version, review):
    s = deepcopy(capture['summary'])
    s['inventory']['review_id'] = review
    rehash(s)
    return fr.validate_summary(s, version, review)


def _evidence(capture, summary, scope):
    e = deepcopy(next(e for e in capture['evidence'] if e['evidence']['scope'] == scope))
    e['review_id'] = summary['inventory']['review_id']
    e['inventory_sha256'] = summary['inventory_sha256']
    return fr.parse_evidence(json.dumps(e), 0, summary, scope)


def _drain():
    assert QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()


def test_native_tab_lazy_summary_selected_evidence_and_refresh(qtbot, workspace, monkeypatch, capture):
    view = FluidStoredView()
    qtbot.addWidget(view)
    calls = []
    main = threading.get_ident()

    def summary(reader, version, review):
        assert threading.get_ident() != main
        assert reader.connection == workspace
        calls.append(('summary', review))
        return _summary(capture, version, review)

    def evidence(reader, summary, scope):
        assert threading.get_ident() != main
        calls.append(('evidence', scope))
        return _evidence(capture, summary, scope)

    monkeypatch.setattr(backend.StudyReader, 'read_fluid_qc_data', lambda *_: data())
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary', summary)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence', evidence)
    before = workspace.database.read_bytes()
    view.load(workspace, 1)
    qtbot.waitUntil(lambda: not view.loading)
    assert not calls
    review = view.review_view
    view.view_tabs.setCurrentWidget(review)
    qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
    assert len(calls) == 1
    assert review.panel.outcome_filter.currentData() == 'blocker'
    scope, finding = review.panel._selected()
    assert finding['evidence']
    review.panel.inspect.click()
    qtbot.waitUntil(lambda: review.panel.inspect.isEnabled())
    assert calls[-1] == ('evidence', scope)
    assert 'Anchor: ' + finding['evidence'][0]['anchor'] in review.panel.evidence.toPlainText()
    assert 'SHA-256: ' + finding['evidence'][0]['sha256'] in review.panel.evidence.toPlainText()
    view.view_tabs.setCurrentIndex(0)
    assert view.rows_model.rowCount() > 0
    view.view_tabs.setCurrentWidget(review)
    assert len(calls) == 2
    review.refresh_button.click()
    qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
    assert calls[0][1] != calls[-1][1]
    assert 'Anchor:' not in review.panel.evidence.toPlainText()
    view.invalidate()
    assert review.panel.model.rowCount() == 0
    assert not review.refresh_button.isEnabled()
    assert workspace.database.read_bytes() == before


def test_unsupported_and_late_summary(qtbot, workspace, monkeypatch, capture):
    review = FluidReviewWorkspace()
    qtbot.addWidget(review)
    started, release = threading.Event(), threading.Event()

    def read(reader, version, rid):
        if version == 1:
            started.set()
            assert release.wait(5)
            return _summary(capture, version, rid)
        raise ValueError('Core does not declare fluid review-data')

    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary', read)
    try:
        review.set_target(workspace, 1)
        review.activate()
        qtbot.waitUntil(started.is_set)
        review.set_target(workspace, 2)
        review.activate()
        qtbot.waitUntil(lambda: 'does not declare' in review.panel.context.text())
        release.set()
        _drain()
        assert review.panel.model.rowCount() == 0
        assert 'does not declare' in review.panel.context.text()
        assert review.refresh_button.isEnabled()
    finally:
        release.set()
        _drain()


def test_refresh_ignores_pending_evidence_and_refusal(qtbot, workspace, monkeypatch, capture):
    review = FluidReviewWorkspace()
    qtbot.addWidget(review)
    started, release = threading.Event(), threading.Event()
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary',
                        lambda _, version, rid: _summary(capture, version, rid))

    def read(reader, summary, scope):
        started.set()
        assert release.wait(5)
        return _evidence(capture, summary, scope)

    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence', read)
    try:
        review.set_target(workspace, 1)
        review.activate()
        qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
        review.panel.inspect.click()
        qtbot.waitUntil(started.is_set)
        review.refresh_button.click()
        qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
        release.set()
        _drain()
        assert 'Anchor:' not in review.panel.evidence.toPlainText()

        def stale(*_):
            raise ValueError('inventory changed; refresh review')
        monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence', stale)
        review.panel.inspect.click()
        qtbot.waitUntil(lambda: 'inventory changed' in review.panel.evidence.toPlainText())
        assert review.refresh_button.isEnabled()
    finally:
        release.set()
        _drain()


def test_preview_is_bounded():
    assert _preview({'value': 'short'}) == '{\n  "value": "short"\n}'
    out = _preview({'value': 'x' * 100000}, limit=100)
    assert len(out) < 300 and 'Preview truncated' in out


def test_contextual_warning_draft_real_core_fixture_no_writes(qtbot, workspace, monkeypatch, capture):
    review = FluidReviewWorkspace()
    qtbot.addWidget(review)
    calls = []
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary',
                        lambda _, version, rid: _summary(capture, version, rid))

    def read(reader, summary, scope):
        calls.append(scope)
        return _evidence(capture, summary, scope)

    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence', read)
    before_db = workspace.database.read_bytes()
    before_store = {p: p.read_bytes() for p in workspace.file_store.rglob('*') if p.is_file()}
    review.set_target(workspace, 1)
    review.activate()
    panel = review.panel
    qtbot.waitUntil(lambda: panel.model.rowCount() > 0)
    panel.outcome_filter.setCurrentIndex(panel.outcome_filter.findData('material_warning'))
    panel.table.selectRow(0)
    scope, finding = panel._selected()
    assert panel.evidence_tabs.isTabEnabled(2) and not panel.justification.isEnabled()
    panel.inspect.click()
    qtbot.waitUntil(panel.justification.isEnabled)
    panel.justification.setPlainText('Synthetic engineering rationale')
    panel.save_draft.click()
    draft, = panel.warning_drafts()
    assert calls == [scope]
    assert draft.evidence.scope == scope
    assert draft.evidence.finding_sha256 == finding['assessment']['finding_sha256']
    assert draft.evidence.inventory_sha256 == review._summary['inventory_sha256']
    assert finding['assessment']['acknowledged'] is False
    assert finding['assessment']['blocker'] == 'material_warning_unacknowledged'
    assert workspace.database.read_bytes() == before_db
    assert {p: p.read_bytes() for p in workspace.file_store.rglob('*') if p.is_file()} == before_store
    review.refresh_button.click()
    assert not panel.warning_drafts()
    qtbot.waitUntil(lambda: panel.model.rowCount() > 0)
    assert not panel.warning_drafts()
    review.set_target(workspace, 2)
    assert not panel.warning_drafts()
