"""Native lifecycle status and explicit exact-submission retry (#276)."""
from copy import deepcopy
import json
import threading

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from arsnt_studio import backend, fluid_auto_review as auto
from arsnt_studio.fluid_review_workspace import FluidReviewWorkspace, _load_review
from tests.test_fluid_auto_review import captured, envelope  # noqa: F401
from tests.test_fluid_contextual_preflight import edit_warning
from tests.test_fluid_review_adapter import capture  # noqa: F401
from tests.test_fluid_review_workspace import _summary, _evidence

pytestmark = pytest.mark.core_async


@pytest.fixture
def status(envelope):
    return dict(schema=auto.STATUS_SCHEMA, version_id=envelope['version_id'], state='failed',
                report_file_id=19, submitted_at='2026-12-28 13:00:00.123456',
                review_id=envelope['receipt']['review_id'], receipt=None, retry_allowed=True,
                engineering_acceptance='not_evaluated')


def retry_result(status, envelope):
    return dict(schema=auto.RETRY_SCHEMA, version_id=status['version_id'], state='captured',
                report_file_id=status['report_file_id'], submitted_at=status['submitted_at'],
                receipt=envelope['receipt'], engineering_acceptance='not_evaluated')


def declaration(retry=False):
    return dict(args=auto.RETRY_ARGS if retry else auto.ARGS,
                json=sorted(auto.RETRY_FIELDS if retry else auto.STATUS_FIELDS),
                dataset_schema=auto.RETRY_SCHEMA if retry else auto.STATUS_SCHEMA)


@pytest.mark.parametrize('state', auto.RETRY_STATES)
def test_status_and_retry_preserve_exact_identity(status, state, envelope):
    status['state'] = state
    parsed = auto.parse_status(json.dumps(status), 0, status['version_id'])
    assert auto.retry_args(parsed) == ['fluid', 'retry-auto-qc', str(status['version_id']),
                                      '--report-id', '19', '--submitted-at', status['submitted_at'], '--json']
    result = retry_result(status, envelope)
    assert auto.parse_retry(json.dumps(result), 0, parsed) == result


@pytest.mark.parametrize('problem', ['version', 'schema', 'report', 'timestamp', 'permission', 'acceptance',
                                     'receipt', 'state', 'id', 'boolean_report'])
def test_status_refuses_malformed_or_wrong_identity(status, problem, envelope):
    target = status['version_id']
    if problem == 'version':
        status['version_id'] += 1
    elif problem == 'schema':
        status['schema'] = dict(auto.STATUS_SCHEMA, version=True)
    elif problem == 'report':
        status['report_file_id'] = 0
    elif problem == 'timestamp':
        status['submitted_at'] = '--json'
    elif problem == 'permission':
        status['retry_allowed'] = 1
    elif problem == 'acceptance':
        status['engineering_acceptance'] = 'accepted'
    elif problem == 'receipt':
        status['receipt'] = envelope['receipt']
    elif problem == 'state':
        status['state'] = 'stale'
    elif problem == 'id':
        status['review_id'] = ''
    else:
        status['report_file_id'] = True
    with pytest.raises(ValueError):
        auto.parse_status(json.dumps(status), 0, target)


@pytest.mark.parametrize('problem', ['report', 'timestamp', 'review', 'receipt_digest', 'acceptance', 'exit'])
def test_retry_refuses_other_submission_or_invalid_receipt(status, envelope, problem):
    result = retry_result(status, envelope)
    code = 0
    if problem == 'report':
        result['report_file_id'] += 1
    elif problem == 'timestamp':
        result['submitted_at'] = '2026-12-28 13:00:00'
    elif problem == 'review':
        result['receipt']['review_id'] = 'different'
    elif problem == 'receipt_digest':
        result['receipt']['inventory_sha256'] = 'bad'
    elif problem == 'acceptance':
        result['receipt']['acceptance_enabled'] = True
    else:
        code = 1
    with pytest.raises(ValueError):
        auto.parse_retry(json.dumps(result), code, status)


def test_status_without_retry_capability_never_invokes_write(workspace, monkeypatch, status):
    reader = backend.StudyReader(workspace)
    reader.contract = {'commands': {auto.STATUS_COMMAND: declaration()}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: 'arsnt')
    calls = []
    monkeypatch.setattr(reader, '_fluid_draft_operation',
                        lambda exe, args: (calls.append(args) or json.dumps(status), 0))
    assert reader.read_fluid_auto_qc_status(status['version_id']) == (status, False)
    with pytest.raises(ValueError, match='does not declare'):
        reader.retry_fluid_auto_qc(status)
    assert calls == [['fluid', 'auto-qc-status', str(status['version_id']), '--json']]


def test_adapter_uses_declared_exact_retry(workspace, monkeypatch, status, envelope):
    reader = backend.StudyReader(workspace)
    reader.contract = {'commands': {auto.STATUS_COMMAND: declaration(), auto.RETRY_COMMAND: declaration(True)}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: 'arsnt')
    response = retry_result(status, envelope)
    calls = []

    def call(executable, args):
        calls.append(args)
        return json.dumps(status if args[1] == 'auto-qc-status' else response), 0

    monkeypatch.setattr(reader, '_fluid_draft_operation', call)
    observation, supported = reader.read_fluid_auto_qc_status(status['version_id'])
    assert supported
    assert reader.retry_fluid_auto_qc(observation) == response
    assert calls == [['fluid', 'auto-qc-status', str(status['version_id']), '--json'], auto.retry_args(status)]


@pytest.mark.parametrize('state,allowed', [('pending', True), ('failed', True), ('not_registered', True),
                                          ('stale', False), ('not_registered', False)])
def test_lifecycle_fallback_and_visibility(workspace, monkeypatch, status, envelope, state, allowed):
    reader = backend.StudyReader(workspace)
    status.update(state=state, retry_allowed=allowed)
    monkeypatch.setattr(reader, 'read_fluid_auto_review',
                        lambda *_: dict(envelope, state='not_registered', summary=None, receipt=None))
    monkeypatch.setattr(reader, 'read_fluid_auto_qc_status', lambda *_: (status, True))
    monkeypatch.setattr(reader, 'read_fluid_review_summary', lambda *_: envelope['summary'])
    summary, receipt, note, target = _load_review(reader, status['version_id'], 'live')
    assert summary is envelope['summary'] and receipt is None
    assert target == (status if allowed else None)
    assert 'live draft findings' in note


def test_capture_between_status_and_discovery_must_match(workspace, monkeypatch, status, envelope):
    reader = backend.StudyReader(workspace)
    status.update(state='captured', receipt=deepcopy(envelope['receipt']), retry_allowed=False)
    missing = dict(envelope, state='not_registered', summary=None, receipt=None)
    # Same opaque ID but different receipt digest must not be combined.
    status['receipt']['file_sha256'] = '0' * 64
    replies = iter([missing, envelope])
    monkeypatch.setattr(reader, 'read_fluid_auto_review', lambda *_: next(replies))
    monkeypatch.setattr(reader, 'read_fluid_auto_qc_status', lambda *_: (status, True))
    monkeypatch.setattr(reader, 'read_fluid_review_summary', lambda *_: envelope['summary'])
    summary, receipt, note, target = _load_review(reader, status['version_id'], 'live')
    assert receipt is None and target is None and 'changed during the read' in note


@pytest.fixture
def review(qtbot, workspace, monkeypatch, status, envelope, capture):
    w = FluidReviewWorkspace()
    qtbot.addWidget(w)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_auto_review',
                        lambda *_: dict(envelope, state='not_registered', summary=None, receipt=None))
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_auto_qc_status', lambda *_: (status, True))
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary',
                        lambda _, version, rid: _summary(capture, version, rid))
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence',
                        lambda _, summary, scope: _evidence(capture, summary, scope))
    w.set_target(workspace, status['version_id'])
    return w


def test_explicit_retry_refreshes_and_never_registers(qtbot, workspace, monkeypatch, review, status, envelope):
    calls = []
    main = threading.get_ident()
    before = workspace.database.read_bytes()
    monkeypatch.setattr(backend.StudyReader, 'check_fluid_review_preflight',
                        lambda *_: pytest.fail('Unexpected explicit registration'))

    def retry(reader, observed):
        assert threading.get_ident() != main and observed is status
        calls.append(observed)
        monkeypatch.setattr(backend.StudyReader, 'read_fluid_auto_review', lambda *_: envelope)
        return retry_result(status, envelope)

    monkeypatch.setattr(backend.StudyReader, 'retry_fluid_auto_qc', retry)
    review.activate()
    qtbot.waitUntil(review.retry_button.isEnabled)
    assert 'capture failed' in review.review_note.text() and not calls
    review.retry_button.click()
    review.retry_automatic_qc()
    qtbot.waitUntil(lambda: review._auto_receipt == envelope['receipt'])
    assert len(calls) == 1 and review.retry_button.isHidden()
    assert 'Engineering acceptance not evaluated' in review.review_note.text()
    assert workspace.database.read_bytes() == before


def test_retry_refusal_requires_refresh_and_no_automatic_repeat(qtbot, monkeypatch, review, status):
    calls = []

    def refuse(reader, observed):
        calls.append(observed)
        raise ValueError('submission changed')

    monkeypatch.setattr(backend.StudyReader, 'retry_fluid_auto_qc', refuse)
    review.activate()
    qtbot.waitUntil(review.retry_button.isEnabled)
    review.retry_button.click()
    qtbot.waitUntil(lambda: 'submission changed' in review.review_note.text())
    assert not review.retry_button.isEnabled() and not review.readiness_button.isEnabled()
    assert calls == [status]
    review.refresh_button.click()
    qtbot.waitUntil(review.retry_button.isEnabled)
    assert calls == [status]


def test_retry_never_discards_warning_drafts(qtbot, review):
    review.activate()
    qtbot.waitUntil(review.retry_button.isEnabled)
    edit_warning(qtbot, review)
    assert not review.retry_button.isEnabled()
    review.panel.save_draft.click()
    assert review.panel.warning_drafts() and not review.retry_button.isEnabled()
    review.panel.remove_draft.click()
    assert review.retry_button.isEnabled()


def test_retry_available_when_live_review_cannot_load(qtbot, monkeypatch, review):
    def refuse(*_):
        raise ValueError('cannot read current findings')
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary', refuse)
    review.activate()
    qtbot.waitUntil(review.retry_button.isEnabled)
    assert review._summary is None and 'cannot read current findings' in review.review_note.text()
    assert not review.readiness_button.isEnabled()


@pytest.mark.parametrize('change', ['target', 'refresh', 'clear', 'workspace'])
def test_retry_late_result_cannot_cross_target(qtbot, monkeypatch, review, status, envelope, workspace, change):
    started, release = threading.Event(), threading.Event()
    calls = []

    def retry(reader, observed):
        calls.append(observed)
        started.set()
        assert release.wait(5)
        return retry_result(status, envelope)

    monkeypatch.setattr(backend.StudyReader, 'retry_fluid_auto_qc', retry)
    try:
        review.activate()
        qtbot.waitUntil(review.retry_button.isEnabled)
        review.retry_button.click()
        qtbot.waitUntil(started.is_set)
        assert not review.retry_button.isEnabled() and not review.readiness_button.isEnabled()
        if change == 'clear':
            review.clear()
        elif change == 'refresh':
            review.refresh()
            qtbot.waitUntil(review.refresh_button.isEnabled)
        elif change == 'workspace':
            workspace.config.write_text(workspace.config.read_text().replace(str(workspace.database), '/missing.db'))
        else:
            review.set_target(workspace, status['version_id'] + 1)
        release.set()
        assert QThreadPool.globalInstance().waitForDone(5000)
        QApplication.processEvents()
        assert review._auto_receipt is None and len(calls) == 1
        if change == 'refresh':
            assert review.retry_button.isEnabled()
        else:
            assert not review.retry_button.isEnabled()
    finally:
        release.set()
        assert QThreadPool.globalInstance().waitForDone(5000)
        QApplication.processEvents()


def test_not_submitted_has_no_identity_or_retry(status):
    status.update(state='not_submitted', report_file_id=None, submitted_at=None, review_id=None,
                  receipt=None, retry_allowed=False)
    assert auto.parse_status(json.dumps(status), 0, status['version_id']) == status
    with pytest.raises(ValueError):
        auto.retry_args(status)


def test_matching_capture_between_reads_is_displayed(workspace, monkeypatch, status, envelope):
    reader = backend.StudyReader(workspace)
    status.update(state='captured', receipt=deepcopy(envelope['receipt']), retry_allowed=False)
    replies = iter([dict(envelope, state='not_registered', summary=None, receipt=None), envelope])
    monkeypatch.setattr(reader, 'read_fluid_auto_review', lambda *_: next(replies))
    monkeypatch.setattr(reader, 'read_fluid_auto_qc_status', lambda *_: (status, True))
    monkeypatch.setattr(reader, 'read_fluid_review_summary', lambda *_: pytest.fail('Unexpected live review'))
    summary, receipt, note, target = _load_review(reader, status['version_id'], 'live')
    assert receipt == envelope['receipt'] and summary is envelope['summary']
    assert target is None and 'Engineering acceptance not evaluated' in note


def test_status_refusal_keeps_live_review_and_hides_retry(workspace, monkeypatch, status, envelope):
    reader = backend.StudyReader(workspace)
    monkeypatch.setattr(reader, 'read_fluid_auto_review',
                        lambda *_: dict(envelope, state='not_registered', summary=None, receipt=None))
    def refuse(*_):
        raise ValueError('Unsupported lifecycle contract')
    monkeypatch.setattr(reader, 'read_fluid_auto_qc_status', refuse)
    monkeypatch.setattr(reader, 'read_fluid_review_summary', lambda *_: envelope['summary'])
    summary, receipt, note, target = _load_review(reader, status['version_id'], 'live')
    assert receipt is None and target is None and summary is envelope['summary']
    assert 'lifecycle status unavailable' in note
