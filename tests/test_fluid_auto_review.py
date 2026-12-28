"""Studio automatic receipt discovery is read-only, not acceptance (#268)."""
import gzip
import json
from pathlib import Path
import threading

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from arsnt_studio import backend, fluid_auto_review as auto, fluid_preflight as fp
from arsnt_studio.fluid_review_workspace import FluidReviewWorkspace, _load_review

pytestmark = pytest.mark.core_async


@pytest.fixture
def captured():
    fixture = Path(__file__).parent / 'fixtures/fluid-preflight-v1-synthetic.json.gz'
    return json.loads(gzip.decompress(fixture.read_bytes()))


@pytest.fixture
def envelope(captured):
    # The existing Core-produced six-scope inventory and historical receipt,
    # wrapped in the new discovery envelope. Transport stand-in, not live Core.
    return dict(schema=auto.SCHEMA, version_id=captured['summary']['inventory']['version_id'],
                state='captured', summary=captured['summary'], receipt=captured['historical'],
                engineering_acceptance='not_evaluated')


def declaration():
    return dict(args=auto.ARGS, json=sorted(auto.FIELDS), dataset_schema=auto.SCHEMA)


def test_discovered_inventory_and_receipt(envelope):
    assert auto.parse_capture(json.dumps(envelope), 0, envelope['version_id']) == envelope


@pytest.mark.parametrize('problem', ['version', 'digest', 'scope', 'receipt', 'file', 'source', 'acceptance',
                                     'state', 'receipt_acceptance', 'schema', 'boolean'])
def test_malformed_automatic_evidence_refused(envelope, problem):
    target = envelope['version_id']
    if problem == 'version':
        envelope['version_id'] += 1
    elif problem == 'digest':
        envelope['summary']['inventory_sha256'] = '0' * 64
    elif problem == 'scope':
        envelope['summary']['inventory']['scopes'].pop()
        envelope['summary']['inventory_sha256'] = fp._digest(fp._canonical(envelope['summary']['inventory']))
        envelope['receipt']['inventory_sha256'] = envelope['summary']['inventory_sha256']
    elif problem == 'receipt':
        envelope['receipt']['review_id'] = 'different'
    elif problem == 'file':
        envelope['receipt']['file_sha256'] = 'not a digest'
    elif problem == 'source':
        envelope['receipt']['source_check'] = 'matched_at_capture'
    elif problem == 'acceptance':
        envelope['engineering_acceptance'] = 'accepted'
    elif problem == 'state':
        envelope['state'] = 'stale'
    elif problem == 'receipt_acceptance':
        envelope['receipt']['acceptance_enabled'] = True
    elif problem == 'schema':
        envelope['schema'] = dict(auto.SCHEMA, version=2)
    else:
        envelope['version_id'] = True
    with pytest.raises(ValueError):
        auto.parse_capture(json.dumps(envelope), 0, target)


@pytest.mark.parametrize('state', auto.EMPTY_STATES)
def test_unavailable_states_have_no_receipt(envelope, state):
    response = dict(envelope, state=state, summary=None, receipt=None)
    assert auto.parse_capture(json.dumps(response), 0, response['version_id']) == response


def test_old_core_does_not_invoke_undeclared_command(monkeypatch, workspace):
    reader = backend.StudyReader(workspace)
    reader.contract = {'commands': {}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: 'arsnt')
    monkeypatch.setattr(reader, '_fluid_draft_operation', lambda *_: pytest.fail('Undeclared command'))
    with pytest.raises(ValueError, match='does not declare'):
        reader.read_fluid_auto_review(1)


def test_discovery_and_readiness_only_use_read_commands(monkeypatch, workspace, captured, envelope):
    reader = backend.StudyReader(workspace)
    reader.contract = {'commands': {auto.COMMAND: declaration(), **captured['commands']}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: 'arsnt')
    commands = []

    def call(executable, args, *, request=None):
        commands.append(args)
        if args[:2] == ['fluid', 'auto-review']:
            assert request is None
            return json.dumps(envelope), 0
        assert args == ['fluid', 'review-preflight', '--request-stdin', '--json']
        assert json.loads(request)['review_id'] == envelope['receipt']['review_id']
        assert json.loads(request)['intents'] == []
        return json.dumps(captured['no_intents']), 0

    monkeypatch.setattr(reader, '_fluid_draft_operation', call)
    version_id = envelope['version_id']
    found = reader.read_fluid_auto_review(version_id)
    assert reader.check_fluid_auto_preflight(found['summary'], found['receipt'], ()) == captured['no_intents']
    assert commands == [['fluid', 'auto-review', str(version_id), '--json'],
                        ['fluid', 'review-preflight', '--request-stdin', '--json']]


@pytest.mark.parametrize('state', (*auto.EMPTY_STATES, 'unsupported', 'refused'))
def test_fallback_is_live_and_no_receipt(monkeypatch, workspace, envelope, state):
    reader = backend.StudyReader(workspace)
    def discover(_):
        if state in ('unsupported', 'refused'):
            raise ValueError(state)
        return dict(envelope, state=state, summary=None, receipt=None)
    monkeypatch.setattr(reader, 'read_fluid_auto_review', discover)
    summary = envelope['summary']
    calls = []
    monkeypatch.setattr(reader, 'read_fluid_review_summary', lambda *args: calls.append(args) or summary)
    target = envelope['version_id']
    assert _load_review(reader, target, 'new-live-id')[:2] == (summary, None)
    assert calls == [(target, 'new-live-id')]


def test_native_reuses_receipt_and_refusal_does_not_register(qtbot, workspace, monkeypatch, envelope):
    review = FluidReviewWorkspace()
    qtbot.addWidget(review)
    calls = []
    main = threading.get_ident()
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_auto_review', lambda *_: envelope)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary',
                        lambda *_: pytest.fail('Unexpected live review'))
    monkeypatch.setattr(backend.StudyReader, 'check_fluid_review_preflight',
                        lambda *_: pytest.fail('Unexpected registration'))

    def refuse(reader, summary, receipt, drafts):
        assert threading.get_ident() != main
        calls.append((summary, receipt, drafts))
        raise ValueError('automatic submission changed')

    monkeypatch.setattr(backend.StudyReader, 'check_fluid_auto_preflight', refuse)
    review.set_target(workspace, envelope['version_id'])
    review.activate()
    qtbot.waitUntil(review.readiness_button.isEnabled)
    assert 'Automatic draft QC evidence captured' in review.review_note.text()
    assert 'Engineering acceptance not evaluated' in review.review_note.text()
    assert not calls
    review.readiness_button.click()
    qtbot.waitUntil(lambda: 'automatic submission changed' in review.readiness_status.text())
    assert calls == [(envelope['summary'], envelope['receipt'], ())]
    assert not review.readiness_button.isEnabled()
    assert review.readiness_details.isHidden()
    review.clear()
    assert not review.review_note.text() and review._auto_receipt is None


def test_late_discovery_does_not_cross_target(qtbot, workspace, monkeypatch, envelope):
    review = FluidReviewWorkspace()
    qtbot.addWidget(review)
    started, release = threading.Event(), threading.Event()
    target = envelope['version_id']

    def discover(reader, version):
        if version == target:
            started.set()
            assert release.wait(5)
            return envelope
        raise ValueError('no current evidence')

    monkeypatch.setattr(backend.StudyReader, 'read_fluid_auto_review', discover)
    def no_live(*_):
        raise ValueError('new target unavailable')
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary', no_live)
    try:
        review.set_target(workspace, target)
        review.activate()
        qtbot.waitUntil(started.is_set)
        review.set_target(workspace, target + 1)
        review.activate()
        qtbot.waitUntil(lambda: 'new target unavailable' in review.panel.context.text())
        release.set()
        assert QThreadPool.globalInstance().waitForDone(5000)
        QApplication.processEvents()
        assert review._auto_receipt is None
        assert review.panel.model.rowCount() == 0
        assert 'new target unavailable' in review.panel.context.text()
    finally:
        release.set()
        assert QThreadPool.globalInstance().waitForDone(5000)
        QApplication.processEvents()


def test_native_displays_exact_auto_preflight(qtbot, workspace, monkeypatch, captured, envelope):
    review = FluidReviewWorkspace()
    qtbot.addWidget(review)
    before = workspace.database.read_bytes()
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_auto_review', lambda *_: envelope)
    monkeypatch.setattr(backend.StudyReader, 'check_fluid_review_preflight',
                        lambda *_: pytest.fail('Unexpected registration'))

    def check(reader, summary, receipt, drafts):
        assert receipt is envelope['receipt'] and summary is envelope['summary']
        assert drafts == ()
        return captured['no_intents']

    monkeypatch.setattr(backend.StudyReader, 'check_fluid_auto_preflight', check)
    review.set_target(workspace, envelope['version_id'])
    review.activate()
    qtbot.waitUntil(review.readiness_button.isEnabled)
    review.readiness_button.click()
    qtbot.waitUntil(lambda: not review.readiness_details.isHidden())
    assert 'Engineering acceptance not evaluated' in review.readiness_status.text()
    assert f"Draft evidence receipt: file #{envelope['receipt']['file_id']}" in review.readiness_details.toPlainText()
    assert workspace.database.read_bytes() == before
