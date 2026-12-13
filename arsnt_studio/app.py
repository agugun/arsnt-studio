from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QProcess, QUrl, QDir, QTime, QSize
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QComboBox,
    QVBoxLayout, QHBoxLayout, QTabWidget, QTableWidget, QTableWidgetItem, QPlainTextEdit,
    QFileDialog, QMessageBox, QTreeView, QFileSystemModel, QAbstractItemView, QHeaderView,
    QTreeWidget, QTreeWidgetItem, QSplitter, QDockWidget, QToolBar, QFrame,
    QLineEdit, QDialog, QDialogButtonBox, QFormLayout,
)
from .artifacts import inspect_artifact
from .backend import Connection, StudyReader, REVIEW_SEVERITIES, study_folder, parse_inventory
from .collaboration import continuation_prompt
from .theme import apply_theme, make_icon, status_colors


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setHighlightSections(False)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(24)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    table.setShowGrid(True)
    return table


def fill_table(table, values, *, status_columns=(), theme='light'):
    table.setRowCount(len(values))
    status_set = set(status_columns)
    for index, row in enumerate(values):
        for column, value in enumerate(row):
            text = '' if value is None else str(value)
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            if column in status_set:
                colors = status_colors(text, theme)
                if colors is not None:
                    bg, fg = colors
                    item.setBackground(bg)
                    item.setForeground(fg)
            table.setItem(index, column, item)
    table.resizeRowsToContents()


class DataObservation(QWidget):
    def __init__(self, *, raw_inbox: bool):
        super().__init__()
        self.raw_inbox = raw_inbox
        self._theme = 'light'
        self._last_result = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.check = QPushButton('Check raw inbox…' if raw_inbox else 'Read loaded inventory…')
        self.check.setIcon(make_icon('inbox' if raw_inbox else 'data'))
        bar.addWidget(self.check)
        self.note = QLabel()
        self.note.setObjectName('sectionHint')
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        bar.addWidget(self.note, 1)
        layout.addLayout(bar)

        splitter = QSplitter(Qt.Vertical)
        self.readiness = make_table(['Modeler', 'Readiness from inbox' if raw_inbox else 'Loaded-data readiness'])
        splitter.addWidget(self.readiness)
        self.findings = QTreeWidget()
        self.findings.setHeaderLabels(['Modeler / item', 'Severity', 'Core finding'])
        self.findings.setAlternatingRowColors(True)
        self.findings.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.findings.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.findings.header().setStretchLastSection(True)
        splitter.addWidget(self.findings)
        self.datasets = None if raw_inbox else make_table(['Dataset', 'Rows', 'Unit'])
        if self.datasets is not None:
            splitter.addWidget(self.datasets)
            splitter.setSizes([140, 240, 160])
        else:
            splitter.setSizes([160, 340])
        layout.addWidget(splitter, 1)
        self.clear()

    def set_theme(self, theme: str):
        self._theme = theme
        if self.observed and self._last_result is not None:
            self._render_tables(self._last_result)

    def clear(self, note='Not checked for this study.'):
        self.observed = False
        self._last_result = None
        self.note.setText(note)
        fill_table(self.readiness, [], status_columns=(1,), theme=self._theme)
        self.findings.clear()
        if self.datasets is not None:
            fill_table(self.datasets, [], theme=self._theme)

    def _render_tables(self, result):
        ready = result['ready']
        modelers = dict.fromkeys(('fluid', 'geo', 'res', 'well', *ready))
        labels = {True: 'Ready', False: 'Not ready', None: 'Unknown'}
        fill_table(
            self.readiness,
            [(name, labels[ready.get(name)]) for name in modelers],
            status_columns=(1,),
            theme=self._theme,
        )
        groups = {}
        self.findings.clear()
        for issue in result['issues']:
            name = issue['modeler']
            if name not in groups:
                group = QTreeWidgetItem(self.findings, [name])
                font = group.font(0)
                font.setBold(True)
                group.setFont(0, font)
                groups[name] = group
            item = QTreeWidgetItem(groups[name], [issue['item'], issue['severity'], issue['message']])
            item.setToolTip(2, issue['message'])
            colors = status_colors(issue['severity'], self._theme)
            if colors is not None:
                bg, fg = colors
                item.setBackground(1, bg)
                item.setForeground(1, fg)
        self.findings.expandAll()
        if not self.raw_inbox:
            fill_table(self.datasets, [
                (name, dataset['rows'], dataset.get('unit')) for name, dataset in result['datasets'].items()
            ], theme=self._theme)

    def show_result(self, result):
        self._last_result = result
        self._render_tables(result)
        when = QTime.currentTime().toString(Qt.ISODate)
        if self.raw_inbox:
            self.note.setText(f'Raw inbox checked at {when}.')
        else:
            self.note.setText(f'Loaded inventory read at {when}. {result.get("spoken_summary", "")}'.strip())
        self.observed = True


class Studio(QMainWindow):
    def __init__(self, config: str | None):
        super().__init__()
        self.setWindowTitle('ARSNT Studio — Reservoir Simulation Workbench (Read-Only)')
        self.setWindowIcon(make_icon('grid'))
        self.resize(1380, 840)
        self.setDockNestingEnabled(True)

        self.theme_name = 'light'
        self.connection = None
        self.reader = None
        self.current = None
        self.board_fresh = False
        self.folder = None
        self.process = None
        self.pending_observation = None
        self.pending_review_action = None
        self.review_thread_id = None
        self.pending_review_rows = []
        self.config = config
        self.catalog = []
        self._syncing_nav = False
        self._nav_items: dict[tuple[int, int | None], QTreeWidgetItem] = {}

        self._build_central_workspace()
        self._build_docks()
        self._build_toolbars()
        self._build_menus()
        self._build_statusbar()
        self._apply_default_layout()
        apply_theme(self, self.theme_name)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)

        self.statusBar().showMessage('Disconnected')
        self._set_connection_badge('Disconnected', 'idle')
        self._rebuild_project_tree()
        self._update_property_editor()
        self.set_actions(False)
        if config:
            QTimer.singleShot(0, lambda: self.connect_config(config))

    def _build_central_workspace(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(6, 6, 6, 4)
        layout.setSpacing(6)

        # Compact ResInsight-style context banner
        banner = QFrame()
        banner.setObjectName('contextBanner')
        banner_layout = QVBoxLayout(banner)
        banner_layout.setContentsMargins(10, 6, 10, 6)
        banner_layout.setSpacing(2)

        self.summary = QLabel('Select an ARSNT configuration to begin.')
        self.summary.setObjectName('summaryLabel')
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        banner_layout.addWidget(self.summary)

        self.path_label = QLabel('No workspace connected')
        self.path_label.setObjectName('pathLabel')
        self.path_label.setTextFormat(Qt.PlainText)
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        banner_layout.addWidget(self.path_label)
        layout.addWidget(banner)

        # Document-style tabbed workbench (preserving all 9 tabs in original order)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)

        # 0: Workflow
        self.workflow = make_table(['Task', 'State', 'Dependencies', 'Note', 'Result (recorded)'])
        self.workflow.itemSelectionChanged.connect(lambda: self._inspect_table_row('Workflow Task', self.workflow))
        self.tabs.addTab(self.workflow, make_icon('workflow'), 'Workflow')

        # 1: Agent requests
        request_page = QWidget()
        request_layout = QVBoxLayout(request_page)
        request_layout.setContentsMargins(8, 8, 8, 8)
        request_layout.setSpacing(6)
        req_bar = QHBoxLayout()
        req_bar.addWidget(QLabel('Filter:'))
        self.request_filter = QComboBox()
        self.request_filter.addItems(['Open requests', 'All requests'])
        self.request_filter.setMinimumWidth(160)
        self.request_filter.currentIndexChanged.connect(self.display_requests)
        req_bar.addWidget(self.request_filter)
        req_bar.addStretch()
        request_layout.addLayout(req_bar)
        self.requests = make_table(['ID', 'From task', 'To task', 'Type', 'Message', 'Status', 'Resolution',
                                    'Created', 'Resolved'])
        self.requests.itemSelectionChanged.connect(lambda: self._inspect_table_row('Agent Request', self.requests))
        request_layout.addWidget(self.requests, 1)
        self.tabs.addTab(request_page, make_icon('requests'), 'Agent requests')

        # 2: Data readiness
        self.data_tabs = QTabWidget()
        self.data_tabs.setDocumentMode(True)
        self.loaded_data = DataObservation(raw_inbox=False)
        self.raw_inbox = DataObservation(raw_inbox=True)
        self.loaded_data.check.clicked.connect(lambda: self.read_data(self.loaded_data))
        self.raw_inbox.check.clicked.connect(lambda: self.read_data(self.raw_inbox))
        self.data_tabs.addTab(self.loaded_data, make_icon('data'), 'Loaded inventory')
        self.data_tabs.addTab(self.raw_inbox, make_icon('inbox'), 'Raw inbox')
        self.data_tabs.currentChanged.connect(self._sync_project_tree_from_tabs)
        self.tabs.addTab(self.data_tabs, make_icon('data'), 'Data readiness')

        # 3: Workspace & outputs
        work = QWidget()
        wl = QVBoxLayout(work)
        wl.setContentsMargins(8, 8, 8, 8)
        wl.setSpacing(6)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.open_folder = QPushButton('Open study folder')
        self.open_folder.setIcon(make_icon('folder'))
        self.open_folder.clicked.connect(self.launch_folder)
        bar.addWidget(self.open_folder)
        self.open_file = QPushButton('Open selected document…')
        self.open_file.setIcon(make_icon('artifact'))
        self.open_file.clicked.connect(self.launch_file)
        bar.addWidget(self.open_file)
        hint = QLabel('Study directory files and outputs. External artifacts are indexed in Artifacts.')
        hint.setObjectName('sectionHint')
        bar.addWidget(hint)
        bar.addStretch()
        wl.addLayout(bar)
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.model.setResolveSymlinks(False)
        self.model.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setVisible(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setColumnWidth(0, 380)
        wl.addWidget(self.tree, 1)
        self.tabs.addTab(work, make_icon('folder'), 'Workspace && outputs')

        # 4: Activity
        self.events = make_table(['At', 'Task', 'Event', 'Actor', 'Detail'])
        self.events.itemSelectionChanged.connect(lambda: self._inspect_table_row('Activity Event', self.events))
        self.tabs.addTab(self.events, make_icon('activity'), 'Activity')

        # 5: Unified Reviews (Pending reviews + Review feedback + interactive Core review controls)
        self.reviews_page = QWidget()
        self.feedback_page = self.reviews_page
        reviews_layout = QVBoxLayout(self.reviews_page)
        reviews_layout.setContentsMargins(8, 8, 8, 8)
        reviews_layout.setSpacing(6)

        reviews_splitter = QSplitter(Qt.Vertical)

        # Top pane: Pending reviews queue + human review controls
        pending_pane = QWidget()
        pending_layout = QVBoxLayout(pending_pane)
        pending_layout.setContentsMargins(0, 0, 0, 4)
        pending_layout.setSpacing(5)
        pend_bar = QHBoxLayout()
        pend_bar.setSpacing(6)
        pend_title = QLabel('Pending reviews')
        pend_title.setStyleSheet('font-weight: 700;')
        pend_bar.addWidget(pend_title)
        self.add_review_comment_btn = QPushButton('Add comment…')
        self.add_review_comment_btn.setIcon(make_icon('feedback'))
        self.add_review_comment_btn.clicked.connect(self.open_add_comment_dialog)
        pend_bar.addWidget(self.add_review_comment_btn)
        self.approve_review_btn = QPushButton('Approve / Accept…')
        self.approve_review_btn.setIcon(make_icon('pending'))
        self.approve_review_btn.clicked.connect(lambda: self.open_decision_dialog(reject=False))
        pend_bar.addWidget(self.approve_review_btn)
        self.reject_review_btn = QPushButton('Reject…')
        self.reject_review_btn.clicked.connect(lambda: self.open_decision_dialog(reject=True))
        pend_bar.addWidget(self.reject_review_btn)
        self.open_workbench_btn = QPushButton('Copy workbench command')
        self.open_workbench_btn.setIcon(make_icon('handover'))
        self.open_workbench_btn.clicked.connect(self.copy_workbench_command)
        pend_bar.addWidget(self.open_workbench_btn)
        pend_bar.addStretch()
        pending_layout.addLayout(pend_bar)

        self.pending_reviews = make_table(['Review', 'Kind', 'Name', 'Version', 'Core ID', 'State'])
        self.pending_reviews.setSelectionMode(QAbstractItemView.SingleSelection)
        self.pending_reviews.itemSelectionChanged.connect(self._on_pending_review_selected)
        pending_layout.addWidget(self.pending_reviews, 1)
        reviews_splitter.addWidget(pending_pane)

        # Bottom pane: Review feedback table + thread + reply composer
        feedback_pane = QWidget()
        feedback_layout = QVBoxLayout(feedback_pane)
        feedback_layout.setContentsMargins(0, 4, 0, 0)
        feedback_layout.setSpacing(5)
        fb_bar = QHBoxLayout()
        fb_bar.setSpacing(6)
        fb_title = QLabel('Review feedback')
        fb_title.setStyleSheet('font-weight: 700;')
        fb_bar.addWidget(fb_title)
        fb_bar.addWidget(QLabel('Filter:'))
        self.feedback_filter = QComboBox()
        self.feedback_filter.addItems(['Open feedback', 'All feedback'])
        self.feedback_filter.setMinimumWidth(150)
        self.feedback_filter.currentIndexChanged.connect(self.refresh)
        fb_bar.addWidget(self.feedback_filter)
        fb_hint = QLabel('Select a comment to inspect or reply in its Core review thread.')
        fb_hint.setObjectName('sectionHint')
        fb_bar.addWidget(fb_hint)
        fb_bar.addStretch()
        feedback_layout.addLayout(fb_bar)

        thread_splitter = QSplitter(Qt.Vertical)
        self.feedback = make_table(['ID', 'Modeler', 'Model', 'Version ID', 'Severity', 'Item', 'Comment',
                                    'Waiting on', 'Status'])
        self.feedback.setSelectionMode(QAbstractItemView.SingleSelection)
        self.feedback.itemSelectionChanged.connect(self.select_thread)
        thread_splitter.addWidget(self.feedback)

        thread_box = QWidget()
        thread_box_layout = QVBoxLayout(thread_box)
        thread_box_layout.setContentsMargins(0, 0, 0, 0)
        thread_box_layout.setSpacing(4)
        self.review_thread = QPlainTextEdit()
        self.review_thread.setReadOnly(True)
        self.review_thread.setPlaceholderText('Select feedback to read its recorded thread.')
        thread_box_layout.addWidget(self.review_thread, 1)

        reply_bar = QHBoxLayout()
        reply_bar.setSpacing(6)
        self.reply_input = QLineEdit()
        self.reply_input.setPlaceholderText('Write a reviewer reply to the selected thread…')
        self.reply_input.textChanged.connect(self.update_review_actions)
        reply_bar.addWidget(self.reply_input, 1)
        self.send_reply_btn = QPushButton('Send reply')
        self.send_reply_btn.setIcon(make_icon('feedback'))
        self.send_reply_btn.clicked.connect(self.send_thread_reply)
        reply_bar.addWidget(self.send_reply_btn)
        thread_box_layout.addLayout(reply_bar)

        thread_splitter.addWidget(thread_box)
        thread_splitter.setSizes([180, 150])
        feedback_layout.addWidget(thread_splitter, 1)
        reviews_splitter.addWidget(feedback_pane)
        reviews_splitter.setSizes([180, 340])
        reviews_layout.addWidget(reviews_splitter, 1)
        self.tabs.addTab(self.reviews_page, make_icon('feedback'), 'Reviews')

        # 6: Artifacts
        self.artifact_page = QWidget()
        artifact_layout = QVBoxLayout(self.artifact_page)
        artifact_layout.setContentsMargins(8, 8, 8, 8)
        artifact_layout.setSpacing(6)
        art_bar = QHBoxLayout()
        self.open_artifact = QPushButton('Open selected artifact…')
        self.open_artifact.setIcon(make_icon('artifact'))
        self.open_artifact.clicked.connect(self.launch_artifact)
        art_bar.addWidget(self.open_artifact)
        self.artifact_note = QLabel('Select a study to view its recorded artifacts.')
        self.artifact_note.setObjectName('sectionHint')
        art_bar.addWidget(self.artifact_note)
        art_bar.addStretch()
        artifact_layout.addLayout(art_bar)
        self.artifact_table = make_table(['Type', 'Core reference', 'Availability', 'Recorded path'])
        self.artifact_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.artifact_table.itemSelectionChanged.connect(self.update_artifact_action)
        self.artifact_table.itemSelectionChanged.connect(
            lambda: self._inspect_table_row('Artifact', self.artifact_table)
        )
        artifact_layout.addWidget(self.artifact_table, 1)
        self.tabs.addTab(self.artifact_page, make_icon('artifact'), 'Artifacts')

        # 7: AI handover
        self.handover = QPlainTextEdit()
        self.handover.setReadOnly(True)
        mono = QFont('Monospace')
        mono.setStyleHint(QFont.Monospace)
        self.handover.setFont(mono)
        self.handover_page = QWidget()
        hl = QVBoxLayout(self.handover_page)
        hl.setContentsMargins(8, 8, 8, 8)
        hl.setSpacing(6)
        h_bar = QHBoxLayout()
        self.copy_prompt = QPushButton('Copy continuation prompt')
        self.copy_prompt.setIcon(make_icon('handover'))
        self.copy_prompt.clicked.connect(self.copy_handover)
        h_bar.addWidget(self.copy_prompt)
        h_hint = QLabel('Review the prompt before copying it into your configured ARSNT client.')
        h_hint.setObjectName('sectionHint')
        h_bar.addWidget(h_hint)
        h_bar.addStretch()
        hl.addLayout(h_bar)
        hl.addWidget(self.handover, 1)
        self.tabs.addTab(self.handover_page, make_icon('handover'), 'AI handover')

        self.tabs.currentChanged.connect(self.refresh_detail_tab)
        self.tabs.currentChanged.connect(self._sync_project_tree_from_tabs)

    def _build_docks(self):
        # Left top dock: ResInsight Project Tree
        self.project_dock = QDockWidget('Project Tree', self)
        self.project_dock.setObjectName('ProjectTreeDock')
        self.project_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.project_tree = QTreeWidget()
        self.project_tree.setHeaderHidden(True)
        self.project_tree.setIconSize(QSize(16, 16))
        self.project_tree.setIndentation(16)
        self.project_tree.setAlternatingRowColors(False)
        self.project_tree.currentItemChanged.connect(self._on_project_tree_selected)
        self.project_dock.setWidget(self.project_tree)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.project_dock)

        # Left bottom dock: ResInsight Property Editor
        self.property_dock = QDockWidget('Property Editor', self)
        self.property_dock.setObjectName('PropertyEditorDock')
        self.property_dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.property_tree = QTreeWidget()
        self.property_tree.setHeaderLabels(['Property', 'Value'])
        self.property_tree.setAlternatingRowColors(True)
        self.property_tree.setIndentation(14)
        self.property_tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.property_tree.header().setStretchLastSection(True)
        self.property_dock.setWidget(self.property_tree)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.property_dock)
        self.splitDockWidget(self.project_dock, self.property_dock, Qt.Vertical)

        # Bottom dock: ResInsight Result Info / Status Log
        self.info_dock = QDockWidget('Result Info', self)
        self.info_dock.setObjectName('ResultInfoDock')
        self.info_dock.setAllowedAreas(Qt.BottomDockWidgetArea | Qt.TopDockWidgetArea)
        self.info_view = QPlainTextEdit()
        self.info_view.setReadOnly(True)
        self.info_view.setMaximumBlockCount(200)
        mono = QFont('Monospace')
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSize(9)
        self.info_view.setFont(mono)
        self.info_view.setPlaceholderText('Connection and study status details will appear here.')
        self.info_dock.setWidget(self.info_view)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.info_dock)

    def _build_toolbars(self):
        # Workspace toolbar
        self.workspace_toolbar = QToolBar('Workspace', self)
        self.workspace_toolbar.setObjectName('WorkspaceToolBar')
        self.workspace_toolbar.setMovable(True)
        self.workspace_toolbar.setIconSize(QSize(16, 16))
        self.workspace_toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.TopToolBarArea, self.workspace_toolbar)

        self.open_config_action = QAction(make_icon('folder'), 'Open Config…', self)
        self.open_config_action.setShortcut('Ctrl+O')
        self.open_config_action.setStatusTip('Open an existing ARSNT TOML configuration file')
        self.open_config_action.triggered.connect(self.choose_config)
        self.workspace_toolbar.addAction(self.open_config_action)

        self.refresh_action = QAction(make_icon('refresh'), 'Refresh', self)
        self.refresh_action.setShortcut('F5')
        self.refresh_action.setStatusTip('Refresh study list and active study board')
        self.refresh_action.triggered.connect(self.reload)
        self.workspace_toolbar.addAction(self.refresh_action)

        self.open_folder_action = QAction(make_icon('folder'), 'Study Folder', self)
        self.open_folder_action.setStatusTip('Open the active study folder in the file manager')
        self.open_folder_action.triggered.connect(self.launch_folder)
        self.workspace_toolbar.addAction(self.open_folder_action)

        # Study selector toolbar
        self.study_toolbar = QToolBar('Study', self)
        self.study_toolbar.setObjectName('StudyToolBar')
        self.study_toolbar.setMovable(True)
        self.study_toolbar.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.TopToolBarArea, self.study_toolbar)

        study_lbl = QLabel('  Study: ')
        self.study_toolbar.addWidget(study_lbl)
        self.selector = QComboBox()
        self.selector.setMinimumWidth(220)
        self.selector.currentIndexChanged.connect(self.refresh)
        self.study_toolbar.addWidget(self.selector)

        # Quick engineering observation actions toolbar
        self.actions_toolbar = QToolBar('Inspection', self)
        self.actions_toolbar.setObjectName('InspectionToolBar')
        self.actions_toolbar.setMovable(True)
        self.actions_toolbar.setIconSize(QSize(16, 16))
        self.actions_toolbar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.TopToolBarArea, self.actions_toolbar)

        self.read_loaded_action = QAction(make_icon('data'), 'Loaded Inventory', self)
        self.read_loaded_action.triggered.connect(lambda: self.read_data(self.loaded_data))
        self.actions_toolbar.addAction(self.read_loaded_action)

        self.check_inbox_action = QAction(make_icon('inbox'), 'Check Inbox', self)
        self.check_inbox_action.triggered.connect(lambda: self.read_data(self.raw_inbox))
        self.actions_toolbar.addAction(self.check_inbox_action)

        self.copy_handover_action = QAction(make_icon('handover'), 'Copy Handover', self)
        self.copy_handover_action.triggered.connect(self.copy_handover)
        self.actions_toolbar.addAction(self.copy_handover_action)

    def _build_menus(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu('&File')
        file_menu.addAction(self.open_config_action)
        file_menu.addAction(self.refresh_action)
        file_menu.addAction(self.open_folder_action)
        file_menu.addSeparator()
        exit_action = QAction('E&xit', self)
        exit_action.setShortcut('Ctrl+Q')
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        view_menu = menubar.addMenu('&View')
        view_menu.addAction(self.project_dock.toggleViewAction())
        view_menu.addAction(self.property_dock.toggleViewAction())
        view_menu.addAction(self.info_dock.toggleViewAction())
        view_menu.addSeparator()
        view_menu.addAction(self.workspace_toolbar.toggleViewAction())
        view_menu.addAction(self.study_toolbar.toggleViewAction())
        view_menu.addAction(self.actions_toolbar.toggleViewAction())
        view_menu.addSeparator()
        reset_layout = QAction('Reset Window Layout', self)
        reset_layout.triggered.connect(self._apply_default_layout)
        view_menu.addAction(reset_layout)
        view_menu.addSeparator()

        theme_menu = view_menu.addMenu('Theme')
        theme_group = QActionGroup(self)
        self.light_theme_action = QAction('ResInsight Light', self, checkable=True)
        self.light_theme_action.setChecked(True)
        self.light_theme_action.triggered.connect(lambda: self.set_theme('light'))
        self.dark_theme_action = QAction('CAE Dark', self, checkable=True)
        self.dark_theme_action.triggered.connect(lambda: self.set_theme('dark'))
        theme_group.addAction(self.light_theme_action)
        theme_group.addAction(self.dark_theme_action)
        theme_menu.addAction(self.light_theme_action)
        theme_menu.addAction(self.dark_theme_action)

        study_menu = menubar.addMenu('&Study')
        study_menu.addAction(self.read_loaded_action)
        study_menu.addAction(self.check_inbox_action)
        study_menu.addSeparator()
        study_menu.addAction(self.copy_handover_action)

        help_menu = menubar.addMenu('&Help')
        about_action = QAction('About ARSNT Studio', self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _build_statusbar(self):
        bar = self.statusBar()
        self.state_badge = QLabel('Disconnected')
        self.state_badge.setObjectName('stateBadge')
        self.state_badge.setProperty('state', 'idle')
        bar.addPermanentWidget(self.state_badge)

        self.readonly_badge = QLabel('READ-ONLY')
        self.readonly_badge.setObjectName('readonlyBadge')
        bar.addPermanentWidget(self.readonly_badge)

    def _apply_default_layout(self):
        self.project_dock.setVisible(True)
        self.property_dock.setVisible(True)
        self.info_dock.setVisible(True)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.project_dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.property_dock)
        self.splitDockWidget(self.project_dock, self.property_dock, Qt.Vertical)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.info_dock)
        self.resizeDocks([self.project_dock, self.property_dock], [270, 270], Qt.Horizontal)
        self.resizeDocks([self.project_dock, self.property_dock], [360, 280], Qt.Vertical)
        self.resizeDocks([self.info_dock], [105], Qt.Vertical)

    def set_theme(self, theme: str):
        self.theme_name = 'dark' if theme == 'dark' else 'light'
        self.light_theme_action.setChecked(self.theme_name == 'light')
        self.dark_theme_action.setChecked(self.theme_name == 'dark')
        apply_theme(self, self.theme_name)
        self.loaded_data.set_theme(self.theme_name)
        self.raw_inbox.set_theme(self.theme_name)
        if self.current is not None and self.board_fresh:
            self._restyle_current_tables()

    def _restyle_current_tables(self):
        snap = self.current
        if snap is None:
            return
        tasks = snap['tasks']
        fill_table(
            self.workflow,
            [[t['task'], t['status'], t.get('depends_on'), t.get('note'), t.get('result_json')] for t in tasks],
            status_columns=(1,),
            theme=self.theme_name,
        )
        self.display_requests()
        if 'reviews' in snap or self.review_thread_id is None:
            self.display_feedback(snap)
        if 'reviews' in snap:
            self.display_pending_reviews(snap['reviews'])
        if 'artifacts' in snap:
            self.display_artifacts(snap['artifacts'])

    def _set_connection_badge(self, text: str, state: str):
        self.state_badge.setText(text)
        self.state_badge.setProperty('state', state)
        self.state_badge.style().unpolish(self.state_badge)
        self.state_badge.style().polish(self.state_badge)

    def _log_info(self, message: str):
        stamp = QTime.currentTime().toString(Qt.ISODate)
        self.info_view.appendPlainText(f'[{stamp}] {message}')

    def _show_about(self):
        QMessageBox.about(
            self,
            'About ARSNT Studio',
            'ARSNT Studio — Read-only Reservoir Simulation Workbench\n\n'
            'Presentation layer over ARSNT Core (read-only SQLite + supported CLI).\n'
            'ResInsight remains the external 3D post-processing tool.',
        )

    def _rebuild_project_tree(self):
        self._syncing_nav = True
        self.project_tree.clear()
        self._nav_items.clear()

        if self.current is not None:
            st = self.current['study']
            tasks = self.current['tasks']
            done_count = sum(t['status'] == 'done' for t in tasks)
            open_reqs = len(self.current['requests'])
            open_fb = len(self.current.get('open_feedback', []))
            event_count = len(self.current.get('events', []))
            artifact_count = len(self.catalog)
            reviews = self.current.get('reviews')
            pending_count = (
                len(reviews['pending_models']) + len(reviews['pending_decks'])
                if reviews is not None else None
            )
            root_label = f"{st['name']} ({st['status']})"
        else:
            done_count = open_reqs = open_fb = event_count = artifact_count = 0
            tasks = []
            pending_count = None
            root_label = 'No study selected' if self.reader else 'No workspace connected'

        root = QTreeWidgetItem(self.project_tree, [root_label])
        root.setIcon(0, make_icon('grid'))
        bold = root.font(0)
        bold.setBold(True)
        root.setFont(0, bold)
        root.setData(0, Qt.UserRole, (0, None))

        def add_node(parent, label, icon_name, tab_index, sub_index=None):
            node = QTreeWidgetItem(parent, [label])
            node.setIcon(0, make_icon(icon_name))
            node.setData(0, Qt.UserRole, (tab_index, sub_index))
            if tab_index is not None:
                self._nav_items[(tab_index, sub_index)] = node
            return node

        wf_label = f'Workflow ({done_count}/{len(tasks)})' if tasks else 'Workflow'
        add_node(root, wf_label, 'workflow', 0)

        data_group = add_node(root, 'Data Readiness', 'data', 2)
        add_node(data_group, 'Loaded Inventory', 'data', 2, 0)
        add_node(data_group, 'Raw Inbox', 'inbox', 2, 1)

        collab_group = QTreeWidgetItem(root, ['Collaboration'])
        collab_group.setIcon(0, make_icon('requests'))
        add_node(collab_group, f'Agent Requests ({open_reqs})' if self.current else 'Agent Requests', 'requests', 1)
        if self.current:
            if pending_count is not None:
                rev_label = f'Reviews ({pending_count} pending, {open_fb} open)'
            else:
                rev_label = f'Reviews ({open_fb} open)'
        else:
            rev_label = 'Reviews'
        add_node(collab_group, rev_label, 'feedback', 5)

        files_group = QTreeWidgetItem(root, ['Artifacts & Files'])
        files_group.setIcon(0, make_icon('folder'))
        art_label = f'Artifacts ({artifact_count})' if artifact_count else 'Artifacts'
        add_node(files_group, art_label, 'artifact', 6)
        add_node(files_group, 'Workspace & Outputs', 'folder', 3)

        act_group = QTreeWidgetItem(root, ['Activity & Handover'])
        act_group.setIcon(0, make_icon('activity'))
        add_node(act_group, f'Activity ({event_count})' if self.current else 'Activity', 'activity', 4)
        add_node(act_group, 'AI Handover', 'handover', 7)

        self.project_tree.expandAll()
        self._syncing_nav = False
        self._sync_project_tree_from_tabs()

    def _on_project_tree_selected(self, current_item, _previous_item):
        if self._syncing_nav or current_item is None:
            return
        target = current_item.data(0, Qt.UserRole)
        if not target:
            return
        tab_index, sub_index = target
        if tab_index is None:
            return
        self._syncing_nav = True
        self.tabs.setCurrentIndex(tab_index)
        if tab_index == 2 and sub_index is not None:
            self.data_tabs.setCurrentIndex(sub_index)
        self._syncing_nav = False

    def _sync_project_tree_from_tabs(self, *_):
        if self._syncing_nav:
            return
        tab_index = self.tabs.currentIndex()
        sub_index = self.data_tabs.currentIndex() if tab_index == 2 else None
        item = self._nav_items.get((tab_index, sub_index)) or self._nav_items.get((tab_index, None))
        if item is not None:
            self._syncing_nav = True
            self.project_tree.setCurrentItem(item)
            self._syncing_nav = False

    def _update_property_editor(self, selected_title: str | None = None, selected_fields: list[tuple[str, str]] | None = None):
        self.property_tree.clear()

        def add_group(title: str, rows: list[tuple[str, str]]):
            group = QTreeWidgetItem(self.property_tree, [title, ''])
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            for key, val in rows:
                text = '' if val is None else str(val)
                child = QTreeWidgetItem(group, [key, text])
                child.setToolTip(1, text)
            group.setExpanded(True)

        if selected_title and selected_fields:
            add_group(selected_title, selected_fields)

        if self.current is not None:
            st = self.current['study']
            tasks = self.current['tasks']
            done_count = sum(t['status'] == 'done' for t in tasks)
            add_group('Study', [
                ('Name', st['name']),
                ('Status', st['status']),
                ('Tasks done', f'{done_count} / {len(tasks)}'),
                ('Open requests', str(len(self.current['requests']))),
                ('Open feedback', str(len(self.current.get('open_feedback', [])))),
                ('Requirement', st.get('requirement') or '—'),
            ])
        else:
            add_group('Study', [
                ('State', 'No study selected' if self.reader else 'Disconnected'),
            ])

        add_group('Workspace', [
            ('Mode', 'Read-only'),
            ('Board state', 'Fresh' if self.board_fresh else ('Stale' if self.reader else 'Disconnected')),
            ('Config', str(self.connection.config) if self.connection else '—'),
            ('Folder', str(self.folder) if self.folder else '—'),
        ])

    def _inspect_table_row(self, title: str, table: QTableWidget):
        selected = table.selectedItems()
        if not selected:
            self._update_property_editor()
            return
        row = selected[0].row()
        fields = []
        for col in range(table.columnCount()):
            header_item = table.horizontalHeaderItem(col)
            key = header_item.text() if header_item else f'Col {col}'
            cell = table.item(row, col)
            fields.append((key, cell.text() if cell else ''))
        self._update_property_editor(title, fields)

    def set_actions(self, active):
        active = active and self.board_fresh
        can_copy = active and bool(self.handover.toPlainText())
        self.copy_prompt.setEnabled(can_copy)
        self.copy_handover_action.setEnabled(can_copy)
        for observation in (self.loaded_data, self.raw_inbox):
            observation.check.setEnabled(active and self.process is None)
        self.read_loaded_action.setEnabled(active and self.process is None)
        self.check_inbox_action.setEnabled(active and self.process is None)
        can_folder = active and self.folder is not None
        self.open_folder.setEnabled(can_folder)
        self.open_folder_action.setEnabled(can_folder)
        self.open_file.setEnabled(can_folder)
        self.refresh_action.setEnabled(self.reader is not None)
        self.update_artifact_action()
        self.update_review_actions()

    def refresh_detail_tab(self, _index):
        if self.tabs.currentWidget() in (self.artifact_page, self.reviews_page, self.handover_page):
            self.refresh()

    def copy_handover(self):
        if self.board_fresh and self.handover.toPlainText():
            QApplication.clipboard().setText(self.handover.toPlainText())
            self._log_info('Copied AI continuation prompt to clipboard.')

    def display_requests(self, *_):
        history = self.current['request_history'] if self.current else []
        all_requests = self.request_filter.currentIndex() == 1
        fill_table(
            self.requests,
            [
                [row[key] for key in ('id', 'from_task', 'to_task', 'kind', 'message', 'status',
                                      'resolution', 'created_at', 'resolved_at')]
                for row in history if all_requests or row['status'] == 'open'
            ],
            status_columns=(5,),
            theme=self.theme_name,
        )

    def _inspect_active_selection(self):
        page = self.tabs.currentWidget()
        mapping = {
            self.workflow: ('Workflow Task', self.workflow),
            self.artifact_page: ('Artifact', self.artifact_table),
            self.events: ('Activity Event', self.events),
        }
        if page is self.reviews_page:
            if self.feedback.selectedItems():
                self._inspect_table_row('Review Feedback', self.feedback)
                return
            if self.pending_reviews.selectedItems():
                self._inspect_table_row('Pending Review', self.pending_reviews)
                return
        elif page in mapping:
            title, table = mapping[page]
            if table.selectedItems():
                self._inspect_table_row(title, table)
                return
        elif self.tabs.currentIndex() == 1 and self.requests.selectedItems():
            self._inspect_table_row('Agent Request', self.requests)
            return
        self._update_property_editor()

    def selected_pending_review(self) -> dict | None:
        selected = self.pending_reviews.selectedItems()
        if selected and selected[0].row() < len(self.pending_review_rows):
            return self.pending_review_rows[selected[0].row()]
        return None

    def _on_pending_review_selected(self):
        self.update_review_actions()
        self._inspect_table_row('Pending Review', self.pending_reviews)

    def update_review_actions(self):
        active = bool(self.board_fresh and self.current is not None and self.process is None)
        pending = self.selected_pending_review()
        is_model = pending is not None and pending['review'] == 'Model QC'
        self.add_review_comment_btn.setEnabled(active and is_model)
        self.approve_review_btn.setEnabled(active and pending is not None)
        self.reject_review_btn.setEnabled(active and pending is not None)
        self.open_workbench_btn.setEnabled(active and is_model)
        can_reply = active and self.review_thread_id is not None and bool(self.reply_input.text().strip())
        self.reply_input.setEnabled(bool(self.board_fresh and self.review_thread_id is not None and self.process is None))
        self.send_reply_btn.setEnabled(can_reply)

    def select_thread(self):
        selected = self.feedback.selectedItems()
        self.review_thread_id = int(self.feedback.item(selected[0].row(), 0).text()) if selected else None
        if self.board_fresh and self.tabs.currentWidget() is self.reviews_page:
            self.refresh()
        self.update_review_actions()
        self._inspect_table_row('Review Feedback', self.feedback)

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
        fill_table(
            self.feedback,
            [[row[key] for key in keys] for row in feedback],
            status_columns=(4, 8),
            theme=self.theme_name,
        )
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
        previous = self.selected_pending_review()
        rows = [
            {'review': 'Model QC', 'kind': row['kind'], 'name': row['model_name'],
             'version': row['version'], 'core_id': row['version_id'], 'state': 'QC ready'}
            for row in reviews['pending_models']
        ] + [
            {'review': 'Initial state', 'kind': 'deck', 'name': row['name'],
             'version': None, 'core_id': row['id'], 'state': 'Awaiting decision'}
            for row in reviews['pending_decks']
        ]
        self.pending_review_rows = rows
        self.pending_reviews.blockSignals(True)
        self.pending_reviews.clearSelection()
        fill_table(
            self.pending_reviews,
            [[r['review'], r['kind'], r['name'], r['version'], r['core_id'], r['state']] for r in rows],
            status_columns=(5,),
            theme=self.theme_name,
        )
        if previous is not None:
            key = (previous['review'], previous['kind'], previous['core_id'])
            for idx, r in enumerate(rows):
                if (r['review'], r['kind'], r['core_id']) == key:
                    self.pending_reviews.selectRow(idx)
                    break
        self.pending_reviews.blockSignals(False)
        self.update_review_actions()

    def clear_collaboration(self):
        self.review_thread_id = None
        self.pending_review_rows = []
        self.reply_input.clear()
        self.display_requests()
        self.display_feedback({})
        fill_table(self.pending_reviews, [], status_columns=(5,), theme=self.theme_name)
        self.handover.clear()
        self.update_review_actions()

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
        fill_table(self.artifact_table, values, status_columns=(2,), theme=self.theme_name)
        if previous in artifacts:
            self.artifact_table.selectRow(artifacts.index(previous))
        self.artifact_table.blockSignals(False)
        self.artifact_note.setText('' if artifacts else 'No artifacts recorded for this study.')
        self.artifact_note.setVisible(not artifacts)
        self.update_artifact_action()

    def choose_config(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, 'Select existing ARSNT configuration', str(Path.home()), 'TOML (*.toml)'
        )
        if filename:
            self.connect_config(filename)

    def connect_config(self, config):
        if self.process is not None:
            QMessageBox.warning(self, 'CLI active', 'Finish the active data check before switching workspace.')
            return
        try:
            conn = Connection.load(Path(config))
            reader = StudyReader(conn)
            studies = reader.list_studies()
        except Exception as exc:
            QMessageBox.warning(self, 'Connection failed', str(exc))
            return
        self.connection, self.reader = conn, reader
        self.path_label.setText(str(conn.config))
        self.current = None
        self.board_fresh = False
        self.folder = None
        self.reset_observations()
        self.clear_collaboration()
        self.display_artifacts([])
        self._log_info(f'Connected to workspace: {conn.config} ({len(studies)} studies)')
        self.populate(studies)

    def populate(self, studies):
        old = self.selector.currentData() if self.current is not None else None
        self.selector.blockSignals(True)
        self.selector.clear()
        for s in studies:
            self.selector.addItem(s['name'], s['id'])
        idx = self.selector.findData(old)
        self.selector.setCurrentIndex(idx if idx >= 0 else (0 if studies else -1))
        self.selector.blockSignals(False)
        self.refresh()

    def reload(self):
        if not self.reader:
            return
        try:
            self.populate(self.reader.list_studies())
        except Exception as exc:
            self.mark_stale(f'list refresh failed: {exc}')

    def reset_observations(self):
        self.pending_observation = None
        self.loaded_data.clear()
        self.raw_inbox.clear()

    def mark_stale(self, reason):
        self.board_fresh = False
        self.statusBar().showMessage(f'STALE — {reason}')
        self._set_connection_badge('STALE', 'stale')
        self.summary.setText('STALE — refresh failed. The last recorded board is not current.')
        for observation in (self.loaded_data, self.raw_inbox):
            if observation.observed or observation is self.pending_observation:
                observation.clear('Unknown. The study board became stale. Recheck after it refreshes.')
        self.pending_observation = None
        self.handover.clear()
        self._log_info(f'STALE: {reason}')
        self._update_property_editor()
        self.set_actions(False)

    def refresh(self, *_):
        if not self.reader:
            return
        study_id = self.selector.currentData()
        if study_id is None:
            self.current = None
            self.board_fresh = False
            self.folder = None
            self.tree.setVisible(False)
            self.summary.setText('No studies in this workspace.')
            self.statusBar().showMessage('Connected — no studies')
            self._set_connection_badge('Connected (empty)', 'idle')
            for t in (self.workflow, self.events):
                fill_table(t, [], theme=self.theme_name)
            self.clear_collaboration()
            self.display_artifacts([])
            self.reset_observations()
            self._rebuild_project_tree()
            self._update_property_editor()
            self.set_actions(False)
            return
        if self.current and self.current['study']['id'] != study_id:
            self.current = None
            self.board_fresh = False
            self.folder = None
            self.tree.setVisible(False)
            self.reset_observations()
            for t in (self.workflow, self.events):
                fill_table(t, [], theme=self.theme_name)
            self.clear_collaboration()
            self.display_artifacts([])
        try:
            page = self.tabs.currentWidget()
            if page is self.artifact_page:
                snap = self.reader.snapshot(study_id, include_artifacts=True)
            elif page in (self.reviews_page, self.handover_page):
                snap = self.reader.snapshot(study_id, include_reviews=True, feedback_id=self.review_thread_id)
            else:
                snap = self.reader.snapshot(study_id)
        except Exception as exc:
            self.mark_stale(f'refresh failed: {exc}')
            return
        self.current = snap
        self.board_fresh = True
        st = snap['study']
        tasks = snap['tasks']
        req = snap['requests']
        self.summary.setText(
            f"{st['name']}  |  {st['status']}  |  {sum(t['status']=='done' for t in tasks)} / {len(tasks)} "
            f"recorded tasks done  |  {len(req)} open requests\n{st.get('requirement','')}"
        )
        fill_table(
            self.workflow,
            [[t['task'], t['status'], t.get('depends_on'), t.get('note'), t.get('result_json')] for t in tasks],
            status_columns=(1,),
            theme=self.theme_name,
        )
        self.display_requests()
        fill_table(
            self.events,
            [[e['at'], e['task'], e['event'], e['actor'], e['detail']] for e in snap['events']],
            theme=self.theme_name,
        )
        if 'reviews' in snap or self.review_thread_id is None:
            self.display_feedback(snap)
        if 'reviews' in snap:
            self.display_pending_reviews(snap['reviews'])
        if 'artifacts' in snap:
            self.display_artifacts(snap['artifacts'])
        try:
            folder = study_folder(self.connection, st['folder'])
            if folder != self.folder or self.tree.isHidden():
                self.tree.setRootIndex(self.model.setRootPath(str(folder)))
            self.folder = folder
            self.tree.setVisible(True)
            self.statusBar().showMessage('Study board refreshed — read-only connection')
            self._set_connection_badge('Connected', 'ok')
        except Exception as exc:
            self.folder = None
            self.tree.setVisible(False)
            self.statusBar().showMessage(f'Board refreshed; workspace unavailable: {exc}')
            self._set_connection_badge('Workspace unavailable', 'stale')
        prompt = continuation_prompt(snap)
        if self.handover.toPlainText() != prompt:
            self.handover.setPlainText(prompt)
        self._rebuild_project_tree()
        self._inspect_active_selection()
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
        if not self.board_fresh or not index.isValid() or self.folder is None:
            return
        try:
            path = Path(self.model.filePath(index)).resolve(strict=True)
            if not path.is_relative_to(self.folder) or not path.is_file():
                raise ValueError('Select a file within the study.')
            if path.suffix.lower() not in {'.pdf', '.html', '.htm', '.txt', '.md', '.json', '.csv',
                                           '.png', '.jpg', '.jpeg', '.log', '.docx', '.xlsx'}:
                raise ValueError('This file type is not supported for opening in the prototype.')
            if QMessageBox.question(
                self, 'Open external document',
                f'Open {path.name} in the default application? Only open trusted files. HTML may access external resources.'
            ) == QMessageBox.Yes:
                if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                    raise ValueError('Default application failed to open the file.')
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot open', str(exc))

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
        self._log_info('Checking raw inbox via ARSNT CLI…' if observation.raw_inbox else 'Reading loaded inventory via ARSNT CLI…')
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

    def _run_review_cli(self, program: str, args: list[str], description: str, on_success=None):
        if not self.board_fresh or self.process is not None:
            return
        process = QProcess(self)
        self.process = process
        self.pending_review_action = (description, on_success)
        self.set_actions(True)
        self._log_info(f'Running ARSNT review command: {description}…')
        process.setWorkingDirectory(str(self.connection.working_dir))
        process.setProgram(program)
        process.setArguments(args)
        process.finished.connect(lambda code, status: self._review_cli_finished(process, code, status))
        process.errorOccurred.connect(lambda error: self._review_cli_error(process, error))
        QTimer.singleShot(30000, lambda: process.kill() if self.process is process else None)
        process.start()

    def _release_review_cli(self, process):
        if self.process is not process:
            return None
        action = self.pending_review_action
        self.pending_review_action = self.process = None
        self.set_actions(self.current is not None)
        process.deleteLater()
        return action

    def _review_cli_error(self, process, error):
        if error == QProcess.FailedToStart:
            action = self._release_review_cli(process)
            if action is not None:
                msg = f'ARSNT could not start: {process.errorString()}'
                self._log_info(msg)
                QMessageBox.warning(self, 'Review action failed', msg)

    def _review_cli_finished(self, process, code, status):
        action = self._release_review_cli(process)
        if action is None:
            return
        description, on_success = action
        stdout = bytes(process.readAllStandardOutput()).decode('utf-8', errors='replace').strip()
        stderr = bytes(process.readAllStandardError()).decode('utf-8', errors='replace').strip()
        if status != QProcess.NormalExit or code != 0:
            detail = stderr or stdout or f'ARSNT exited with {code}.'
            self._log_info(f'{description} failed: {detail}')
            QMessageBox.warning(self, 'Review action failed', detail)
            return
        self._log_info(f'{description}: {stdout or "completed."}')
        if on_success is not None:
            on_success()
        self.refresh()

    def open_add_comment_dialog(self):
        pending = self.selected_pending_review()
        if not self.board_fresh or pending is None or pending['review'] != 'Model QC' or self.process is not None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Add Review Comment — {pending['kind']} {pending['name']} v{pending['version']}")
        dialog.resize(480, 260)
        form = QFormLayout(dialog)
        severity_box = QComboBox(dialog)
        severity_box.addItems(list(REVIEW_SEVERITIES))
        item_edit = QLineEdit(dialog)
        item_edit.setPlaceholderText("Optional target, e.g. 'PERMX layer 3' or 'Psat'")
        comment_edit = QPlainTextEdit(dialog)
        comment_edit.setPlaceholderText('Describe the engineering review comment…')
        form.addRow('Severity:', severity_box)
        form.addRow('Item:', item_edit)
        form.addRow('Comment:', comment_edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.Accepted:
            return
        self.submit_review_comment(
            pending['kind'], pending['core_id'], comment_edit.toPlainText(),
            item=item_edit.text(), severity=severity_box.currentText(),
        )

    def submit_review_comment(self, kind: str, version_id: int, text: str, *,
                              item: str | None = None, severity: str = 'change'):
        if not self.board_fresh or self.process is not None or self.reader is None:
            return
        try:
            program, args = self.reader.review_comment_command(
                kind, version_id, text, item=item, severity=severity,
            )
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot post comment', str(exc))
            return
        if QMessageBox.question(
            self, 'Post review comment',
            f'Record a {severity} review comment on {kind} version ID {version_id} via ARSNT Core?'
        ) != QMessageBox.Yes:
            return
        self._run_review_cli(program, args, f'Review comment on {kind} #{version_id}')

    def send_thread_reply(self):
        if not self.board_fresh or self.review_thread_id is None or self.process is not None or self.reader is None:
            return
        reply = self.reply_input.text().strip()
        feedback_id = self.review_thread_id
        try:
            program, args = self.reader.review_reply_command(feedback_id, reply)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot send reply', str(exc))
            return
        if QMessageBox.question(
            self, 'Send thread reply',
            f'Record reviewer reply on feedback #{feedback_id} via ARSNT Core?'
        ) != QMessageBox.Yes:
            return
        self._run_review_cli(program, args, f'Reply on feedback #{feedback_id}', on_success=self.reply_input.clear)

    def open_decision_dialog(self, *, reject: bool):
        pending = self.selected_pending_review()
        if not self.board_fresh or pending is None or self.reader is None:
            return
        is_model = pending['review'] == 'Model QC'
        action = ('reject' if reject else 'approve') if is_model else ('reject-init' if reject else 'accept-init')
        verb = 'Reject' if reject else ('Approve' if is_model else 'Accept Initial State')

        open_changes = 0
        if is_model and self.current and 'reviews' in self.current:
            open_changes = sum(
                1 for row in self.current['reviews']['feedback']
                if row['status'] == 'open' and row['severity'] == 'change'
                and row['model_kind'] == pending['kind'] and row['version_id'] == pending['core_id']
            )

        dialog = QDialog(self)
        dialog.setWindowTitle(f"{verb} — {pending['kind']} {pending['name']}")
        dialog.resize(560, 290)
        layout = QVBoxLayout(dialog)

        info = QLabel(
            f"Target: {pending['review']} · {pending['kind']} {pending['name']}"
            + (f" v{pending['version']}" if pending['version'] is not None else '')
            + f" (Core ID {pending['core_id']})\n\n"
            'ARSNT Core enforces an interactive human terminal confirmation (TTY) for approvals and rejections. '
            'Studio generates the verified Core CLI command without bypassing that safeguard.'
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        if not reject and open_changes:
            warn = QLabel(f'Warning: {open_changes} open "change" comment(s) exist on this version. '
                          'Core blocks approval until change requests are addressed.')
            warn.setStyleSheet('color: #9B1C1C; font-weight: 600;')
            warn.setWordWrap(True)
            layout.addWidget(warn)

        comment_edit = QLineEdit(dialog)
        comment_edit.setPlaceholderText('Required reason for rejection…' if reject else 'Optional review comment…')
        form = QFormLayout()
        form.addRow('Comment:' if not reject else 'Reason (required):', comment_edit)
        layout.addLayout(form)

        cmd_view = QPlainTextEdit(dialog)
        cmd_view.setReadOnly(True)
        cmd_view.setMaximumHeight(68)
        mono = QFont('Monospace')
        mono.setStyleHint(QFont.Monospace)
        cmd_view.setFont(mono)
        layout.addWidget(cmd_view)

        buttons = QDialogButtonBox(dialog)
        copy_btn = buttons.addButton('Copy terminal command', QDialogButtonBox.AcceptRole)
        buttons.addButton(QDialogButtonBox.Close)
        layout.addWidget(buttons)

        def refresh_cmd():
            try:
                cmd = self.reader.review_decision_shell_command(
                    pending['review'], pending['kind'], pending['core_id'], action,
                    comment=comment_edit.text(),
                )
                cmd_view.setPlainText(cmd)
                copy_btn.setEnabled(True)
            except Exception as exc:
                cmd_view.setPlainText(str(exc))
                copy_btn.setEnabled(False)

        comment_edit.textChanged.connect(refresh_cmd)
        refresh_cmd()

        def do_copy():
            text = cmd_view.toPlainText().strip()
            if text and copy_btn.isEnabled():
                QApplication.clipboard().setText(text)
                self._log_info(f'Copied human review command: {text}')
                dialog.accept()

        copy_btn.clicked.connect(do_copy)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def copy_workbench_command(self):
        pending = self.selected_pending_review()
        if not self.board_fresh or pending is None or pending['review'] != 'Model QC' or self.reader is None:
            return
        try:
            cmd = self.reader.review_workbench_shell_command(pending['kind'], pending['core_id'])
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot build workbench command', str(exc))
            return
        QApplication.clipboard().setText(cmd)
        self._log_info(f'Copied ARSNT Review Workbench command: {cmd}')
        self.statusBar().showMessage('Copied ARSNT Review Workbench command to clipboard')

    def data_error(self, process, error):
        if error == QProcess.FailedToStart:
            observation = self.release_observation(process)
            if observation is not None:
                observation.clear(f'Unknown. ARSNT could not start: {process.errorString()}')
                self._log_info(f'ARSNT CLI failed to start: {process.errorString()}')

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
            self._log_info('Raw inbox check completed.' if observation.raw_inbox else 'Loaded inventory read completed.')
        except Exception as exc:
            detail = bytes(process.readAllStandardError()).decode('utf-8', errors='replace')[:1000].strip()
            observation.clear(f'Unknown. {exc}\n{detail}'.strip())
            self._log_info(f'Data observation failed: {exc}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config')
    args = parser.parse_args()
    config = args.config or os.environ.get('ARSNT_CONFIG')
    if not config:
        for candidate in (Path.cwd() / 'arsnt.toml', Path.home() / '.config/arsnt/arsnt.toml'):
            if candidate.is_file():
                config = str(candidate)
                break
    app = QApplication(sys.argv[:1])
    window = Studio(config)
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
