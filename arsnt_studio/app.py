from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QProcess, QUrl, QDir, QTime
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QLabel, QPushButton, QComboBox,
    QVBoxLayout, QHBoxLayout, QTabWidget, QTableWidget, QTableWidgetItem, QPlainTextEdit,
    QFileDialog, QMessageBox, QTreeView, QFileSystemModel, QAbstractItemView, QHeaderView,
    QTreeWidget, QTreeWidgetItem, QSplitter)
from .artifacts import inspect_artifact
from .backend import Connection, StudyReader, study_folder, parse_inventory
from .collaboration import continuation_prompt


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    return table


def fill_table(table, values):
    table.setRowCount(len(values))
    for index, row in enumerate(values):
        for column, value in enumerate(row):
            text = '' if value is None else str(value)
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            table.setItem(index, column, item)
    table.resizeRowsToContents()


class DataObservation(QWidget):
    def __init__(self, *, raw_inbox: bool):
        super().__init__()
        self.raw_inbox = raw_inbox
        layout = QVBoxLayout(self)
        self.check = QPushButton('Check raw inbox…' if raw_inbox else 'Read loaded inventory…')
        layout.addWidget(self.check)
        self.note = QLabel()
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.readiness = make_table(['Modeler', 'Readiness from inbox' if raw_inbox else 'Loaded-data readiness'])
        layout.addWidget(self.readiness, 1)
        self.findings = QTreeWidget()
        self.findings.setHeaderLabels(['Modeler / item', 'Severity', 'Core finding'])
        self.findings.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        layout.addWidget(self.findings, 2)
        self.datasets = None if raw_inbox else make_table(['Dataset', 'Rows', 'Unit'])
        if self.datasets is not None:
            layout.addWidget(self.datasets, 1)
        self.clear()

    def clear(self, note='Not checked for this study.'):
        self.observed = False
        self.note.setText(note)
        fill_table(self.readiness, [])
        self.findings.clear()
        if self.datasets is not None:
            fill_table(self.datasets, [])

    def show_result(self, result):
        ready = result['ready']
        modelers = dict.fromkeys(('fluid', 'geo', 'res', 'well', *ready))
        labels = {True: 'Ready', False: 'Not ready', None: 'Unknown'}
        fill_table(self.readiness, [(name, labels[ready.get(name)]) for name in modelers])
        groups = {}
        self.findings.clear()
        for issue in result['issues']:
            name = issue['modeler']
            if name not in groups:
                groups[name] = QTreeWidgetItem(self.findings, [name])
            item = QTreeWidgetItem(groups[name], [issue['item'], issue['severity'], issue['message']])
            item.setToolTip(2, issue['message'])
        self.findings.expandAll()
        when = QTime.currentTime().toString(Qt.ISODate)
        if self.raw_inbox:
            self.note.setText(f'Raw inbox checked at {when}.')
        else:
            self.note.setText(f'Loaded inventory read at {when}. {result.get("spoken_summary", "")}'.strip())
            fill_table(self.datasets, [
                (name, dataset['rows'], dataset.get('unit')) for name, dataset in result['datasets'].items()
            ])
        self.observed = True


class Studio(QMainWindow):
    def __init__(self, config: str | None):
        super().__init__()
        self.setWindowTitle('ARSNT Studio | Development preview')
        self.resize(1250, 780)
        self.connection = None
        self.reader = None
        self.current = None
        self.board_fresh = False
        self.folder = None
        self.process = None
        self.pending_observation = None
        self.review_thread_id = None
        self.config = config
        central = QWidget(); self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        title = QLabel('ARSNT Studio'); title.setStyleSheet('font-size: 24px; font-weight: 700')
        layout.addWidget(title)
        layout.addWidget(QLabel('Reservoir simulation preparation • Read-only development preview'))
        top = QHBoxLayout(); layout.addLayout(top)
        connect = QPushButton('Open ARSNT configuration…'); connect.clicked.connect(self.choose_config); top.addWidget(connect)
        self.selector = QComboBox(); self.selector.setMinimumWidth(180); self.selector.currentIndexChanged.connect(self.refresh)
        top.addWidget(QLabel('Study')); top.addWidget(self.selector, 1)
        refresh = QPushButton('Refresh study list'); refresh.clicked.connect(self.reload); top.addWidget(refresh)
        self.path_label = QLabel('No workspace connected'); self.path_label.setTextFormat(Qt.PlainText); self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse); layout.addWidget(self.path_label)
        self.summary = QLabel('Select an ARSNT configuration to begin.'); self.summary.setTextFormat(Qt.PlainText); self.summary.setWordWrap(True); layout.addWidget(self.summary)
        self.tabs = QTabWidget(); layout.addWidget(self.tabs, 1)
        self.workflow = make_table(['Task', 'State', 'Dependencies', 'Note', 'Result (recorded)']); self.tabs.addTab(self.workflow, 'Workflow')
        request_page = QWidget()
        request_layout = QVBoxLayout(request_page)
        self.request_filter = QComboBox()
        self.request_filter.addItems(['Open requests', 'All requests'])
        self.request_filter.currentIndexChanged.connect(self.display_requests)
        request_layout.addWidget(self.request_filter)
        self.requests = make_table(['ID', 'From task', 'To task', 'Type', 'Message', 'Status', 'Resolution',
                                    'Created', 'Resolved'])
        request_layout.addWidget(self.requests)
        self.tabs.addTab(request_page, 'Agent requests')
        self.data_tabs = QTabWidget()
        self.loaded_data = DataObservation(raw_inbox=False)
        self.raw_inbox = DataObservation(raw_inbox=True)
        self.loaded_data.check.clicked.connect(lambda: self.read_data(self.loaded_data))
        self.raw_inbox.check.clicked.connect(lambda: self.read_data(self.raw_inbox))
        self.data_tabs.addTab(self.loaded_data, 'Loaded inventory')
        self.data_tabs.addTab(self.raw_inbox, 'Raw inbox')
        self.tabs.addTab(self.data_tabs, 'Data readiness')
        work = QWidget(); wl = QVBoxLayout(work)
        bar = QHBoxLayout(); wl.addLayout(bar)
        self.open_folder = QPushButton('Open study folder'); self.open_folder.clicked.connect(self.launch_folder); bar.addWidget(self.open_folder)
        self.open_file = QPushButton('Open selected document…'); self.open_file.clicked.connect(self.launch_file); bar.addWidget(self.open_file)
        bar.addStretch()
        wl.addWidget(QLabel('Study directory, including files and outputs located within it. External artifacts are not indexed yet.'))
        self.model = QFileSystemModel(self); self.model.setReadOnly(True); self.model.setResolveSymlinks(False)
        self.model.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot)
        self.tree = QTreeView(); self.tree.setModel(self.model); self.tree.setVisible(False); self.tree.setColumnWidth(0, 400); wl.addWidget(self.tree)
        self.tabs.addTab(work, 'Workspace & outputs')
        self.events = make_table(['At', 'Task', 'Event', 'Actor', 'Detail']); self.tabs.addTab(self.events, 'Activity')
        self.feedback_page = QWidget()
        feedback_layout = QVBoxLayout(self.feedback_page)
        self.feedback_filter = QComboBox()
        self.feedback_filter.addItems(['Open feedback', 'All feedback'])
        self.feedback_filter.currentIndexChanged.connect(self.refresh)
        feedback_layout.addWidget(self.feedback_filter)
        thread_splitter = QSplitter(Qt.Vertical)
        self.feedback = make_table(['ID', 'Modeler', 'Model', 'Version ID', 'Severity', 'Item', 'Comment',
                                    'Waiting on', 'Status'])
        self.feedback.setSelectionMode(QAbstractItemView.SingleSelection)
        self.feedback.itemSelectionChanged.connect(self.select_thread)
        thread_splitter.addWidget(self.feedback)
        self.review_thread = QPlainTextEdit()
        self.review_thread.setReadOnly(True)
        self.review_thread.setPlaceholderText('Select feedback to read its recorded thread.')
        thread_splitter.addWidget(self.review_thread)
        feedback_layout.addWidget(thread_splitter)
        self.tabs.addTab(self.feedback_page, 'Review feedback')
        self.pending_reviews = make_table(['Review', 'Kind', 'Name', 'Version', 'Core ID', 'State'])
        self.tabs.addTab(self.pending_reviews, 'Pending reviews')
        self.artifact_page = QWidget()
        artifact_layout = QVBoxLayout(self.artifact_page)
        self.open_artifact = QPushButton('Open selected artifact…')
        self.open_artifact.clicked.connect(self.launch_artifact)
        artifact_layout.addWidget(self.open_artifact)
        self.artifact_note = QLabel('Select a study to view its recorded artifacts.')
        artifact_layout.addWidget(self.artifact_note)
        self.artifact_table = make_table(['Type', 'Core reference', 'Availability', 'Recorded path'])
        self.artifact_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.artifact_table.itemSelectionChanged.connect(self.update_artifact_action)
        artifact_layout.addWidget(self.artifact_table)
        self.catalog = []
        self.tabs.addTab(self.artifact_page, 'Artifacts')
        self.handover = QPlainTextEdit(); self.handover.setReadOnly(True)
        self.handover_page = QWidget()
        hl = QVBoxLayout(self.handover_page)
        hl.addWidget(QLabel('Review the prompt before copying it into your configured ARSNT client.'))
        hl.addWidget(self.handover)
        self.copy_prompt = QPushButton('Copy continuation prompt')
        self.copy_prompt.clicked.connect(self.copy_handover)
        hl.addWidget(self.copy_prompt)
        self.tabs.addTab(self.handover_page, 'AI handover')
        self.tabs.currentChanged.connect(self.refresh_detail_tab)
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(5000)
        self.statusBar().showMessage('Disconnected')
        self.set_actions(False)
        if config: QTimer.singleShot(0, lambda: self.connect_config(config))

    def set_actions(self, active):
        active = active and self.board_fresh
        self.copy_prompt.setEnabled(active and bool(self.handover.toPlainText()))
        for observation in (self.loaded_data, self.raw_inbox):
            observation.check.setEnabled(active and self.process is None)
        self.open_folder.setEnabled(active and self.folder is not None)
        self.open_file.setEnabled(active and self.folder is not None)
        self.update_artifact_action()

    def refresh_detail_tab(self, _index):
        if self.tabs.currentWidget() in (self.artifact_page, self.feedback_page, self.pending_reviews, self.handover_page):
            self.refresh()

    def copy_handover(self):
        if self.board_fresh and self.handover.toPlainText():
            QApplication.clipboard().setText(self.handover.toPlainText())

    def display_requests(self, *_):
        history = self.current['request_history'] if self.current else []
        all_requests = self.request_filter.currentIndex() == 1
        fill_table(self.requests, [
            [row[key] for key in ('id', 'from_task', 'to_task', 'kind', 'message', 'status',
                                  'resolution', 'created_at', 'resolved_at')]
            for row in history if all_requests or row['status'] == 'open'
        ])

    def select_thread(self):
        selected = self.feedback.selectedItems()
        self.review_thread_id = int(self.feedback.item(selected[0].row(), 0).text()) if selected else None
        if self.board_fresh and self.tabs.currentWidget() is self.feedback_page:
            self.refresh()

    def display_feedback(self, snapshot):
        reviews = snapshot.get('reviews')
        if reviews is None:
            feedback = [
                {**row, 'waiting_on': 'Modeler' if row['waits_on_modeler'] else 'Reviewer', 'status': 'open'}
                for row in snapshot.get('open_feedback', [])
            ]
        else:
            all_feedback = self.feedback_filter.currentIndex() == 1
            feedback = [row for row in reviews['feedback'] if all_feedback or row['status'] == 'open']
        keys = ('id', 'model_kind', 'model_name', 'version_id', 'severity', 'item', 'comment', 'waiting_on', 'status')
        self.feedback.blockSignals(True)
        self.feedback.clearSelection()
        fill_table(self.feedback, [[row[key] for key in keys] for row in feedback])
        for index, row in enumerate(feedback):
            if row['id'] == self.review_thread_id:
                self.feedback.selectRow(index)
                if reviews is not None:
                    self.display_thread(row, reviews['messages'])
                break
        else:
            self.review_thread_id = None
            self.review_thread.clear()
        self.feedback.blockSignals(False)

    def display_thread(self, feedback, messages):
        sections = [f"{feedback['created_at']}  {feedback['reviewer']} (reviewer)\n{feedback['comment']}"]
        sections.extend(f"{row['created_at']}  {row['author']} ({row['author_role']}, {row['kind']})\n{row['body']}"
                        for row in messages)
        if feedback['response'] and not any(row['kind'] == 'answer' for row in messages):
            sections.append(f"Recorded response\n{feedback['response']}")
        text = '\n\n'.join(sections)
        if self.review_thread.toPlainText() != text:
            self.review_thread.setPlainText(text)

    def display_pending_reviews(self, reviews):
        models = [['Model QC', row['kind'], row['model_name'], row['version'], row['version_id'], 'QC ready']
                  for row in reviews['pending_models']]
        decks = [['Initial state', 'deck', row['name'], None, row['id'], 'Awaiting decision']
                 for row in reviews['pending_decks']]
        fill_table(self.pending_reviews, models + decks)

    def clear_collaboration(self):
        self.review_thread_id = None
        self.display_requests()
        self.display_feedback({})
        fill_table(self.pending_reviews, [])
        self.handover.clear()

    def selected_artifact(self):
        selected = self.artifact_table.selectedItems()
        if selected and selected[0].row() < len(self.catalog):
            return self.catalog[selected[0].row()]
        return None

    def update_artifact_action(self):
        artifact = self.selected_artifact()
        selected = self.artifact_table.selectedItems()
        available = selected and self.artifact_table.item(selected[0].row(), 2).text() in {
            'Available', 'Stale reference',
        }
        self.open_artifact.setEnabled(bool(self.board_fresh and artifact and available))

    def display_artifacts(self, artifacts):
        previous = self.selected_artifact()
        self.artifact_table.blockSignals(True)
        self.artifact_table.clearSelection()
        self.catalog = artifacts
        values = []
        for artifact in artifacts:
            state, _ = inspect_artifact(self.connection.file_store, self.current['study']['folder'], artifact)
            values.append([artifact.kind, artifact.reference, state, artifact.path])
        fill_table(self.artifact_table, values)
        if previous in artifacts:
            self.artifact_table.selectRow(artifacts.index(previous))
        self.artifact_table.blockSignals(False)
        self.artifact_note.setText('' if artifacts else 'No artifacts recorded for this study.')
        self.artifact_note.setVisible(not artifacts)
        self.update_artifact_action()

    def choose_config(self):
        filename, _ = QFileDialog.getOpenFileName(self, 'Select existing ARSNT configuration', str(Path.home()), 'TOML (*.toml)')
        if filename: self.connect_config(filename)

    def connect_config(self, config):
        if self.process is not None:
            QMessageBox.warning(self, 'CLI active', 'Finish the active data check before switching workspace.'); return
        try:
            conn = Connection.load(Path(config)); reader = StudyReader(conn); studies = reader.list_studies()
        except Exception as exc:
            QMessageBox.warning(self, 'Connection failed', str(exc)); return
        self.connection, self.reader = conn, reader
        self.path_label.setText(str(conn.config)); self.current = None; self.board_fresh = False; self.folder = None; self.reset_observations()
        self.clear_collaboration()
        self.display_artifacts([])
        self.populate(studies)

    def populate(self, studies):
        old = self.selector.currentData() if self.current is not None else None
        self.selector.blockSignals(True); self.selector.clear()
        for s in studies: self.selector.addItem(s['name'], s['id'])
        idx = self.selector.findData(old); self.selector.setCurrentIndex(idx if idx >= 0 else (0 if studies else -1)); self.selector.blockSignals(False)
        self.refresh()

    def reload(self):
        if not self.reader: return
        try: self.populate(self.reader.list_studies())
        except Exception as exc:
            self.mark_stale(f'list refresh failed: {exc}')

    def reset_observations(self):
        self.pending_observation = None
        self.loaded_data.clear()
        self.raw_inbox.clear()

    def mark_stale(self, reason):
        self.board_fresh = False
        self.statusBar().showMessage(f'STALE — {reason}')
        self.summary.setText('STALE — refresh failed. The last recorded board is not current.')
        for observation in (self.loaded_data, self.raw_inbox):
            if observation.observed or observation is self.pending_observation:
                observation.clear('Unknown. The study board became stale. Recheck after it refreshes.')
        self.pending_observation = None
        self.handover.clear()
        self.set_actions(False)

    def refresh(self, *_):
        if not self.reader: return
        study_id = self.selector.currentData()
        if study_id is None:
            self.current = None; self.board_fresh = False; self.folder = None; self.tree.setVisible(False); self.summary.setText('No studies in this workspace.')
            self.statusBar().showMessage('Connected — no studies')
            for t in (self.workflow, self.events): fill_table(t, [])
            self.clear_collaboration()
            self.display_artifacts([])
            self.reset_observations(); self.set_actions(False); return
        if self.current and self.current['study']['id'] != study_id:
            self.current = None; self.board_fresh = False; self.folder = None; self.tree.setVisible(False); self.reset_observations()
            for t in (self.workflow, self.events): fill_table(t, [])
            self.clear_collaboration()
            self.display_artifacts([])
        try:
            page = self.tabs.currentWidget()
            if page is self.artifact_page:
                snap = self.reader.snapshot(study_id, include_artifacts=True)
            elif page in (self.feedback_page, self.pending_reviews, self.handover_page):
                snap = self.reader.snapshot(study_id, include_reviews=True, feedback_id=self.review_thread_id)
            else:
                snap = self.reader.snapshot(study_id)
        except Exception as exc:
            self.mark_stale(f'refresh failed: {exc}'); return
        self.current = snap; self.board_fresh = True; st = snap['study']; tasks = snap['tasks']; req = snap['requests']
        self.summary.setText(f"{st['name']}  |  {st['status']}  |  {sum(t['status']=='done' for t in tasks)} / {len(tasks)} recorded tasks done  |  {len(req)} open requests\n{st.get('requirement','')}")
        fill_table(self.workflow, [[t['task'],t['status'],t.get('depends_on'),t.get('note'),t.get('result_json')] for t in tasks])
        self.display_requests()
        fill_table(self.events, [[e['at'],e['task'],e['event'],e['actor'],e['detail']] for e in snap['events']])
        if 'reviews' in snap or self.review_thread_id is None:
            self.display_feedback(snap)
        if 'reviews' in snap:
            self.display_pending_reviews(snap['reviews'])
        if 'artifacts' in snap:
            self.display_artifacts(snap['artifacts'])
        try:
            folder = study_folder(self.connection, st['folder'])
            if folder != self.folder or self.tree.isHidden(): self.tree.setRootIndex(self.model.setRootPath(str(folder)))
            self.folder = folder; self.tree.setVisible(True)
            self.statusBar().showMessage('Study board refreshed — read-only connection')
        except Exception as exc:
            self.folder = None; self.tree.setVisible(False); self.statusBar().showMessage(f'Board refreshed; workspace unavailable: {exc}')
        prompt = continuation_prompt(snap)
        if self.handover.toPlainText() != prompt:
            self.handover.setPlainText(prompt)
        self.set_actions(True)

    def launch_folder(self):
        if not self.board_fresh or self.folder is None:
            return
        # The trailing slash tells the desktop to open the directory itself.
        url = QUrl.fromLocalFile(f'{self.folder.as_posix()}/')
        if not QDesktopServices.openUrl(url):
            QMessageBox.warning(self, 'Open failed', 'Could not open the study folder.')

    def launch_artifact(self):
        artifact = self.selected_artifact()
        if not self.board_fresh or not artifact:
            return
        study_id = self.current['study']['id']
        connection = self.connection
        state, path = inspect_artifact(connection.file_store, self.current['study']['folder'], artifact)
        if path is None:
            QMessageBox.warning(self, 'Cannot open artifact', state)
            return
        prompt = f'Open {path.name} in the default application? Only open trusted files.'
        if artifact.stale:
            prompt += '\nThis artifact predates a recorded workflow change.'
        if path.suffix.lower() in {'.html', '.htm'}:
            prompt += '\nHTML may access external resources.'
        if QMessageBox.question(self, 'Open external artifact', prompt) != QMessageBox.Yes:
            return
        if (not self.board_fresh or self.connection is not connection or self.current['study']['id'] != study_id
                or self.selected_artifact() != artifact):
            return
        state, verified_path = inspect_artifact(connection.file_store, self.current['study']['folder'], artifact,
                                                verify_digest=True)
        if verified_path is None:
            QMessageBox.warning(self, 'Cannot open artifact', state)
            return
        if verified_path != path:
            QMessageBox.warning(self, 'Cannot open artifact', 'The artifact path changed. Select it again.')
            return
        local_path = f'{path.as_posix()}/' if artifact.is_directory else str(path)
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(local_path)):
            QMessageBox.warning(self, 'Cannot open artifact', 'The default application could not open the artifact.')

    def launch_file(self):
        index = self.tree.currentIndex()
        if not self.board_fresh or not index.isValid() or self.folder is None: return
        try:
            path = Path(self.model.filePath(index)).resolve(strict=True)
            if not path.is_relative_to(self.folder) or not path.is_file(): raise ValueError('Select a file within the study.')
            if path.suffix.lower() not in {'.pdf','.html','.htm','.txt','.md','.json','.csv','.png','.jpg','.jpeg','.log','.docx','.xlsx'}: raise ValueError('This file type is not supported for opening in the prototype.')
            if QMessageBox.question(self,'Open external document',f'Open {path.name} in the default application? Only open trusted files. HTML may access external resources.') == QMessageBox.Yes:
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))): raise ValueError('Default application failed to open the file.')
        except Exception as exc: QMessageBox.warning(self,'Cannot open',str(exc))

    def read_data(self, observation):
        if not self.board_fresh or self.process is not None:
            return
        connection = self.connection
        study_id = self.current['study']['id']
        if observation.raw_inbox:
            prompt = ('Check the study’s raw inbox using ARSNT? Core rolls back the check and may hold '
                      'a database write lock while it runs.')
        else:
            prompt = 'Read the loaded-data inventory using the installed ARSNT CLI?'
        if QMessageBox.question(self, 'Run ARSNT CLI', prompt) != QMessageBox.Yes:
            return
        if (not self.board_fresh or self.process is not None or self.connection is not connection
                or self.current['study']['id'] != study_id):
            return
        try:
            program, args = self.reader.inventory_command(self.current['study']['name'],
                                                          raw_inbox=observation.raw_inbox)
        except Exception as exc:
            observation.clear(f'Unknown. {exc}')
            return
        observation.clear('Checking raw inbox…' if observation.raw_inbox else 'Reading loaded inventory…')
        process = QProcess(self)
        self.process = process
        self.pending_observation = observation
        self.set_actions(True)
        process.setWorkingDirectory(str(self.connection.working_dir))
        process.setProgram(program)
        process.setArguments(args)
        process.finished.connect(lambda code, status: self.data_finished(process, code, status))
        process.errorOccurred.connect(lambda error: self.data_error(process, error))
        QTimer.singleShot(60000, lambda: process.kill() if self.process is process else None)
        process.start()

    def release_observation(self, process):
        if self.process is not process:
            return None
        observation = self.pending_observation
        self.pending_observation = self.process = None
        self.set_actions(self.current is not None)
        process.deleteLater()
        return observation

    def data_error(self, process, error):
        if error == QProcess.FailedToStart:
            observation = self.release_observation(process)
            if observation is not None:
                observation.clear(f'Unknown. ARSNT could not start: {process.errorString()}')

    def data_finished(self, process, code, status):
        observation = self.release_observation(process)
        if observation is None:
            return
        try:
            if status != QProcess.NormalExit:
                raise ValueError('ARSNT terminated or timed out.')
            stdout = bytes(process.readAllStandardOutput()).decode('utf-8')
            result = parse_inventory(stdout, code, raw_inbox=observation.raw_inbox)
            observation.show_result(result)
        except Exception as exc:
            detail = bytes(process.readAllStandardError()).decode('utf-8', errors='replace')[:1000].strip()
            observation.clear(f'Unknown. {exc}\n{detail}'.strip())


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--config'); args=parser.parse_args()
    config=args.config or os.environ.get('ARSNT_CONFIG')
    if not config:
        for candidate in (Path.cwd()/'arsnt.toml',Path.home()/'.config/arsnt/arsnt.toml'):
            if candidate.is_file(): config=str(candidate); break
    app=QApplication(sys.argv[:1]); window=Studio(config); window.show(); return app.exec()

if __name__ == '__main__': raise SystemExit(main())
