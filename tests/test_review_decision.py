"""#32: model review around evidence, blockers and the human decision."""
import json
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from arsnt_studio import review_decision as rd
from arsnt_studio.app import Studio
from arsnt_studio.review_client import ReviewClient, ReviewClientError
from arsnt_studio.workbench import NativeQCWorkbench


# ---------------------------------------------------------------- the rules, no GUI

def board(versions=(), feedback=(), decks=()):
    return {'study': {'id': 1, 'name': 'SPE1'},
            'reviews': {'model_versions': [{'kind': 'fluid', 'model_name': 'Oil', 'has_qc_report': 1, **v}
                                           for v in versions],
                        'feedback': list(feedback), 'pending_decks': list(decks)}}


V2 = {'version_id': 12, 'version': 2, 'status': 'qc_ready'}
TARGET = (rd.MODEL, 'fluid', 12)


def test_an_eligible_version_can_be_approved_or_rejected():
    e = rd.eligibility(board([V2]), TARGET)
    assert (e.approve, e.reject, e.blockers) == (True, True, [])
    assert e.title == 'fluid Oil v2 (version ID 12)' and e.confirm_word == 'approve'


def test_an_open_change_comment_blocks_approval_only_and_is_named():
    snap = board([V2], feedback=[
        {'id': 4, 'model_kind': 'fluid', 'version_id': 12, 'severity': 'change', 'status': 'open', 'comment': 'Psat'},
        {'id': 5, 'model_kind': 'fluid', 'version_id': 12, 'severity': 'question', 'status': 'open', 'comment': 'Bo?'},
        {'id': 6, 'model_kind': 'fluid', 'version_id': 12, 'severity': 'change', 'status': 'addressed', 'comment': 'x'},
        {'id': 7, 'model_kind': 'geo', 'version_id': 12, 'severity': 'change', 'status': 'open', 'comment': 'geo'}])
    e = rd.eligibility(snap, TARGET)
    assert (e.approve, e.reject) == (False, True)
    assert len(e.blockers) == 1 and e.blockers[0].startswith('Open change comment #4: Psat')
    assert e.notes == ['Open question #5: Bo?']


def test_a_newer_reviewed_version_supersedes_but_a_draft_does_not():
    newer = {'version_id': 13, 'version': 3, 'status': 'qc_ready'}
    e = rd.eligibility(board([V2, newer]), TARGET)
    assert (e.approve, e.reject) == (False, True) and 'Superseded by v3 (qc_ready, version ID 13)' in e.blockers[0]
    draft = {'version_id': 13, 'version': 3, 'status': 'draft'}
    e = rd.eligibility(board([V2, draft]), TARGET)
    assert e.approve and e.notes == ['v3 is draft (version ID 13).']
    other_model = {'version_id': 14, 'version': 9, 'status': 'approved', 'model_name': 'Gas'}
    assert rd.eligibility(board([V2, other_model]), TARGET).approve


def test_nothing_to_decide_on_a_decided_missing_or_unreported_version():
    e = rd.eligibility(board([{**V2, 'status': 'approved'}]), TARGET)
    assert not (e.approve or e.reject) and e.blockers == ['v2 is approved: it is not waiting for a decision.']
    e = rd.eligibility(board([]), TARGET)
    assert not (e.approve or e.reject) and 'not a model of this study' in e.blockers[0]
    e = rd.eligibility(board([{**V2, 'has_qc_report': 0, 'qc_report_file_id': None}]), TARGET)
    assert not (e.approve or e.reject) and 'no QC report' in e.blockers[0]   # Core refuses on every path (#69)


def test_stale_or_disconnected_boards_decide_nothing():
    e = rd.eligibility(board([V2]), TARGET, fresh=False, stale_reason='database is locked')
    assert not (e.approve or e.reject) and e.blockers[0] == ('The board is stale (database is locked): refresh '
                                                              'before deciding.')
    e = rd.eligibility(board([V2]), TARGET, connected=False)
    assert not (e.approve or e.reject) and 'not connected' in e.blockers[0]


def test_initial_state_decisions():
    e = rd.eligibility(board(decks=[{'id': 7, 'name': 'SPE1', 'init_view_sha256': 'aa'}]), (rd.DECK, 'deck', 7))
    assert e.approve and e.reject and e.confirm_word == 'accept' and e.title == 'initial state of deck #7 (SPE1)'
    e = rd.eligibility(board(decks=[{'id': 7, 'name': 'SPE1', 'init_view_sha256': None}]), (rd.DECK, 'deck', 7))
    assert not (e.approve or e.reject) and 'arsnt deck init 7' in e.blockers[0]       # Core refuses without it
    e = rd.eligibility(board(), (rd.DECK, 'deck', 7))
    assert not (e.approve or e.reject) and 'no longer waiting' in e.blockers[0]


def test_changed_refuses_whatever_moved_since_the_engineer_looked():
    before = rd.eligibility(board([V2]), TARGET)
    assert rd.changed(before, rd.eligibility(board([V2]), TARGET), 'approve') is None
    change = {'id': 4, 'model_kind': 'fluid', 'version_id': 12, 'severity': 'change', 'status': 'open',
              'comment': 'Psat'}
    assert 'Open change comment #4' in rd.changed(before, rd.eligibility(board([V2], [change]), TARGET), 'approve')
    # rejecting stays allowed, but the state moved: still refused, so the engineer sees it first
    assert 'changed since you opened' in rd.changed(before, rd.eligibility(board([V2], [change]), TARGET), 'reject')
    gone = rd.eligibility(board([{**V2, 'status': 'rejected'}]), TARGET)
    assert 'is rejected' in rd.changed(before, gone, 'reject')
    note = {'id': 5, 'model_kind': 'fluid', 'version_id': 12, 'severity': 'note', 'status': 'open', 'comment': 'n'}
    assert rd.changed(before, rd.eligibility(board([V2], [note]), TARGET), 'approve') is None


# ---------------------------------------------------------------- a Core review workbench stand-in

class FakeCore:
    """Core's review workbench API for one version: what it answers can change between two calls."""

    def __init__(self, kind='fluid', name='SPE1_Oil', version=2, version_id=102):
        self.kind, self.name, self.version, self.version_id = kind, name, version, version_id
        self.status, self.blockers, self.comments, self.decisions, self.token = 'qc_ready', [], [], [], 'tok32'
        self.report_id, self.ready_at, self.refused, self.on_decide = 1, '2026-12-15 10:00:00', [], None
        self.sends_submission = True      # False: a Core from before #336, without them in its decision state
        self.drop_reply = False           # True: record the decision, then lose the reply
        core = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, obj, code=200):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path.startswith('/api/meta'):
                    self._send(core.meta())
                elif self.path.startswith('/api/comments'):
                    self._send({'ok': True, 'comments': core.comments})
                else:
                    self._send({'ok': False, 'message': 'not found'}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if self.path == '/api/view':
                    layer = body['spec'].get('layer', 1)
                    self._send({'ok': True, 'spec': body['spec'], 'figure': {
                        'data': [{'type': 'scatter', 'x': [0, 10, 20], 'y': [layer, 5, 9]}],
                        'layout': {'title': {'text': f'layer {layer}'}}}})
                elif self.path == '/api/comments':
                    core.comments.append({'id': len(core.comments) + 1, 'severity': body['severity'],
                                          'status': 'open', 'comment': body['comment'], 'messages': []})
                    self._send({'ok': True})
                elif self.path == '/api/decide':
                    if core.on_decide:                  # something changes between Studio's recheck and the write
                        core.on_decide()
                    # Core's rules (#336): the report and submission shown must still be the version's
                    if body.get('qc_report_file_id', core.report_id) != core.report_id:
                        core.refused.append(body)
                        return self._send({'ok': False, 'message': "fluid SPE1_Oil v2's QC report changed since you "
                                                                   'looked at it; nothing was recorded'}, 400)
                    if body.get('qc_ready_at', core.ready_at) != core.ready_at:
                        core.refused.append(body)
                        return self._send({'ok': False, 'message': 'fluid SPE1_Oil v2 was resubmitted since you '
                                                                   'looked at it; nothing was recorded'}, 400)
                    core.decisions.append(body)
                    core.status = 'approved' if body['action'] == 'approve' else 'rejected'
                    if core.drop_reply:
                        self.close_connection = True
                        return
                    self._send({'ok': True, 'spoken_summary': f"{body['action']}d"})
                else:
                    self._send({'ok': False, 'message': 'not found'}, 404)

            def log_message(self, *_):
                pass

        self.srv = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.client = ReviewClient(f'http://127.0.0.1:{self.srv.server_address[1]}', self.token)

    def meta(self):
        return {'ok': True, 'kind': self.kind, 'model_name': self.name, 'version': self.version,
                'version_id': self.version_id, 'status': self.status, 'views': ['layer_map'],
                'keywords': ['PORO', 'PERMX'], 'grid': [3, 2, 5], 'wells': [],
                'findings': [{'area': 'pvt', 'check': 'Bo', 'status': 'pass'},
                             {'area': 'pvt', 'check': 'Rs', 'status': 'warn'}],
                'decision': {'can_decide': True, 'status': self.status, 'confirm_text': f'{self.name} v{self.version}',
                             'blockers': list(self.blockers), 'open_other': [],
                             **({'qc_report_file_id': self.report_id, 'qc_ready_at': self.ready_at}
                                if self.sends_submission else {})}}

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def core():
    fake = FakeCore()
    yield fake
    fake.close()


@pytest.fixture
def window(qtbot, collaboration_workspace, monkeypatch):
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, 'information', lambda *a, **k: QMessageBox.Ok)
    w = Studio(None)
    qtbot.addWidget(w)
    w.timer.stop()
    w.connect_config(str(collaboration_workspace.config))
    w.resize(1300, 850)
    w.show()
    w.ws = collaboration_workspace
    return w


def db(window, sql, *args):
    with sqlite3.connect(window.ws.database) as con:
        con.execute(sql, args)


def select_pending(window, core_id):
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    row = next(i for i, r in enumerate(window.pending_review_rows) if r['core_id'] == core_id)
    window.pending_reviews.selectRow(row)


def recorder(window, monkeypatch):
    calls = []

    def command(review_type, kind, target_id, action, *, comment=None, shown=None):
        calls.append((review_type, kind, target_id, action))
        window.shown_calls = getattr(window, 'shown_calls', []) + [shown]
        word = 'reject' if action.startswith('reject') else ('approve' if review_type == rd.MODEL else 'accept')
        return sys.executable, ['-c', f'assert input("Type \'{word}\' to confirm: ").strip() == "{word}"; '
                                      'print("Recorded.")']

    monkeypatch.setattr(window.reader, 'review_decision_command', command)
    return calls


# ---------------------------------------------------------------- the Reviews page

def test_the_decision_bar_shows_core_eligibility_and_blockers(window):
    select_pending(window, 102)
    assert window.approve_review_btn.isEnabled() and window.reject_review_btn.isEnabled()
    assert window.review_decision_title.text() == ('fluid SPE1_Oil v2 (version ID 102): qc_ready, eligible for a '
                                                   'decision.')
    assert 'no QC report' not in window.review_decision_detail.text()
    db(window, "INSERT INTO review_feedback(id,model_kind,model_name,version_id,comment,severity,status) "
               "VALUES (40,'fluid','SPE1_Oil',102,'Psat too high','change','open')")
    select_pending(window, 102)
    assert not window.approve_review_btn.isEnabled() and window.reject_review_btn.isEnabled()
    assert '⚠ Open change comment #40: Psat too high' in window.review_decision_detail.text()
    window.mark_stale('database is locked')
    assert not window.approve_review_btn.isEnabled() and not window.reject_review_btn.isEnabled()
    assert 'The board is stale (database is locked)' in window.review_decision_detail.text()


def test_a_version_that_changes_during_confirmation_gets_no_decision(window, monkeypatch):
    calls = recorder(window, monkeypatch)
    select_pending(window, 102)
    before = window.review_eligibility()
    # while the engineer types the confirmation word, a newer version reaches review
    db(window, "INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) VALUES (104,1,4,'qc_ready',NULL)")
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve',
                                          before=before) is None
    assert calls == []
    select_pending(window, 102)
    assert 'Superseded by v4' in window.review_decision_detail.text() and not window.approve_review_btn.isEnabled()
    # or the version was decided elsewhere
    db(window, "DELETE FROM fluid_model_versions WHERE id=104")
    select_pending(window, 102)
    before = window.review_eligibility()
    db(window, "UPDATE fluid_model_versions SET status='rejected' WHERE id=102")
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'reject', confirm_word='reject',
                                          before=before) is None
    assert calls == [] and 'not recorded' in window.info_view.toPlainText()


def test_an_unchanged_target_is_recorded_on_exactly_that_target(window, monkeypatch):
    calls = recorder(window, monkeypatch)
    select_pending(window, 102)
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve',
                                          before=window.review_eligibility()) is True
    assert calls == [('Model QC', 'fluid', 102, 'approve')]


def smallest(qtbot, window):
    """The window at its smallest. The review pages are not what keeps it from getting smaller."""
    for page in (window.reviews_page, window.workbench_page):
        hint = page.minimumSizeHint()
        # half of a 960-pixel-wide window; fonts differ between machines (CI's need 401 here, mine 325)
        assert hint.width() <= 480 and hint.height() <= 320, (page, hint)
    hint = window.minimumSizeHint()
    assert hint.height() <= 700                 # a 768-pixel-high laptop screen (main: 1140)
    window.resize(hint)
    qtbot.wait(50)


def inside(widget, page):
    assert widget.isVisible() and widget.width() > 20, widget
    assert page.rect().contains(widget.mapTo(page, widget.rect().bottomRight())), widget


def test_the_review_page_works_in_a_small_window(qtbot, window):
    select_pending(window, 102)
    smallest(qtbot, window)
    for widget in (window.review_decision_bar, window.review_decision_title, window.approve_review_btn,
                   window.reject_review_btn):
        inside(widget, window.reviews_page)
    assert window.approve_review_btn.isEnabled()


# ---------------------------------------------------------------- the QC workbench in Studio

def load(window, core):
    window.tabs.setCurrentWidget(window.workbench_page)
    window.refresh()
    wb = window.workbench_page
    wb.attach_client(core.client, core.version_id)
    return wb


def test_the_workbench_keeps_the_context_and_the_decision_in_sight(qtbot, window, core):
    wb = load(window, core)
    assert wb.context_label.text() == ('Study SPE1 · fluid SPE1_Oil v2 (version ID 102) · qc_ready · QC 1 pass, '
                                       '1 warn, 0 fail · 0 open comment(s), 0 change')
    assert 'version ID 102' in wb.decision_header.text()
    wb.confirm_input.setText('SPE1_Oil v2')
    assert wb.approve_btn.isEnabled()
    smallest(qtbot, window)
    for widget in (wb.decision_bar, wb.decision_header, wb.confirm_input, wb.approve_btn, wb.reject_btn):
        inside(widget, wb)                      # the decision stays in sight; the rest scrolls
    inside(wb.context_label, wb)              # fixed above the scroll area, never scrolled away


def test_a_stale_board_locks_the_workbench_decision(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    assert wb.approve_btn.isEnabled()
    window.mark_stale('database is locked')
    assert not wb.approve_btn.isEnabled() and not wb.confirm_input.isEnabled()
    wb._submit_decision('approve')
    assert core.decisions == []


def test_core_changing_during_confirmation_records_nothing(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    core.blockers = [7]                             # a change comment arrived after the panel was drawn
    wb.approve_btn.click()
    assert core.decisions == []
    assert not wb.approve_btn.isEnabled() and '#7' in wb.blocker_label.text()     # redrawn as Core has it now
    core.blockers = []
    wb.reload_session()
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.approve_btn.click()
    assert [d['version_id'] for d in core.decisions] == [102]


def test_the_board_changing_during_confirmation_records_nothing(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    assert wb.approve_btn.isEnabled()
    db(window, "INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) VALUES (104,1,4,'approved',1)")    # superseded meanwhile
    wb.approve_btn.click()
    assert core.decisions == []
    window.refresh()
    assert not wb.approve_btn.isEnabled() and 'Superseded by v4' in wb.board_label.text()


def test_the_decision_goes_to_the_loaded_version_not_the_selected_one(window, core):
    wb = load(window, core)
    other = next(i for i, row in enumerate(wb._model_versions) if row['version_id'] != 102)
    wb.model_combo.setCurrentIndex(other)           # the engineer browses another version
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.approve_btn.click()
    assert [d['version_id'] for d in core.decisions] == [102]


def test_reload_keeps_the_view_controls_and_zoom(window, core):
    wb = load(window, core)
    wb._arg_widgets['layer'].setValue(4)
    ranges = [(x0 + 2, x1 - 2, y0, y1) for x0, x1, y0, y1 in wb.canvas.view_ranges()]
    wb.canvas.restore_ranges(ranges)
    wb.comment_input.setText('Check layer 4')
    wb.post_comment_btn.click()                     # reloads the session from Core
    assert len(core.comments) == 1 and wb.comments_table.rowCount() == 1
    assert wb._arg_widgets['layer'].value() == 4 and wb.canvas.view_ranges() == ranges


def test_ask_ai_uses_the_version_under_review(window, core):
    wb = load(window, core)
    wb.ask_ai_btn.click()
    item = window.evidence_items[-1]
    assert item.kind == 'model_version' and item.version_id == 102 and 'v2' in item.label
    wb._on_finding_clicked(1, 0)                    # a pinned finding is what is asked about instead
    wb.ask_ai_btn.click()
    assert window.evidence_items[-1].kind == 'qc_finding'


def test_resinsight_opens_the_geo_version_under_review(qtbot):
    geo = FakeCore(kind='geo', name='Spe9Geo', version=1, version_id=7)
    try:
        wb = NativeQCWorkbench()
        qtbot.addWidget(wb)
        wb.set_active(True)
        wb.set_model_versions([{'kind': 'geo', 'model_name': 'Spe9Geo', 'version': 2, 'version_id': 8,
                                'status': 'draft'}])
        wb.attach_client(geo.client, 7)
        with qtbot.waitSignal(wb.resinsight_requested) as signal:
            wb.resinsight_btn.click()
        assert signal.args == ['geo', 7]
    finally:
        geo.close()


def test_review_without_ai_or_resinsight(window, core):
    """Neither tool is needed: deciding never goes through them."""
    wb = load(window, core)
    assert not wb.resinsight_btn.isEnabled()          # a fluid model: nothing for ResInsight
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.decision_comment.setText('Fine')
    wb.approve_btn.click()
    assert [d['action'] for d in core.decisions] == ['approve'] and window.evidence_items == []


# ---------------------------------------------------------------- back to the task

def test_back_to_the_task_the_review_was_opened_from(window, core):
    with sqlite3.connect(window.ws.database) as con:
        con.execute("UPDATE study_tasks SET status='in_progress' WHERE study_id=1 AND task='fluid'")
    window.tabs.setCurrentWidget(window.graph_page)
    window.refresh()
    page = window.graph_page
    page.select('fluid')
    page.view.zoom(2)
    QApplication.processEvents()          # the view laid out before its centre is taken: the workbench's reads from
    centre = page.view.mapToScene(page.view.viewport().rect().center())    # Core let events run later on (#214)
    review = next(page.details.item(i) for i in range(page.details.count())
                  if page.details.item(i).text().strip().startswith('Review fluid SPE1_Oil v2'))
    page.details.itemClicked.emit(review)
    assert window.tabs.currentWidget() is window.reviews_page
    assert window.review_back_btn.isVisible() and window.review_back_btn.text() == ('Back to fluid in the '
                                                                                    'Workflow Graph')
    window.open_selected_workbench = lambda: None  # the real one starts Core; the page switch is what matters
    window.tabs.setCurrentWidget(window.workbench_page)
    window.workbench_page.attach_client(core.client, 102)
    assert window.workbench_page.back_btn.text() == 'Back to fluid in the Workflow Graph'
    window.workbench_page.back_btn.click()
    assert window.tabs.currentWidget() is page and page.selected() == 'fluid'
    after = page.view.mapToScene(page.view.viewport().rect().center())
    assert abs(after.x() - centre.x()) < 2 and abs(after.y() - centre.y()) < 2
    window.selector.setCurrentIndex(window.selector.findData(2))      # another study: nothing to go back to
    window.refresh()
    assert not window.review_back_btn.isVisible() and not window.workbench_page.back_btn.isVisible()


def test_an_inactive_workbench_decides_nothing_even_without_a_board_check(qtbot, core):
    wb = NativeQCWorkbench()
    qtbot.addWidget(wb)
    wb.set_active(True)
    wb.attach_client(core.client, 102)
    wb.confirm_input.setText('SPE1_Oil v2')
    assert wb.approve_btn.isEnabled()
    wb.set_active(False)                # what the app does when the board goes stale or a command runs
    assert not wb.approve_btn.isEnabled()
    wb._submit_decision('approve')
    assert core.decisions == []


def test_the_context_says_when_core_recorded_no_findings(qtbot, core):
    core.meta_findings = []
    original = core.meta
    core.meta = lambda: {**original(), 'findings': []}
    wb = NativeQCWorkbench()
    qtbot.addWidget(wb)
    wb.attach_client(core.client, 102)
    assert 'QC no findings recorded' in wb.context_label.text()


# ---------------------------------------------------------------- after Codex's review of #68

def drive_dialog(qtbot, window, *, reject=False, word='approve', before_click=None, button='Confirm'):
    """Open the real decision dialog and act in it like the engineer: type the word, then click."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QPushButton
    seen = {}

    def act():
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QDialog):
            QTimer.singleShot(20, act)
            return
        edits = dialog.findChildren(QLineEdit)
        confirm = next(e for e in edits if 'to confirm' in e.placeholderText())
        if reject:
            next(e for e in edits if e is not confirm).setText('Wrong contacts')
        confirm.setText(word)
        if before_click:
            before_click()
        target = next(b for b in dialog.findChildren(QPushButton) if b.text().startswith(button))
        seen['enabled'] = target.isEnabled()
        target.click()
        if dialog.isVisible():
            dialog.reject()

    QTimer.singleShot(20, act)
    window.open_decision_dialog(reject=reject)
    return seen


def test_the_dialog_forwards_what_the_engineer_saw(qtbot, window, monkeypatch):
    calls = recorder(window, monkeypatch)
    select_pending(window, 102)
    def meanwhile():            # a new QC report under the same ID while typing, and the board refreshes:
        db(window, "UPDATE fluid_model_versions SET qc_report_file_id=3 WHERE id=102")     # still eligible
        window.refresh()
    seen = drive_dialog(qtbot, window, before_click=meanwhile)
    assert seen['enabled'] and calls == []           # refused: not what the dialog showed
    select_pending(window, 102)
    drive_dialog(qtbot, window)
    assert calls == [('Model QC', 'fluid', 102, 'approve')]


def test_copying_the_terminal_command_rechecks_too(qtbot, window, monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.clipboard().setText('untouched')
    select_pending(window, 102)
    drive_dialog(qtbot, window, button='Copy terminal command', before_click=lambda: db(
        window, "INSERT INTO review_feedback(id,model_kind,model_name,version_id,comment,severity,status) "
                "VALUES (41,'fluid','SPE1_Oil',102,'Psat','change','open')"))
    assert QApplication.clipboard().text() == 'untouched'
    db(window, "DELETE FROM review_feedback WHERE id=41")
    select_pending(window, 102)
    drive_dialog(qtbot, window, button='Copy terminal command')
    assert 'review approve fluid 102' in QApplication.clipboard().text()


def test_new_evidence_under_the_same_id_gets_no_decision(window, monkeypatch, core):
    calls = recorder(window, monkeypatch)
    select_pending(window, 102)
    before = window.review_eligibility()
    db(window, "UPDATE fluid_model_versions SET qc_report_file_id=3 WHERE id=102")     # a new QC report, same ID
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve',
                                          before=before) is None
    assert calls == []
    # a deck's initialisation view regenerated for the same deck ID
    deck = next(r for r in window.pending_review_rows if r['review'] == 'Initial state')
    select_pending(window, deck['core_id'])
    before = window.review_eligibility()
    from arsnt_studio.collaboration import init_view_file
    init_view_file(window.connection.file_store, {'id': deck['core_id'], 'name': deck['name']}).write_text('{"new": 1}')
    assert window.execute_review_decision('Initial state', 'deck', deck['core_id'], 'accept-init',
                                          confirm_word='accept', before=before) is None
    assert calls == []
    # the workbench: Core's report for the loaded version changed
    meta = core.meta
    core.meta = lambda: {**meta(), 'qc_report': 'files/qc/v2.html'}
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    core.meta = lambda: {**meta(), 'qc_report': 'files/qc/v2-again.html'}
    wb.approve_btn.click()
    assert core.decisions == []


def test_a_deck_without_its_view_and_a_version_without_a_report(window, core):
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    deck = next(r for r in window.pending_review_rows if r['review'] == 'Initial state')
    from arsnt_studio.collaboration import init_view_file
    init_view_file(window.connection.file_store, {'id': deck['core_id'], 'name': deck['name']}).unlink()
    select_pending(window, deck['core_id'])
    assert not window.approve_review_btn.isEnabled() and not window.reject_review_btn.isEnabled()
    assert f"arsnt deck init {deck['core_id']}" in window.review_decision_detail.text()
    meta = core.meta
    core.meta = lambda: {**meta(), 'qc_report': None}         # Core's workbench: no report, no decision
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.decision_comment.setText('reason')
    assert not wb.approve_btn.isEnabled() and not wb.reject_btn.isEnabled()
    assert 'No QC report recorded' in wb.board_label.text()


def test_newer_siblings_of_a_model_linked_by_id_supersede(window):
    # the study links OTHER_Oil v1 (999) through its fluid task's result; OTHER_Oil v2 then reaches review
    db(window, "UPDATE study_tasks SET result_json='{\"version_id\": 999}' WHERE study_id=1 AND task='fluid'")
    db(window, "INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) VALUES (1000,2,2,'qc_ready',3)")
    snap = window.reader.snapshot(1, include_reviews=True)
    assert {1000, 999} <= {m['version_id'] for m in snap['reviews']['model_versions']}
    e = rd.eligibility(snap, (rd.MODEL, 'fluid', 999))
    assert not e.approve and 'Superseded by v2' in e.blockers[0]


def test_a_change_comment_from_the_board_shows_in_the_workbench(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    assert wb.approve_btn.isEnabled()
    db(window, "INSERT INTO review_feedback(id,model_kind,model_name,version_id,comment,severity,status) "
               "VALUES (42,'fluid','SPE1_Oil',102,'Psat','change','open')")
    window.refresh()                                         # the board knows; Core's panel was drawn before
    assert not wb.approve_btn.isEnabled() and 'Open change comment #42: Psat' in wb.board_label.text()


def test_workflow_buttons_remember_the_task(window, monkeypatch):
    db(window, "UPDATE study_tasks SET result_json='{\"version_id\": 102}' WHERE study_id=1 AND task='fluid'")
    monkeypatch.setattr(window, 'launch_embedded_workbench',
                        lambda kind, vid, label: window.tabs.setCurrentWidget(window.workbench_page))
    for name, page in (('Open Reviews', window.reviews_page), ('Open QC & Visualization', window.workbench_page)):
        window.tabs.setCurrentWidget(window.workflow_page)
        window.refresh()
        row = next(r for r in range(window.workflow.rowCount()) if window.workflow.item(r, 0).text() == 'fluid')
        window.workflow.selectRow(row)
        action = next(a for a in window.workflow_actions_for(window.selected_workflow_task()) if a[0] == name)
        action[2]()
        assert window.tabs.currentWidget() is page, name
        assert window.review_back_btn.text() == 'Back to fluid in Workflow', name
    window.return_from_review()
    assert window.tabs.currentWidget() is window.workflow_page


def test_the_toolbar_opens_the_version_under_review(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, 'open_in_resinsight', lambda **kw: opened.append(kw))
    wb = window.workbench_page
    window.tabs.setCurrentWidget(wb)
    window.refresh()
    monkeypatch.setattr(wb, 'loaded_version', lambda: ('geo', 7))
    wb.set_model_versions([{'kind': 'geo', 'model_name': 'G', 'version': 2, 'version_id': 8, 'status': 'draft'}])
    window.open_smart_resinsight()
    assert opened[-1]['geo_version_id'] == 7                 # not the selected v2 (ID 8)
    monkeypatch.setattr(wb, 'loaded_version', lambda: ('fluid', 102))
    window.open_smart_resinsight()
    assert len(opened) == 1 and 'no 3D grid' in window.statusBar().currentMessage()


# ---------------------------------------------------------------- #69: Core checks what the decision bar showed

def test_the_decision_carries_the_report_and_submission_shown(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.approve_btn.click()
    assert [(d['qc_report_file_id'], d['qc_ready_at']) for d in core.decisions] == [(1, '2026-12-15 10:00:00')]


def test_a_core_without_them_gets_the_old_request(window, core):
    core.sends_submission = False
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.approve_btn.click()
    assert len(core.decisions) == 1 and not {'qc_report_file_id', 'qc_ready_at'} & set(core.decisions[0])


def test_resubmitted_after_the_panel_was_drawn_is_not_sent(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    core.ready_at = '2026-12-15 10:05:00'               # taken back to draft and resubmitted with the same report
    wb.approve_btn.click()
    assert core.decisions == [] and core.refused == []    # Studio's own recheck stopped it: nothing sent


@pytest.mark.parametrize('change', ['report', 'submission'])
def test_core_refuses_a_resubmission_after_studios_recheck(window, core, monkeypatch, change):
    seen = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text, *a: seen.append((title, text)) or QMessageBox.Ok)
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')

    def resubmit():
        if change == 'report':
            core.report_id = 2
        else:
            core.ready_at = '2026-12-15 10:05:00'
    core.on_decide = resubmit
    wb.approve_btn.click()
    core.on_decide = None
    assert core.decisions == [] and len(core.refused) == 1                # sent once, refused, never resent
    assert seen and seen[0][0] == 'Approve not recorded' and 'nothing was recorded' in seen[0][1]
    assert wb.confirm_input.text() == '' and not wb.approve_btn.isEnabled()
    assert wb._shown_submission == (core.report_id, core.ready_at)       # the view shows the version as it is now


def test_the_board_with_another_report_locks_the_decision(window, core):
    db(window, 'UPDATE fluid_model_versions SET qc_report_file_id = 3 WHERE id = 102')   # Core's panel shows 1
    window.refresh()
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.decision_comment.setText('Psat high')
    assert not wb.approve_btn.isEnabled() and not wb.reject_btn.isEnabled() and not wb.confirm_input.isEnabled()
    assert 'another QC report' in wb.board_label.text()
    db(window, 'UPDATE fluid_model_versions SET qc_report_file_id = 1 WHERE id = 102')   # the same one again
    window.refresh()
    wb.confirm_input.setText('SPE1_Oil v2')
    assert wb.approve_btn.isEnabled() and 'another QC report' not in wb.board_label.text()


def test_the_client_sends_only_what_it_has(core):
    core.client.decide(102, 'approve', 'SPE1_Oil v2', qc_report_file_id=None, qc_ready_at=None)
    core.status = 'qc_ready'
    core.client.decide(102, 'approve', 'SPE1_Oil v2', qc_report_file_id=1, qc_ready_at='2026-12-15 10:00:00')
    assert ['qc_report_file_id' in d for d in core.decisions] == [False, True]


def test_a_reload_after_a_resubmission_asks_for_the_confirmation_again(window, core):
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.decision_comment.setText('Psat high')
    core.ready_at = '2026-12-15 10:05:00'               # resubmitted with the same report while it was typed
    wb.reload_session()                                 # Refresh, or a reload after a comment
    assert wb.confirm_input.text() == '' and not wb.approve_btn.isEnabled() and not wb.reject_btn.isEnabled()
    assert wb.decision_comment.text() == 'Psat high'    # the reason is kept
    wb.approve_btn.click()
    assert core.decisions == [] and core.refused == []
    wb.reload_session()                                 # nothing changed: what was typed stays
    wb.confirm_input.setText('SPE1_Oil v2')
    wb.reload_session()
    assert wb.confirm_input.text() == 'SPE1_Oil v2'


def test_a_lost_reply_is_not_called_a_refusal(window, core, monkeypatch):
    seen = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text, *a: seen.append((title, text)) or QMessageBox.Ok)
    wb = load(window, core)
    wb.confirm_input.setText('SPE1_Oil v2')
    core.drop_reply = True                                  # Core records it, the reply never arrives
    wb.approve_btn.click()
    core.drop_reply = False
    assert len(core.decisions) == 1                         # sent once, never resent
    assert seen and seen[0][0] == 'Approve: no answer from Core' and 'could not tell' in seen[0][1]
    assert 'approved' in wb.decision_header.text()          # shown again as Core has it now


def test_the_client_tells_a_refusal_from_no_answer(core):
    core.report_id = 2
    with pytest.raises(ReviewClientError) as e:
        core.client.decide(102, 'approve', 'SPE1_Oil v2', qc_report_file_id=1)
    assert e.value.refused
    import socket
    with socket.socket() as sock:                       # a port nothing listens on: no answer at all
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    with pytest.raises(ReviewClientError) as e:
        ReviewClient(f'http://127.0.0.1:{port}', 'tok').decide(102, 'approve', 'SPE1_Oil v2', qc_report_file_id=2)
    assert not e.value.refused


# ---------------------------------------------------------------- #71: the Reviews page passes what it showed

def test_the_reviews_page_passes_the_report_and_submission_shown(window, monkeypatch):
    calls = recorder(window, monkeypatch)
    select_pending(window, 102)
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve') is True
    assert window.shown_calls[-1] == {'qc_report': 1, 'submitted': '2026-12-15 10:00:00.000000'}
    deck = next(r for r in window.pending_review_rows if r['review'] == 'Initial state')
    select_pending(window, deck['core_id'])
    import hashlib
    from arsnt_studio.collaboration import init_view_file
    raw = init_view_file(window.connection.file_store, {'id': deck['core_id'], 'name': deck['name']}).read_bytes()
    assert window.execute_review_decision('Initial state', 'deck', deck['core_id'], 'accept-init',
                                          confirm_word='accept') is True
    assert window.shown_calls[-1] == {'view_sha256': hashlib.sha256(raw).hexdigest()}   # as Core hashes the file
    assert len(calls) == 2


def test_a_resubmission_with_the_same_report_gets_no_decision(window, monkeypatch):
    calls = recorder(window, monkeypatch)
    select_pending(window, 102)
    before = window.review_eligibility()
    db(window, "UPDATE fluid_model_versions SET qc_ready_at='2026-12-15 10:05:00.000001' WHERE id=102")   # same report
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve',
                                          before=before) is None
    assert calls == []
    assert 'a resubmission' in rd.changed(before, window.review_eligibility(), 'approve')


def test_cores_refusal_is_shown_and_not_retried(window, monkeypatch):
    seen, runs = [], []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text, *a: seen.append((title, text)) or QMessageBox.Ok)

    def command(review_type, kind, target_id, action, *, comment=None, shown=None):
        runs.append(shown)                  # Core's answer when the version changed after Studio's last check
        return sys.executable, ['-c', 'import sys; print("fluid SPE1_Oil v2 was resubmitted since you were shown it; '
                                      'nothing was recorded."); sys.exit(1)']
    monkeypatch.setattr(window.reader, 'review_decision_command', command)
    select_pending(window, 102)
    refreshed = []
    monkeypatch.setattr(window, 'refresh', lambda *a, **k: refreshed.append(1))
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve') is None
    assert len(runs) == 1 and refreshed                                     # once, then the board again
    assert seen and seen[-1][0] == 'Review decision not recorded' and 'resubmitted since' in seen[-1][1]


def test_the_copied_command_carries_what_the_dialog_showed(qtbot, window):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    window.reader.contract = json.loads((Path(__file__).parent / 'fixtures' / 'contract-1-decision-shown.json')
                                        .read_text())                       # Core with agugun/arsnt#339
    QApplication.clipboard().setText('untouched')
    select_pending(window, 102)
    drive_dialog(qtbot, window, button='Copy terminal command')
    assert QApplication.clipboard().text().endswith(
        "review approve fluid 102 --qc-report 1 --submitted '2026-12-15 10:00:00.000000'")



def test_the_dialog_names_what_it_decides_on(qtbot, window, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QLabel
    texts = []

    def grab():
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            QTimer.singleShot(20, grab)
            return
        texts.extend(label.text() for label in dialog.findChildren(QLabel))
        dialog.reject()
    select_pending(window, 102)
    QTimer.singleShot(20, grab)
    window.open_decision_dialog(reject=False)
    assert any('Decides on: QC report file 1, submitted 2026-12-15 10:00:00.000000 UTC' in t for t in texts)


def test_copy_rebuilds_the_command_with_cores_contract_now(qtbot, window, monkeypatch):
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    fixtures = Path(__file__).parent / 'fixtures'
    window.reader.contract = json.loads((fixtures / 'contract-1-current.json').read_text())   # read before #339
    upgraded = json.loads((fixtures / 'contract-1-decision-shown.json').read_text())
    monkeypatch.setattr(window.reader, '_verified_cli', lambda: setattr(window.reader, 'contract', upgraded))
    QApplication.clipboard().setText('untouched')
    select_pending(window, 102)
    drive_dialog(qtbot, window, button='Copy terminal command')
    assert "--qc-report 1 --submitted '2026-12-15 10:00:00.000000'" in QApplication.clipboard().text()


@pytest.mark.parametrize('script, title', [
    ('import sys; print("fluid v2 was resubmitted since you were shown it; nothing was recorded."); sys.exit(1)',
     'Review decision not recorded'),                              # Core refused before asking
    ('import sys; print("fluid SPE1_Oil v2 (id 102) is already approved; nothing to do."); sys.exit(1)',
     'Review decision not recorded'),                              # before asking, in other words
    ('import sys; input("Type \'approve\' to confirm: "); sys.exit(1)', 'Review decision: outcome unknown'),
    ('import sys; input("Type \'approve\' to confirm: "); raise RuntimeError("database is locked")',
     'Review decision: outcome unknown'),                          # a crash after the word: may have been recorded
])
def test_a_refusal_is_told_from_an_unknown_outcome(window, monkeypatch, script, title):
    seen = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, t, text, *a: seen.append(t) or QMessageBox.Ok)
    monkeypatch.setattr(window.reader, 'review_decision_command',
                        lambda *a, **k: (sys.executable, ['-c', script]))
    select_pending(window, 102)
    assert window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve') is None
    assert seen == [title]


# ---------------------------------------------------------------- #73: a deck whose acceptance is no longer its own

REMADE = 'its initialisation view was made again, with other results'      # Core's reason (init_review.REMADE)


def core_answers(window, monkeypatch, decks, *, contract='contract-1-schema-25.json', returncode=0, answer=None):
    """Core's `arsnt contract --json` (captured; with `review list`, agugun/arsnt#347) and its `review list --json`,
    as a fake. A contract from before schema 25 stands for an older Core, read as if at Studio's schema (#76)."""
    import subprocess

    from arsnt_studio import backend
    from tests.test_backend import core_contract, older_core
    state = {'decks': decks, 'returncode': returncode, 'answer': answer, 'calls': [], 'contract_fails': False,
             'during': None}
    contract_answer = (core_contract if 'schema-25' in contract else older_core)(window.ws, contract)
    monkeypatch.setattr(backend.shutil, 'which', lambda _: '/test/arsnt')

    def run(command, **kwargs):
        state['calls'].append(command[3:])
        if command[3:5] == ['review', 'list']:
            if state['during']:
                state['during'](command, kwargs)
            out = state['answer'] if state['answer'] is not None else {'versions': [], 'decks': state['decks']}
            return subprocess.CompletedProcess(command, state['returncode'], stdout=json.dumps(out),
                                               stderr='database is locked' if state['returncode'] else '')
        if state['contract_fails']:
            return subprocess.CompletedProcess(command, 1, stdout='', stderr='unsupported contract')
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(contract_answer), stderr='')
    monkeypatch.setattr(backend.subprocess, 'run', run)
    window.reader.contract = None
    window.reader._waiting = window.reader._waiting_failed = None
    return state


def lists(state):
    return sum(c[:2] == ['review', 'list'] for c in state['calls'])


def later(monkeypatch, seconds):
    """Studio's clock moved on by seconds, from where it is now."""
    from arsnt_studio import backend
    now = backend.time.monotonic() + seconds
    monkeypatch.setattr(backend.time, 'monotonic', lambda: now)


def contracts(state):
    return sum(c[:1] == ['contract'] for c in state['calls'])


AGAIN = {'id': 12, 'name': 'SPE1', 'created_at': '', 'since': REMADE, 'was': 'tester'}
REFUSED = {**AGAIN, 'since': 'its deck file changed', 'decidable': False,
           'next': 'make its initialisation view again (arsnt deck init 12), then look at it and accept it '
                   '(arsnt review accept-init 12)'}


def test_a_deck_accepted_no_longer_its_own_waits_again_and_can_be_decided(window, monkeypatch):
    from arsnt_studio import graph as gm
    from arsnt_studio.overview import attention
    core = core_answers(window, monkeypatch, [AGAIN, {**AGAIN, 'id': 99, 'name': 'OTHER'},
                                              {'id': 10, 'name': 'SPE1', 'created_at': '', 'since': None,
                                               'was': None}])
    select_pending(window, 12)
    ids = [(r['core_id'], r['state']) for r in window.pending_review_rows if r['review'] == rd.DECK]
    assert (12, 'Waiting again') in ids and (10, 'Awaiting decision') in ids and 99 not in [i for i, _ in ids]
    e = window.review_eligibility()
    assert e.approve and e.reject and e.status == f'waiting again: since its acceptance, {REMADE}'
    assert any(f'deck #12 (SPE1) is waiting for your decision again: accepted by tester, but since then {REMADE}; '
               "look at its view and accept it again (`arsnt review accept-init 12`); if Core says the view isn't "
               "the deck's, make it again first (`arsnt deck init 12`)" in line.text
               for line in attention(window.current))
    links = gm.details(window.current, gm.build(window.current), 'deck')
    assert any(line.text == f'Review the initial state of deck #12 (SPE1) again: {REMADE}' for line in links)
    before = lists(core)
    calls = recorder(window, monkeypatch)
    assert window.execute_review_decision(rd.DECK, 'deck', 12, 'accept-init', confirm_word='accept') is True
    assert calls == [(rd.DECK, 'deck', 12, 'accept-init')] and len(window.shown_calls[-1]['view_sha256']) == 64
    assert lists(core) > before                                          # the recheck asked Core afresh


def test_a_deck_core_says_it_refuses_shows_cores_next_step_and_gets_no_decision(window, monkeypatch):
    """Core says whether a decision can be recorded now, and what to do (agugun/arsnt#349)."""
    from arsnt_studio.overview import attention
    core_answers(window, monkeypatch, [REFUSED])
    calls = recorder(window, monkeypatch)
    select_pending(window, 12)
    e = window.review_eligibility()
    assert not e.approve and not e.reject
    assert e.blockers == [f"Deck #12: {REFUSED['next']}."]
    assert any(f"since then its deck file changed; {REFUSED['next']}" in line.text for line in attention(window.current))
    assert window.execute_review_decision(rd.DECK, 'deck', 12, 'accept-init', confirm_word='accept') in (None, False)
    assert calls == []
    core_answers(window, monkeypatch, [{**REFUSED, 'decidable': None, 'next': None}])   # a Core before #349
    select_pending(window, 12)
    assert window.review_eligibility().approve                           # offered; Core refuses if it must


def test_a_deck_core_no_longer_lists_gets_no_decision(window, monkeypatch):
    core = core_answers(window, monkeypatch, [AGAIN])
    calls = recorder(window, monkeypatch)
    select_pending(window, 12)
    before = window.review_eligibility()
    core['decks'] = []                                                   # accepted again elsewhere meanwhile
    assert window.execute_review_decision(rd.DECK, 'deck', 12, 'accept-init', confirm_word='accept',
                                          before=before) is None
    assert calls == []


def test_core_is_asked_again_only_when_something_it_checks_may_have_changed(window, monkeypatch):
    from pathlib import Path
    core = core_answers(window, monkeypatch, [AGAIN])
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    assert lists(core) == 1
    window.refresh()
    assert lists(core) == 1                                              # nothing changed: Core's last answer
    view = Path(window.ws.file_store) / 'init_views' / 'SPE1_deck12' / 'init_view.json'
    view.write_text('{"made": "again"}')
    window.refresh()
    assert lists(core) == 2                                              # a file Core checks changed
    db(window, "UPDATE studies SET spec_json = json_set(spec_json, '$.flow_options', json('[\"--x\"]'))")
    window.refresh()
    assert lists(core) == 3                                              # the study's Flow options changed
    db(window, "INSERT INTO init_reviews VALUES (9, 12, 'accepted')")
    window.refresh()
    assert lists(core) == 4                                              # another decision on the deck
    later(monkeypatch, 61)
    window.refresh()
    assert lists(core) == 5                                              # and at least every WAITING_TTL
    assert contracts(core) >= lists(core)                                # Core's contract read again each time


def test_the_fingerprint_follows_a_symlinked_main_file_and_counts_every_entry(window, monkeypatch, tmp_path):
    from arsnt_studio import backend
    core = core_answers(window, monkeypatch, [AGAIN])
    shared, deck = tmp_path / 'shared', tmp_path / 'deck'
    shared.mkdir()
    deck.mkdir()
    (shared / 'SPE1.DATA').write_text('INCLUDE PROPS.INC /')
    (shared / 'PROPS.INC').write_text('a')
    (deck / 'SPE1.DATA').symlink_to(shared / 'SPE1.DATA')           # Core reads the real file's folder
    db(window, "INSERT INTO files(id, path, sha256, size_bytes) VALUES (912, ?, 'x', 1)", str(deck / 'SPE1.DATA'))
    db(window, 'UPDATE decks SET deck_file_id = 912 WHERE id = 12')
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    assert lists(core) == 1
    (shared / 'PROPS.INC').write_text('changed')
    window.refresh()
    assert lists(core) == 2
    for i in range(30):                                                  # folders without a file to read
        (deck / f'empty{i:02}').mkdir()
    monkeypatch.setattr(backend, 'WAITING_SCAN', 20)
    with sqlite3.connect(window.ws.database) as con:
        con.row_factory = sqlite3.Row
        assert window.reader._fingerprint(con, [{'id': 12}])[-1] == 'capped'


def test_the_fingerprint_follows_symlinked_includes_and_stops_at_its_cap(window, monkeypatch, tmp_path):
    from arsnt_studio import backend
    core = core_answers(window, monkeypatch, [AGAIN])
    deck = tmp_path / 'deck'
    shared = tmp_path / 'shared'
    deck.mkdir()
    shared.mkdir()
    (deck / 'SPE1.DATA').write_text('INCLUDE include/PROPS.INC /')
    (shared / 'PROPS.INC').write_text('a')
    (deck / 'include').symlink_to(shared, target_is_directory=True)
    (shared / 'loop').symlink_to(shared, target_is_directory=True)    # a loop is walked once
    db(window, "INSERT INTO files(id, path, sha256, size_bytes) VALUES (912, ?, 'x', 1)", str(deck / 'SPE1.DATA'))
    db(window, 'UPDATE decks SET deck_file_id = 912 WHERE id = 12')
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    assert lists(core) == 1
    (shared / 'PROPS.INC').write_text('changed')
    window.refresh()
    assert lists(core) == 2                                              # an include behind a symlink changed
    monkeypatch.setattr(backend, 'WAITING_SCAN', 1)
    window.refresh()
    n = lists(core)
    (shared / 'PROPS.INC').write_text('changed again, past the cap')
    window.refresh()
    assert lists(core) == n                                              # past the cap: not looked at
    later(monkeypatch, 61)
    window.refresh()
    assert lists(core) == n + 1                                          # WAITING_TTL decides


def test_studio_reads_only_the_init_reviews_column_the_contract_declares(window, monkeypatch):
    core_answers(window, monkeypatch, [AGAIN])
    db(window, 'ALTER TABLE init_reviews DROP COLUMN decision')
    select_pending(window, 12)
    assert window.board_fresh and window.review_eligibility().approve


def test_an_older_core_or_none_leaves_the_board_as_before(window, monkeypatch):
    core = core_answers(window, monkeypatch, [AGAIN], contract='contract-1-current.json')
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    assert lists(core) == 0 and 12 not in [r['core_id'] for r in window.pending_review_rows]
    n = contracts(core)
    window.refresh()
    assert contracts(core) == n                                          # its contract isn't read every refresh
    assert 10 in [r['core_id'] for r in window.pending_review_rows] and window.board_fresh
    from arsnt_studio import backend
    monkeypatch.setattr(backend.shutil, 'which', lambda _: None)        # no Core program: Studio reads the board
    window.reader.contract = window.reader._waiting = None
    window.refresh()
    assert window.board_fresh and 12 not in [r['core_id'] for r in window.pending_review_rows]


@pytest.mark.parametrize('failure', ['exit', 'no decks', 'no since', 'contract', 'timeout'])
def test_core_failing_keeps_the_board_it_showed_and_marks_it_stale(window, monkeypatch, failure):
    import subprocess

    from arsnt_studio import backend
    core = core_answers(window, monkeypatch, [AGAIN])
    select_pending(window, 12)
    assert 12 in [r['core_id'] for r in window.pending_review_rows]
    clock = {'now': backend.time.monotonic() + 61}
    monkeypatch.setattr(backend.time, 'monotonic', lambda: clock['now'])
    if failure == 'exit':
        core['returncode'] = 1
    elif failure == 'no decks':
        core['answer'] = {}
    elif failure == 'no since':
        core['answer'] = {'decks': [{'id': 12, 'name': 'SPE1', 'was': 'tester'}]}
    elif failure == 'contract':
        core['contract_fails'] = True
    else:
        def slow(command, kwargs):                                       # Core takes the whole timeout
            clock['now'] += kwargs['timeout']
            raise subprocess.TimeoutExpired(command, kwargs['timeout'])
        core['during'] = slow
    window.refresh()
    assert not window.board_fresh and 'Core could not list what waits for review' in window.stale_reason
    assert {'exit': 'database is locked', 'no decks': 'no list of decks', 'no since': 'each with an id and a since',
            'contract': 'unsupported contract', 'timeout': 'no answer in 30 s'}[failure] in window.stale_reason
    assert 12 in [r['core_id'] for r in window.pending_review_rows]      # the board it showed, marked stale
    n = lists(core)
    window.refresh()
    assert lists(core) == n and not window.board_fresh                   # not asked again before WAITING_RETRY
    core['returncode'], core['answer'], core['contract_fails'], core['during'] = 0, None, False, None
    clock['now'] += 16                                                   # counted from the failure, not the ask
    window.refresh()
    assert lists(core) == n + 1 and window.board_fresh


def test_a_repointed_config_is_not_asked_about_this_workspace(window, monkeypatch, tmp_path):
    import shutil
    from pathlib import Path
    core = core_answers(window, monkeypatch, [AGAIN])
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    n = lists(core)
    other = tmp_path / 'other.db'                                        # another workspace, with a deck #12 too
    shutil.copy(window.ws.database, other)
    config = Path(window.ws.config)
    config.write_text(config.read_text().replace(str(window.ws.database), str(other)))
    later(monkeypatch, 61)
    window.refresh()
    assert lists(core) == n and not window.board_fresh and 'paths changed' in window.stale_reason


def test_a_config_repointed_while_core_runs_discards_its_answer(window, monkeypatch, tmp_path):
    import shutil
    from pathlib import Path
    core = core_answers(window, monkeypatch, [AGAIN])
    other = tmp_path / 'other.db'
    shutil.copy(window.ws.database, other)
    config = Path(window.ws.config)
    text = config.read_text()
    core['during'] = lambda *_: config.write_text(text.replace(str(window.ws.database), str(other)))
    window.tabs.setCurrentWidget(window.reviews_page)
    window.refresh()
    assert lists(core) == 1 and not window.board_fresh and 'paths changed' in window.stale_reason
    assert window.reader._waiting is None                                # nothing kept from that answer
