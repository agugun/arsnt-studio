"""#326: contextual review routes reuse a human decision, not an implicit approval."""
import sqlite3

import pytest
from PySide6.QtWidgets import QLineEdit

from arsnt_studio import review_decision as rd
from arsnt_studio import warning_justifications as wj
from arsnt_studio.fluid_view import FluidStoredView
from arsnt_studio.init_view import NativeInitQCView
from tests.test_review_decision import window  # noqa: F401
from tests.test_justify_and_joint_approval import (
    A, FOUND, button, contract_of, in_dialog, pair, readiness_gives,
)

VIEW = 'a' * 64


def loaded_fluid(window, monkeypatch):
    window.tabs.setCurrentWidget(window.workbench_page)
    window.reader.contract = contract_of(window.ws)
    window._remember_stored_review('fluid', 102)
    assert window._stored_review_context is not None
    ident = ('fluid', window.connection, 102, VIEW)
    monkeypatch.setattr(window.workbench_page, 'stored_decision_identity', lambda: ident)
    monkeypatch.setattr(window, '_recheck_decision', lambda *_: None)
    return ident


def test_fluid_view_identity_requires_successful_current_load(qtbot, workspace):
    v = FluidStoredView()
    qtbot.addWidget(v)
    v._target = (workspace, 102)
    assert v.decision_identity() is None
    v._dataset = {'revision': {'id': 102, 'status': 'qc_ready'},
                  'stored_source_fingerprint': {'sha256': VIEW}}
    v._loading = True
    assert v.decision_identity() is None
    v._loading = False
    assert v.decision_identity() == (workspace, 102, VIEW)
    v._dataset['revision']['status'] = 'approved'
    assert v.decision_identity() is None
    v.invalidate()
    assert v.decision_identity() is None


def test_init_identity_requires_current_matching_view(qtbot, workspace):
    v = NativeInitQCView()
    qtbot.addWidget(v)
    v.target = (workspace, 7)
    v._dataset = {'deck': {'id': 7},
                  'init_view': {'status': 'available', 'current': True, 'view_sha256': VIEW},
                  'acceptance_gate': {'view_current': True, 'view_sha256': VIEW}}
    assert v.decision_identity() == (workspace, 7, VIEW)
    v._dataset['acceptance_gate']['view_sha256'] = 'b' * 64
    assert v.decision_identity() is None
    v._dataset['acceptance_gate']['view_sha256'] = VIEW
    v._dataset['init_view']['current'] = False
    assert v.decision_identity() is None
    v.invalidate()
    assert v.decision_identity() is None


@pytest.mark.parametrize('change', ['no-data', 'other-target', 'different-source', 'new-submission',
                                    'older-core', 'another-study', 'stale', 'other-page'])
def test_context_refuses_moved_or_unbound_evidence(window, monkeypatch, change):
    ident = loaded_fluid(window, monkeypatch)
    context = window._stored_review_context
    assert window._stored_review_problem(context, False, ident) is None
    if change == 'no-data':
        monkeypatch.setattr(window.workbench_page, 'stored_decision_identity', lambda: None)
    elif change == 'other-target':
        monkeypatch.setattr(window.workbench_page, 'stored_decision_identity',
                            lambda: ('fluid', window.connection, 101, VIEW))
    elif change == 'different-source':
        monkeypatch.setattr(window.workbench_page, 'stored_decision_identity',
                            lambda: ('fluid', window.connection, 102, 'b' * 64))
    elif change == 'new-submission':
        row = next(m for m in window.current['reviews']['model_versions'] if m['kind'] == 'fluid'
                   and m['version_id'] == 102)
        row['qc_ready_at'] = '2026-12-15 10:30:00'
    elif change == 'older-core':
        window.reader.contract['commands']['review approve']['args'] = '<kind> <id>'
    elif change == 'another-study':
        window.current['study']['id'] += 1000
    elif change == 'stale':
        window.board_fresh = False
    elif change == 'other-page':
        window.tabs.setCurrentWidget(window.reviews_page)
    assert window._stored_review_problem(context, False, ident)
    monkeypatch.setattr(window, 'open_decision_dialog',
                        lambda **kw: pytest.fail('A stale or unbound decision opened'))
    # A changed source while the modal is open is checked against its captured identity.
    if change != 'different-source':
        window.open_stored_decision(False)


def test_contextual_dialog_keeps_exact_target_and_justification(window, monkeypatch):
    loaded_fluid(window, monkeypatch)
    readiness_gives(window, monkeypatch, FOUND)
    calls = []
    def record(*args, **kw):
        calls.append((args, kw))
        return True
    monkeypatch.setattr(window, 'execute_review_decision', record)
    def act(dialog):
        assert 'fluid SPE1_Oil' in dialog.windowTitle()
        assert not button(dialog, 'Copy').isVisible()
        confirm = next(e for e in dialog.findChildren(QLineEdit) if 'to confirm' in e.placeholderText())
        confirm.setText('approve')
        assert not button(dialog, 'Confirm').isEnabled()
        dialog.findChild(wj.JustificationForm).fields[A].setText('Engineering explanation')
        assert button(dialog, 'Confirm').isEnabled()
        button(dialog, 'Confirm').click()
    in_dialog(act)
    window.open_stored_decision(False)
    assert window.tabs.currentWidget() is window.workbench_page
    assert calls[0][0] == (rd.MODEL, 'fluid', 102, 'approve')
    assert rd.shown(calls[0][1]['before']) == {'qc_report': 1, 'submitted': '2026-12-15 10:00:00.000000'}
    assert calls[0][1]['justifications'] == {A: 'Engineering explanation'}


def test_contextual_cancel_records_nothing(window, monkeypatch):
    def snapshot():
        with sqlite3.connect(window.ws.database) as con:
            return tuple(con.iterdump())
    before = snapshot()
    loaded_fluid(window, monkeypatch)
    readiness_gives(window, monkeypatch, FOUND)
    monkeypatch.setattr(window, 'execute_review_decision', lambda *a, **k: pytest.fail('cancel recorded'))
    in_dialog(lambda dialog: dialog.reject())
    window.open_stored_decision(False)
    assert snapshot() == before


def test_readiness_joint_entry_reuses_dialog_and_requires_binding(window, monkeypatch):
    pair(window)
    window.tabs.setCurrentWidget(window.readiness_page)
    window.reader.contract = contract_of(window.ws)
    window.update_review_actions()
    assert window.readiness_page.joint_review_btn.isEnabled()
    calls = []
    monkeypatch.setattr(window, 'open_joint_approval', lambda **kw: calls.append(kw))
    window.readiness_page.joint_review_btn.click()
    assert calls == [{'from_readiness': True}]
    window.reader.contract = contract_of(window.ws, joint=False)
    window.update_review_actions()
    assert not window.readiness_page.joint_review_btn.isEnabled()


def test_init_context_is_bound_to_displayed_digest(window, monkeypatch):
    window.tabs.setCurrentWidget(window.workbench_page)
    window.reader.contract = contract_of(window.ws)
    deck = next(r for r in window.pending_review_rows if r['review'] == rd.DECK)
    ident = deck['core_id']
    window._remember_stored_review('deck', ident)
    context = window._stored_review_context
    assert context is not None
    digest = rd.shown(context[3])['view_sha256']
    monkeypatch.setattr(window.workbench_page, 'stored_decision_identity',
                        lambda: ('deck', window.connection, ident, 'different'))
    assert 'digest' in window._stored_review_problem(context, False)
    monkeypatch.setattr(window.workbench_page, 'stored_decision_identity',
                        lambda: ('deck', window.connection, ident, digest))
    assert window._stored_review_problem(context, False) is None
    calls = []
    monkeypatch.setattr(window, '_recheck_decision', lambda *_: None)
    monkeypatch.setattr(window, 'open_decision_dialog', lambda **kw: calls.append(kw))
    window.open_stored_decision(False)
    assert calls[0]['pending']['core_id'] == ident
    assert rd.shown(calls[0]['before']) == {'view_sha256': digest}
    assert calls[0]['context_check']() is None
