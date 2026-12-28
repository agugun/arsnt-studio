"""Contextual diagnostic lifecycle; the actual Core transport is tested in #259."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import threading

import pytest

from arsnt_studio import backend, fluid_preflight as fp
from arsnt_studio.fluid_review_workspace import FluidReviewWorkspace
from tests.test_fluid_review_adapter import capture  # noqa: F401
from tests.test_fluid_review_workspace import _drain, _evidence, _summary


@pytest.fixture
def preflight_capture():
    return json.loads(gzip.decompress(
        (Path(__file__).parent / 'fixtures/fluid-preflight-v1-synthetic.json.gz').read_bytes()))


def result_for(summary, drafts, payload):
    """Presentation stand-in: adapt the captured Core envelope to the review ID
    and explicitly selected drafts; parser is independently exercised in #259."""
    _, batch = fp.prepare_request(summary, drafts)
    result = deepcopy(payload['response'])
    result.update({k: batch[k] for k in ('version_id', 'review_id', 'revision_sha256', 'inventory_sha256')})
    result['blockers'] = fp._expected_blockers(summary, batch, result['legacy'])
    result['bound_intents'] = [
        {**{k: v for k, v in w.items() if k != 'intent'},
         'scope': w['intent']['scope'], 'finding_sha256': w['intent']['finding_sha256']}
        for w in batch['warnings']]
    result['intent_batch_sha256'] = fp._digest(fp._canonical(
        {'domain': 'arsnt.fluid.warning_intents', 'schema': 1, 'record': batch}))
    return fp.parse_preflight(json.dumps(result), 0, summary, payload['receipt'], batch)


@pytest.fixture
def review(qtbot, workspace, monkeypatch, capture):
    w = FluidReviewWorkspace()
    qtbot.addWidget(w)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_summary',
                        lambda _, version, rid: _summary(capture, version, rid))
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence',
                        lambda _, summary, scope: _evidence(capture, summary, scope))
    w.set_target(workspace, 1)
    return w


def load(qtbot, review):
    review.activate()
    qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
    assert review.readiness_button.isEnabled()


def edit_warning(qtbot, review, text='Engineering draft μo'):
    panel = review.panel
    panel.outcome_filter.setCurrentIndex(panel.outcome_filter.findData('material_warning'))
    panel.table.selectRow(0)
    panel.inspect.click()
    qtbot.waitUntil(panel.justification.isEnabled)
    panel.justification.setPlainText(text)
    assert not review.readiness_button.isEnabled()
    assert panel.save_draft.isEnabled()


def test_explicit_only_and_saved_drafts(qtbot, review, workspace, monkeypatch, preflight_capture):
    calls = []
    main = threading.get_ident()

    def check(reader, summary, drafts):
        assert threading.get_ident() != main
        assert reader.connection == workspace
        calls.append((summary, drafts))
        return result_for(summary, drafts, preflight_capture)

    monkeypatch.setattr(backend.StudyReader, 'check_fluid_review_preflight', check)
    before_db = workspace.database.read_bytes()
    before_store = {p: p.read_bytes() for p in workspace.file_store.rglob('*') if p.is_file()}
    assert not review.readiness_button.isEnabled()
    load(qtbot, review)
    assert not calls and review.readiness_details.isHidden()
    review.readiness_button.click()
    qtbot.waitUntil(lambda: not review.readiness_details.isHidden())
    assert len(calls) == 1 and calls[0][1] == ()
    assert 'Engineering acceptance not evaluated' in review.readiness_status.text()
    details = review.readiness_details.toPlainText()
    assert 'Legacy review guard: blocked (not_qc_ready)' in details
    assert 'Mandatory check failed' in details
    assert 'Material warning remains unacknowledged' in details
    assert 'Draft evidence receipt: file #' in details
    assert 'Human engineering authorization required' in details
    assert 'Approved engineering policy not available' in details
    assert 'saved draft supplied' not in details

    # Ordinary browsing is not a write and does not invalidate the same result.
    review.panel.outcome_filter.setCurrentIndex(review.panel.outcome_filter.findData('all'))
    assert not review.readiness_details.isHidden() and len(calls) == 1
    edit_warning(qtbot, review)
    assert review.readiness_details.isHidden() and len(calls) == 1
    review.panel.save_draft.click()
    assert review.readiness_button.isEnabled()
    assert len(calls) == 1
    review.readiness_button.click()
    qtbot.waitUntil(lambda: not review.readiness_details.isHidden())
    assert len(calls) == 2
    assert calls[1][0] is review._summary
    assert calls[1][1] == review.panel.warning_drafts()
    assert calls[1][1][0].justification == 'Engineering draft μo'
    details = review.readiness_details.toPlainText()
    assert 'saved draft supplied; not acknowledged' in details
    assert 'Engineering draft μo' not in details
    assert 'Mandatory check failed' in details
    assert workspace.database.read_bytes() == before_db
    assert {p: p.read_bytes() for p in workspace.file_store.rglob('*') if p.is_file()} == before_store
    review.panel.remove_draft.click()
    assert review.readiness_details.isHidden() and review.readiness_button.isEnabled()


@pytest.mark.parametrize('change', ['refresh', 'target', 'clear', 'edit', 'evidence_refusal', 'workspace_repoint'])
def test_superseded_result_cannot_be_displayed(qtbot, review, monkeypatch, workspace, preflight_capture, change):
    started, release = threading.Event(), threading.Event()
    calls = []

    def check(reader, summary, drafts):
        calls.append((summary, drafts))
        started.set()
        assert release.wait(5)
        return result_for(summary, drafts, preflight_capture)

    monkeypatch.setattr(backend.StudyReader, 'check_fluid_review_preflight', check)
    try:
        load(qtbot, review)
        edit_warning(qtbot, review)
        review.panel.save_draft.click()
        review.readiness_button.click()
        qtbot.waitUntil(started.is_set)
        assert not review.readiness_button.isEnabled()
        review.check_readiness()
        assert len(calls) == 1
        if change == 'refresh':
            review.refresh_button.click()
            qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
        elif change == 'target':
            review.set_target(workspace, 1)
            review.activate()
            qtbot.waitUntil(lambda: review.panel.model.rowCount() > 0)
        elif change == 'clear':
            review.clear()
        elif change == 'edit':
            review.panel.justification.setPlainText('Revised text')
            review.panel.save_draft.click()
        elif change == 'evidence_refusal':
            def refuse(*_):
                raise ValueError('inventory changed')
            monkeypatch.setattr(backend.StudyReader, 'read_fluid_review_evidence', refuse)
            review.panel.inspect.click()
            qtbot.waitUntil(lambda: 'inventory changed' in review.panel.evidence.toPlainText())
            assert not review.panel.warning_drafts()
        else:
            workspace.config.write_text(workspace.config.read_text().replace(str(workspace.database), '/missing.db'))
        assert not review.readiness_button.isEnabled()
        release.set()
        _drain()
        assert review.readiness_details.isHidden()
        assert 'unresolved Core blockers' not in review.readiness_status.text()
        assert len(calls) == 1
        if change in ('refresh', 'target', 'edit'):
            assert review.readiness_button.isEnabled()
        else:
            assert not review.readiness_button.isEnabled()
    finally:
        release.set()
        _drain()


@pytest.mark.parametrize('message', ['Core does not declare fluid review-preflight',
                                     'Draft evidence registered; preflight unavailable. Core refused.'])
def test_refusal_preserves_review_and_requires_refresh(qtbot, review, monkeypatch, message):
    def refuse(*_):
        raise ValueError(message)
    monkeypatch.setattr(backend.StudyReader, 'check_fluid_review_preflight', refuse)
    load(qtbot, review)
    edit_warning(qtbot, review)
    review.panel.save_draft.click()
    drafts = review.panel.warning_drafts()
    review.readiness_button.click()
    qtbot.waitUntil(lambda: 'Readiness unavailable' in review.readiness_status.text())
    assert message in review.readiness_status.text()
    assert review.readiness_details.isHidden() and not review.readiness_button.isEnabled()
    assert review.panel.warning_drafts() == drafts
    assert review.panel.model.rowCount() > 0
    review.panel.inspect.click()
    qtbot.waitUntil(review.panel.justification.isEnabled)
    assert message in review.readiness_status.text()
    review.panel.remove_draft.click()
    assert message in review.readiness_status.text()
    assert not review.readiness_button.isEnabled()
    review.refresh_button.click()
    qtbot.waitUntil(review.readiness_button.isEnabled)
    assert review.readiness_status.isHidden()
    assert not review.panel.warning_drafts()


def test_unsaved_edit_must_be_saved_or_discarded(qtbot, review):
    load(qtbot, review)
    edit_warning(qtbot, review)
    assert not review.readiness_button.isEnabled()
    review.panel.table.selectRow(1)
    assert review.readiness_button.isEnabled() and not review.panel.warning_drafts()
