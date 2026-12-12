"""Headless Qt smoke tests with synthetic data, not engineering validation."""
import json
import sqlite3
import sys
from arsnt_studio.app import Studio
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QMessageBox
from PySide6.QtGui import QDesktopServices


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
    assert window.tabs.count() == 6
    assert not window.check.isEnabled()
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
        con.execute('INSERT INTO studies VALUES(2,?,?,?,?)', ('OTHER','active',str(second),'Other fixture'))
    window = open_studio(qtbot, workspace)
    window.selector.setCurrentIndex(window.selector.findData(1))
    window.fill(window.readiness, [['fluid', 'Ready']])
    assert window.requests.rowCount() == 1
    window.selector.setCurrentIndex(window.selector.findData(2))
    assert window.selector.currentText() == 'OTHER'
    assert window.requests.rowCount() == 0
    assert window.events.rowCount() == 0
    assert window.readiness.rowCount() == 0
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
    assert not window.check.isEnabled()
    assert not window.open_file.isEnabled()
    assert not window.handover.toPlainText()
    monkeypatch.setattr(window.reader, 'snapshot', original)
    window.refresh()
    assert window.copy_prompt.isEnabled()
    assert window.check.isEnabled()
    assert 'SPE1' in window.summary.text()


def test_empty_workspace(qtbot, workspace):
    with sqlite3.connect(workspace.database) as con:
        con.execute('DELETE FROM studies')
    window = open_studio(qtbot, workspace)
    assert window.selector.count() == 0
    assert window.workflow.rowCount() == 0
    assert not window.copy_prompt.isEnabled()
    assert not window.open_folder.isEnabled()


def test_inventory_finishing_while_board_is_stale(qtbot, workspace, monkeypatch):
    window = open_studio(qtbot, workspace)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    start = QProcess.start
    inventory = json.dumps({'ready': {'fluid': True}, 'issues': [], 'datasets': {}, 'all_ready': True})

    def start_inventory(process):
        start(process, sys.executable, ['-c', f'input(); print({inventory!r})'])

    monkeypatch.setattr(QProcess, 'start', start_inventory)
    window.read_inventory()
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

    assert 'board became stale' in window.inventory_note.text()
    assert window.readiness.rowCount() == 0
    assert not window.check.isEnabled()
    window.refresh()
    assert window.check.isEnabled()
