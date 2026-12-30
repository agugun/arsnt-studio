"""Headless Qt smoke tests with synthetic data, not engineering validation."""
import json
import sqlite3
import sys
import pytest
from arsnt_studio.app import Studio
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QDesktopServices


READY_INVENTORY = {'ready': {'fluid': True}, 'issues': [], 'datasets': {}, 'all_ready': True}


def open_studio(qtbot, workspace):
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(workspace.config))
    window.show()
    return window


def test_disconnected_window(qtbot):
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.show()
    assert window.tabs.count() == 11          # with the workflow graph (#29) and Readiness (#284)
    assert not window.loaded_data.check.isEnabled()
    assert not window.open_folder.isEnabled()
    assert not window.copy_prompt.isEnabled()


def test_board_refresh_and_document_open(qtbot, workspace, monkeypatch):
    before = workspace.database.read_bytes()
    window = open_studio(qtbot, workspace)
    assert window.selector.currentText() == 'SPE1'
    assert window.workflow.rowCount() == 2
    assert window.workflow.item(0, 0).text() == 'data'
    assert window.requests.rowCount() == 1
    assert window.requests.item(0, 4).text() == 'PVT'
    assert window.events.rowCount() == 1
    assert 'SPE1' in window.handover.toPlainText()
    assert window.copy_prompt.isEnabled()
    window.refresh()
    assert workspace.database.read_bytes() == before

    doc = window.folder / 'report.txt'
    doc.write_text('Synthetic report', encoding='utf-8')
    window.tabs.setCurrentIndex(3)
    qtbot.waitUntil(lambda: window.model.index(str(doc)).isValid(), timeout=5000)
    window.tree.setCurrentIndex(window.model.index(str(doc)))
    opened = []
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()) or True)
    window.launch_file()
    window.launch_folder()
    assert opened == [str(doc), f'{window.folder.as_posix()}/']


def test_switch_study_clears_inventory(qtbot, workspace):
    second = workspace.file_store / 'studies' / 'OTHER'
    second.mkdir()
    with sqlite3.connect(workspace.database) as con:
        con.execute('INSERT INTO studies VALUES(2,?,?,?,?,?)', ('OTHER','active',str(second),'Other fixture','{}'))
    window = open_studio(qtbot, workspace)
    window.selector.setCurrentIndex(window.selector.findData(1))
    window.loaded_data.show_result(READY_INVENTORY)
    assert window.requests.rowCount() == 1
    assert [(window.feedback.item(i, 0).text(), window.feedback.item(i, 7).text())
            for i in range(window.feedback.rowCount())] == [('1', 'Reviewer'), ('2', 'Modeler'), ('6', 'Modeler')]
    window.selector.setCurrentIndex(window.selector.findData(2))
    assert window.selector.currentText() == 'OTHER'
    assert window.requests.rowCount() == 0
    assert window.feedback.rowCount() == 0
    assert window.events.rowCount() == 0
    assert window.loaded_data.readiness.rowCount() == 0
    assert window.folder == second
    assert 'PVT' not in window.handover.toPlainText()


def test_stale_board_disables_actions_and_recovers(qtbot, workspace, monkeypatch):
    window = open_studio(qtbot, workspace)
    original = window.reader.snapshot
    def unavailable(_):
        raise sqlite3.OperationalError('database busy')
    monkeypatch.setattr(window.reader, 'snapshot', unavailable)
    window.refresh()
    assert 'STALE' in window.summary.text()
    assert not window.copy_prompt.isEnabled()
    assert not window.loaded_data.check.isEnabled()
    assert not window.open_file.isEnabled()
    assert not window.handover.toPlainText()
    monkeypatch.setattr(window.reader, 'snapshot', original)
    window.refresh()
    assert window.copy_prompt.isEnabled()
    assert window.loaded_data.check.isEnabled()
    assert 'SPE1' in window.summary.text()


def test_empty_workspace(qtbot, workspace):
    window = open_studio(qtbot, workspace)
    with sqlite3.connect(workspace.database) as con:
        con.execute('DELETE FROM studies')
    window.reload()
    assert window.selector.count() == 0
    assert window.workflow.rowCount() == 0
    assert window.statusBar().currentMessage() == 'Connected — no studies'
    assert not window.copy_prompt.isEnabled()
    assert not window.open_folder.isEnabled()


def test_invalid_database_leaves_studio_disconnected(qtbot, workspace, monkeypatch):
    invalid = b'not a database'
    workspace.database.write_bytes(invalid)
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(args[1:]))
    window = open_studio(qtbot, workspace)
    assert warnings and warnings[0][0] == 'Connection failed'
    assert 'not a database' in warnings[0][1]
    assert window.reader is None
    assert not window.copy_prompt.isEnabled()
    assert workspace.database.read_bytes() == invalid


def test_sqlite_exclusive_lock_stales_board_then_recovers(qtbot, workspace):
    window = open_studio(qtbot, workspace)
    before = workspace.database.read_bytes()
    lock = sqlite3.connect(workspace.database, isolation_level=None)
    try:
        lock.execute('BEGIN EXCLUSIVE')
        window.refresh()
        assert 'database is locked' in window.statusBar().currentMessage()
        assert not window.board_fresh
        assert not window.loaded_data.check.isEnabled()
        assert not window.raw_inbox.check.isEnabled()
        assert not window.handover.toPlainText()
    finally:
        lock.close()
    window.refresh()
    assert window.board_fresh
    assert window.copy_prompt.isEnabled()
    assert workspace.database.read_bytes() == before


def test_inventory_finishing_while_board_is_stale(qtbot, workspace, monkeypatch):
    window = open_studio(qtbot, workspace)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    monkeypatch.setattr(window.reader, 'inventory_command', lambda study, **_: (sys.executable, []))
    start = QProcess.start
    inventory = json.dumps({'ready': {'fluid': True}, 'issues': [], 'datasets': {}, 'all_ready': True})

    def start_inventory(process):
        start(process, sys.executable, ['-c', f'input(); print({inventory!r})'])

    monkeypatch.setattr(QProcess, 'start', start_inventory)
    window.loaded_data.check.click()
    process = window.process
    qtbot.waitUntil(lambda: process.state() == QProcess.Running)

    missing = workspace.database.with_suffix('.missing')
    workspace.database.rename(missing)
    try:
        window.refresh()
        assert not window.board_fresh
        process.write(b'finish\n')
        qtbot.waitUntil(lambda: window.process is None)
    finally:
        missing.rename(workspace.database)

    assert 'board became stale' in window.loaded_data.note.text()
    assert window.loaded_data.readiness.rowCount() == 0
    assert not window.loaded_data.check.isEnabled()
    window.refresh()
    assert window.loaded_data.check.isEnabled()


def test_unsupported_schema_after_connect_marks_snapshot_stale(qtbot, workspace):
    window = open_studio(qtbot, workspace)
    window.loaded_data.show_result(READY_INVENTORY)
    with sqlite3.connect(workspace.database) as con:
        con.execute('PRAGMA user_version = 30')
    window.refresh()
    assert 'STALE' in window.summary.text()
    assert 'Unsupported ARSNT database schema 30' in window.statusBar().currentMessage()
    assert not window.loaded_data.check.isEnabled()
    assert window.loaded_data.readiness.rowCount() == 0


def test_supported_schema_26_after_connect_refreshes_read_only(qtbot, workspace):
    window = open_studio(qtbot, workspace)
    # Simulate Core's additive schema-26 migration; Studio must not migrate.
    with sqlite3.connect(workspace.database) as con:
        con.execute("ALTER TABLE res_model_versions ADD COLUMN rock_selector TEXT NOT NULL "
                    "DEFAULT 'PVTNUM' CHECK (rock_selector IN ('PVTNUM','ROCKNUM'))")
        con.execute('CREATE INDEX res_rock_selector ON res_model_versions(rock_selector)')
        con.execute('PRAGMA user_version = 26')
    before = workspace.database.read_bytes()
    window.refresh()
    assert window.board_fresh
    assert 'STALE' not in window.summary.text()
    assert 'SPE1' in window.summary.text()
    assert window.loaded_data.check.isEnabled()
    assert workspace.database.read_bytes() == before


@pytest.mark.parametrize('schema', [27, 28, 29])
def test_supported_schema_27_to_29_after_connect_refreshes_read_only(qtbot, workspace, schema):
    window = open_studio(qtbot, workspace)
    # Synthetic board fixture; actual Core fresh and upgraded databases are
    # verified in tests/test_m5_live_core_pair.py.
    with sqlite3.connect(workspace.database) as con:
        con.execute(f'PRAGMA user_version = {schema}')
    before = workspace.database.read_bytes()
    window.refresh()
    assert window.board_fresh
    assert 'STALE' not in window.summary.text()
    assert 'SPE1' in window.summary.text()
    assert window.loaded_data.check.isEnabled()
    assert workspace.database.read_bytes() == before


def test_inventory_preflight_error_clears_previous_observation(qtbot, workspace, monkeypatch):
    window = open_studio(qtbot, workspace)
    window.loaded_data.show_result(READY_INVENTORY)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)

    def unsupported(*_, **__):
        raise ValueError('Unsupported ARSNT CLI (arsnt 1.2.0).')

    monkeypatch.setattr(window.reader, 'inventory_command', unsupported)
    window.loaded_data.check.click()
    assert window.loaded_data.readiness.rowCount() == 0
    assert 'Unsupported ARSNT CLI' in window.loaded_data.note.text()
    assert window.process is None


def test_inventory_refuses_board_that_became_stale_during_confirmation(qtbot, workspace, monkeypatch):
    window = open_studio(qtbot, workspace)
    checks = []
    monkeypatch.setattr(window.reader, 'inventory_command', lambda *args, **kwargs: checks.append(args))

    def confirm(*_):
        window.mark_stale('database unavailable')
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, 'question', confirm)
    window.loaded_data.check.click()
    assert not checks
    assert window.process is None


def test_inbox_findings_are_grouped_and_independent(qtbot, workspace, monkeypatch):
    window = open_studio(qtbot, workspace)
    window.loaded_data.show_result(READY_INVENTORY)
    inbox = window.raw_inbox
    assert inbox.note.text().startswith('Not checked')
    assert inbox.readiness.rowCount() == 0
    assert inbox.datasets is None
    findings = [
        {'modeler': 'geo', 'severity': 'required', 'item': 'tops', 'message': 'Core reports missing tops'},
        {'modeler': 'data', 'severity': 'warning', 'item': 'deck', 'message': 'Core found a deck'},
        {'modeler': 'geo', 'severity': 'decision', 'item': 'grid', 'message': 'Core requests grid limits'},
    ]
    result = {'ready': {'fluid': False}, 'issues': findings, 'datasets': {}, 'all_ready': False, 'loaded': False}
    document = json.dumps(result)

    def command(study, *, raw_inbox):
        assert study == 'SPE1' and raw_inbox
        return sys.executable, ['-c', f'print({document!r}); raise SystemExit(2)']

    monkeypatch.setattr(window.reader, 'inventory_command', command)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    inbox.check.click()
    qtbot.waitUntil(lambda: inbox.observed)
    assert inbox.note.text().startswith('Raw inbox checked at')
    assert [inbox.readiness.item(i, 1).text() for i in range(4)] == ['Not ready', 'Unknown', 'Unknown', 'Unknown']
    assert inbox.findings.topLevelItemCount() == 2
    geo = inbox.findings.topLevelItem(0)
    assert geo.text(0) == 'geo' and geo.childCount() == 2
    assert [geo.child(i).text(2) for i in range(2)] == [findings[0]['message'], findings[2]['message']]
    assert inbox.findings.topLevelItem(1).child(0).text(2) == findings[1]['message']
    assert window.loaded_data.readiness.item(0, 1).text() == 'Ready'

    monkeypatch.setattr(window.reader, 'inventory_command',
                        lambda *_, **__: (sys.executable, ['-c', 'raise SystemExit(1)']))
    inbox.check.click()
    qtbot.waitUntil(lambda: window.process is None)
    assert inbox.note.text().startswith('Unknown.')
    assert inbox.findings.topLevelItemCount() == 0
    assert inbox.readiness.rowCount() == 0
    assert window.loaded_data.readiness.item(0, 1).text() == 'Ready'


def test_inflight_inbox_result_is_discarded_when_switching_study(qtbot, workspace, monkeypatch):
    second = workspace.file_store / 'studies' / 'OTHER'
    second.mkdir()
    with sqlite3.connect(workspace.database) as con:
        con.execute('INSERT INTO studies VALUES(2,?,?,?,?,?)', ('OTHER', 'active', str(second), 'Other', '{}'))
    window = open_studio(qtbot, workspace)
    window.selector.setCurrentIndex(window.selector.findText('SPE1'))
    payload = json.dumps({**READY_INVENTORY, 'loaded': False})
    monkeypatch.setattr(window.reader, 'inventory_command', lambda *_, **__: (
        sys.executable, ['-c', f'input(); print({payload!r})'],
    ))
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    window.raw_inbox.check.click()
    process = window.process
    qtbot.waitUntil(lambda: process.state() == QProcess.Running)
    assert not window.loaded_data.check.isEnabled()
    window.selector.setCurrentIndex(window.selector.findText('OTHER'))
    window.selector.setCurrentIndex(window.selector.findText('SPE1'))
    process.write(b'finish\n')
    qtbot.waitUntil(lambda: window.process is None)
    assert window.raw_inbox.note.text().startswith('Not checked')
    assert window.raw_inbox.readiness.rowCount() == 0
    assert window.loaded_data.check.isEnabled()


def test_catalog_opens_only_selected_local_artifact(qtbot, artifact_workspace, monkeypatch):
    window = open_studio(qtbot, artifact_workspace)
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()) or True)
    window.tabs.setCurrentWidget(window.artifact_page)
    assert window.artifact_table.rowCount() == 7
    assert not window.open_artifact.isEnabled()
    window.artifact_table.selectRow(5)
    assert not window.open_artifact.isEnabled()
    window.artifact_table.selectRow(0)
    assert window.open_artifact.isEnabled()
    window.refresh()
    assert window.selected_artifact() == window.catalog[0]
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.No)
    window.open_artifact.click()
    assert not opened

    prompts = []
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: prompts.append(args[-1]) or QMessageBox.Yes)
    window.open_artifact.click()
    assert opened == [window.catalog[0].path]
    assert 'predates a recorded workflow change' in prompts[0]
    window.artifact_table.selectRow(3)
    window.open_artifact.click()
    assert opened[-1] == f'{window.catalog[3].path}/'

    window.mark_stale('database unavailable')
    assert not window.open_artifact.isEnabled()


def test_catalog_rechecks_containment_after_confirmation(qtbot, artifact_workspace, monkeypatch, tmp_path):
    from pathlib import Path

    window = open_studio(qtbot, artifact_workspace)
    window.tabs.setCurrentWidget(window.artifact_page)
    window.artifact_table.selectRow(0)
    outside = tmp_path / 'outside.html'
    outside.write_text('fixture')
    path = Path(window.selected_artifact().path)
    warnings = []
    opened = []

    def confirm(*_):
        path.unlink()
        path.symlink_to(outside)
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, 'question', confirm)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(args[-1]))
    monkeypatch.setattr(QDesktopServices, 'openUrl', opened.append)
    window.open_artifact.click()
    assert warnings == ['Outside workspace scope']
    assert not opened


def test_collaboration_displays_history_and_threads(qtbot, collaboration_workspace):
    window = open_studio(qtbot, collaboration_workspace)
    assert window.requests.rowCount() == 1
    window.request_filter.setCurrentIndex(1)
    assert window.requests.rowCount() == 2
    assert window.requests.item(1, 5).text() == 'resolved'
    assert window.requests.item(1, 6).text() == 'Filed sample'

    window.tabs.setCurrentWidget(window.feedback_page)
    assert window.feedback.rowCount() == 4
    window.feedback.selectRow(0)
    assert window.review_thread.isReadOnly()
    assert 'Modeler replied' in window.review_thread.toPlainText()
    window.refresh()
    assert window.review_thread_id == 1
    assert 'First reply' in window.review_thread.toPlainText()
    window.feedback_filter.setCurrentIndex(1)
    window.feedback.selectRow(2)
    assert window.feedback.item(2, 8).text() == 'addressed'
    assert 'Fixture resolution' in window.review_thread.toPlainText()
    window.feedback_filter.setCurrentIndex(0)
    assert not window.review_thread.toPlainText()

    window.tabs.setCurrentWidget(window.reviews_page)
    assert window.pending_reviews.rowCount() == 3
    assert [window.pending_reviews.item(i, 4).text() for i in range(3)] == ['102', '10', '9']


def test_copy_handover_uses_review_metadata_and_rejects_stale_view(qtbot, collaboration_workspace):
    window = open_studio(qtbot, collaboration_workspace)
    window.tabs.setCurrentWidget(window.handover_page)
    assert window.copy_prompt.isEnabled()
    expected = window.handover.toPlainText()
    assert '"version_id": 102' in expected
    assert 'Review PVT' not in expected and 'Filed sample' not in expected
    window.copy_prompt.click()
    assert QApplication.clipboard().text() == expected

    window.mark_stale('database unavailable')
    QApplication.clipboard().setText('kept')
    assert not window.copy_prompt.isEnabled()
    assert not window.handover.toPlainText()
    window.copy_prompt.click()
    assert QApplication.clipboard().text() == 'kept'


def test_resinsight_docks_project_tree_and_property_editor(qtbot, collaboration_workspace):
    window = open_studio(qtbot, collaboration_workspace)
    assert window.project_dock.isVisible()
    assert window.property_dock.isVisible()
    assert window.info_dock.isVisible()
    assert window.readonly_badge.text() == 'READ-ONLY'
    assert window.state_badge.text() == 'Connected'

    # Project Tree -> Tab bidirectional navigation (including Data Readiness sub-tabs)
    raw_inbox_node = window._nav_items[(2, 1)]
    window.project_tree.setCurrentItem(raw_inbox_node)
    assert window.tabs.currentIndex() == 2
    assert window.data_tabs.currentIndex() == 1

    window.tabs.setCurrentIndex(4)
    assert window.project_tree.currentItem() is window._nav_items[(4, None)]

    # Property Editor reflects Study and dynamically inspects selected row
    window.tabs.setCurrentIndex(0)
    window.workflow.selectRow(0)
    top_groups = [window.property_tree.topLevelItem(i).text(0)
                  for i in range(window.property_tree.topLevelItemCount())]
    assert top_groups == ['Workflow Task', 'Study', 'Workspace']
    selected_group = window.property_tree.topLevelItem(0)
    assert selected_group.child(0).text(0) == 'Task'
    assert selected_group.child(0).text(1) == 'data'

    # Feedback selection persists in Property Editor across refresh
    window.tabs.setCurrentWidget(window.feedback_page)
    window.feedback.selectRow(0)
    assert window.property_tree.topLevelItem(0).text(0) == 'Review Feedback'
    window.refresh()
    assert window.property_tree.topLevelItem(0).text(0) == 'Review Feedback'

    # Theme switching and layout reset
    window.set_theme('dark')
    assert window.theme_name == 'dark'
    assert window.dark_theme_action.isChecked()
    window.set_theme('light')
    assert window.theme_name == 'light'
    assert window.light_theme_action.isChecked()

    window.project_dock.setVisible(False)
    window._apply_default_layout()
    assert window.project_dock.isVisible()

    # Toolbar actions respect stale state
    window.mark_stale('lock')
    assert window.state_badge.text() == 'STALE'
    assert not window.read_loaded_action.isEnabled()
    assert not window.check_inbox_action.isEnabled()
    assert not window.copy_handover_action.isEnabled()
    assert not window.open_folder_action.isEnabled()


def test_unified_reviews_page_interactive_controls(qtbot, collaboration_workspace, monkeypatch):
    window = open_studio(qtbot, collaboration_workspace)
    window.tabs.setCurrentWidget(window.reviews_page)
    assert window.pending_reviews.rowCount() == 3
    assert window.feedback.rowCount() == 4
    assert not window.add_review_comment_btn.isEnabled()
    assert not window.approve_review_btn.isEnabled()
    assert not window.send_reply_btn.isEnabled()

    # Selecting a Model QC pending review enables comment, approve, reject, embedded workbench, and CLI copy
    window.pending_reviews.selectRow(0)
    assert window.add_review_comment_btn.isEnabled()
    assert window.approve_review_btn.isEnabled()
    assert window.reject_review_btn.isEnabled()
    assert window.open_workbench_btn.isEnabled()
    assert window.copy_workbench_cmd_btn.isEnabled()
    window.copy_workbench_cmd_btn.click()
    assert 'review open fluid 102' in QApplication.clipboard().text()

    # Selecting an Initial state deck row disables model-only controls but enables accept/reject
    window.pending_reviews.selectRow(1)
    assert not window.add_review_comment_btn.isEnabled()
    assert not window.open_workbench_btn.isEnabled()
    assert not window.copy_workbench_cmd_btn.isEnabled()
    assert window.approve_review_btn.isEnabled()
    assert window.reject_review_btn.isEnabled()

    # Submit a comment and a thread reply through the verified CLI hook
    calls = []
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)

    def fake_comment(kind, version_id, text, *, item=None, severity='change'):
        calls.append(('comment', kind, version_id, text, item, severity))
        return sys.executable, ['-c', 'print("Recorded comment")']

    def fake_reply(feedback_id, reply):
        calls.append(('reply', feedback_id, reply))
        return sys.executable, ['-c', 'print("Recorded reply")']

    monkeypatch.setattr(window.reader, 'review_comment_command', fake_comment)
    monkeypatch.setattr(window.reader, 'review_reply_command', fake_reply)

    window.submit_review_comment('geo', 102, 'Check layer 5 porosity', item='PORO L5', severity='change')
    qtbot.waitUntil(lambda: window.process is None)
    assert calls[-1] == ('comment', 'geo', 102, 'Check layer 5 porosity', 'PORO L5', 'change')

    window.feedback.selectRow(0)
    window.reply_input.setText('Please check W2 as well')
    assert window.send_reply_btn.isEnabled()
    window.send_reply_btn.click()
    qtbot.waitUntil(lambda: window.process is None)
    assert calls[-1] == ('reply', 1, 'Please check W2 as well')
    assert window.reply_input.text() == ''

    # Stale board disables all review controls
    window.mark_stale('database locked')
    assert not window.add_review_comment_btn.isEnabled()
    assert not window.approve_review_btn.isEnabled()
    assert not window.reject_review_btn.isEnabled()
    assert not window.open_workbench_btn.isEnabled()
    assert not window.copy_workbench_cmd_btn.isEnabled()
    assert not window.send_reply_btn.isEnabled()


def test_embedded_qc_workbench_and_approval_flow(qtbot, collaboration_workspace, monkeypatch):
    window = open_studio(qtbot, collaboration_workspace)
    window.tabs.setCurrentWidget(window.reviews_page)
    assert window.workbench_page.model_combo.count() >= 1

    fake_server_script = (
        'import sys, time\n'
        'assert sys.stdin.isatty()\n'
        'print(\'{"url": "http://127.0.0.1:45555/?version_id=102#token=tok_abc", "port": 45555, \'\n'
        '      \'"kind": "fluid", "version_id": 102, "can_decide": true}\', flush=True)\n'
        'time.sleep(30)\n'
    )
    monkeypatch.setattr(
        window.reader, 'review_workbench_command',
        lambda kind, vid, **kw: (sys.executable, ['-c', fake_server_script]),
    )

    window.pending_reviews.selectRow(0)
    window.open_workbench_btn.click()
    assert window.tabs.currentWidget() is window.workbench_page
    qtbot.waitUntil(lambda: window.workbench_page.server.active_url is not None, timeout=5000)
    assert '127.0.0.1:45555' in window.workbench_page.server.active_url
    assert 'tok_abc' not in window.info_view.toPlainText()

    window.workbench_page.stop_workbench()
    assert not window.workbench_page.server.is_running

    # Embedded human approval via Core CLI in PTY
    approve_script = (
        'import sys\n'
        'assert sys.stdin.isatty()\n'
        'assert input("Type \'approve\' to confirm: ").strip() == "approve"\n'
        'print("Approved fluid v2.")\n'
    )
    monkeypatch.setattr(
        window.reader, 'review_decision_command',
        lambda review_type, kind, target_id, action, *, comment=None, shown=None: (sys.executable, ['-c', approve_script]),
    )
    ok = window.execute_review_decision('Model QC', 'fluid', 102, 'approve', confirm_word='approve')
    assert ok is True
    assert 'Approved fluid v2.' in window.info_view.toPlainText()


def test_resinsight_handoff_for_initial_state_and_run_results(qtbot, collaboration_workspace, monkeypatch):
    window = open_studio(qtbot, collaboration_workspace)
    window.tabs.setCurrentWidget(window.reviews_page)

    calls = []

    def fake_resinsight(**kw):
        calls.append(kw)
        return sys.executable, ['-c', 'print(\'{"ok": true, "pid": 1, "spoken_summary": "Opening case in '
                                      'ResInsight: CASE.EGRID"}\')']

    monkeypatch.setattr(window.reader, 'resinsight_command', fake_resinsight)

    # Row 0 is fluid Model QC -> ResInsight button disabled; Row 1 is Initial state deck -> enabled
    window.pending_reviews.selectRow(0)
    assert not window.review_resinsight_btn.isEnabled()

    window.pending_reviews.selectRow(1)
    assert window.review_resinsight_btn.isEnabled()
    window.review_resinsight_btn.click()
    qtbot.waitUntil(lambda: window.viewer_process is None, timeout=5000)
    assert calls[-1]['deck_id'] is not None
    assert 'Opening case in ResInsight' in window.info_view.toPlainText()

    # Smart toolbar launcher triggers initial state when deck is present
    assert window.resinsight_toolbar_btn.isEnabled()
    assert window.resinsight_init_action.isEnabled()
    window.resinsight_init_action.trigger()
    qtbot.waitUntil(lambda: window.viewer_process is None, timeout=5000)
    assert len(calls) == 2


def test_workflow_per_item_actions_and_task_ai_prompt(qtbot, collaboration_workspace, monkeypatch):
    window = open_studio(qtbot, collaboration_workspace)
    window.tabs.setCurrentWidget(window.workflow_page)
    assert window.workflow.rowCount() >= 2

    # Select row 0 ('data') and verify dynamic action buttons appear
    window.workflow.selectRow(0)
    labels = [btn.text().replace('&&', '&') for btn in window.workflow_action_buttons]
    assert 'Check Raw Inbox' in labels
    assert 'Copy AI Prompt' in labels

    # Click 'Copy AI Prompt' and confirm focused task prompt lands in clipboard
    copy_btn = next(b for b in window.workflow_action_buttons if b.text() == 'Copy AI Prompt')
    copy_btn.click()
    clip = QApplication.clipboard().text()
    assert '"target_task": "data"' in clip
    assert 'Focus on workflow task "data"' in clip

    # Execute a workflow Core CLI action directly from Studio without going to cmd
    executed = []
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)

    def fake_wf(study, task, action):
        executed.append((study, task, action))
        return sys.executable, ['-c', 'print("Workflow action complete")']

    monkeypatch.setattr(window.reader, 'workflow_action_command', fake_wf)
    window.run_workflow_action('geo', 'build', 'Build geo model')
    qtbot.waitUntil(lambda: window.process is None, timeout=5000)
    assert executed == [(window.current['study']['name'], 'geo', 'build')]
    assert 'Workflow action complete' in window.info_view.toPlainText()


def test_send_workflow_prompt_reuses_existing_terminal_and_supports_console(qtbot, collaboration_workspace, monkeypatch):
    from arsnt_studio.ai_dispatch import AIClientInfo, TmuxPaneMatch
    import arsnt_studio.app as app_mod

    fake_client = AIClientInfo('antigravity', 'Antigravity CLI', sys.executable, True, True)
    monkeypatch.setattr(app_mod, 'detect_clients', lambda _ws=None: [fake_client])

    window = open_studio(qtbot, collaboration_workspace)
    # Tab bars are hidden in favor of Project Tree navigation, and AI client selector is in top toolbar
    assert window.tabs.tabBar().isHidden()
    assert window.data_tabs.tabBar().isHidden()
    assert window.ai_client_combo.parentWidget() is window.ai_toolbar
    assert window.ai_mode_combo.parentWidget() is window.ai_toolbar

    window.tabs.setCurrentWidget(window.workflow_page)
    assert window.view_title_label.text() == 'Workflow'
    window.workflow.selectRow(0)

    # Merged action: single "Send to AI" button (no separate "Open AI in Terminal")
    labels = [b.text() for b in window.workflow_action_buttons]
    assert 'Send to AI' in labels
    assert 'Open AI in Terminal' not in labels

    # 1. Default mode ("Reuse terminal") sends directly to an existing tmux pane when detected
    sent = []
    monkeypatch.setattr(
        app_mod, 'find_existing_tmux_pane',
        lambda _ws, _key: TmuxPaneMatch('arsnt-antigravity-demo:0.0', 'arsnt-antigravity-demo', True,
                                        'antigravity', str(_ws)),
    )
    monkeypatch.setattr(app_mod, 'send_prompt_to_tmux_pane',
                        lambda match, prompt: sent.append((match.pane_target, prompt)))

    send_btn = next(b for b in window.workflow_action_buttons if b.text() == 'Send to AI')
    assert send_btn.isEnabled()
    send_btn.click()
    assert len(sent) == 1
    assert sent[0][0] == 'arsnt-antigravity-demo:0.0'
    assert 'Focus on workflow task "data"' in sent[0][1]
    assert 'reused terminal (arsnt-antigravity-demo:0.0)' in window.ai_console_view.toPlainText()

    # 2. Switching to "In-Studio console" streams the turn inside the AI Console dock
    monkeypatch.setattr(
        app_mod, 'build_headless_command',
        lambda key, exe, prompt, *, continue_session=False: (
            sys.executable, ['-c', f'print("AI_ACK:" + {prompt!r}[:40])']
        ),
    )
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    idx = window.ai_mode_combo.findData('console')
    assert idx >= 0
    window.ai_mode_combo.setCurrentIndex(idx)

    send_btn = next(b for b in window.workflow_action_buttons if b.text() == 'Send to AI')
    send_btn.click()
    qtbot.waitUntil(lambda: window.ai_process is None, timeout=5000)
    console = window.ai_console_view.toPlainText()
    assert 'AI_ACK:Focus on workflow task "data"' in console
    assert '[done — refreshing study board]' in console




