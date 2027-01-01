from __future__ import annotations
import argparse
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QProcess, QProcessEnvironment, QUrl, QDir, QTime, QSize, QThreadPool
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QComboBox, QCheckBox,
    QVBoxLayout, QHBoxLayout, QTabWidget, QTableWidget, QTableWidgetItem, QPlainTextEdit,
    QFileDialog, QMessageBox, QTreeView, QFileSystemModel, QAbstractItemView, QHeaderView,
    QTreeWidget, QTreeWidgetItem, QSplitter, QDockWidget, QToolBar, QToolButton, QMenu, QFrame,
    QLineEdit, QDialog, QDialogButtonBox, QFormLayout, QListWidget, QListWidgetItem, QProgressBar, QScrollArea,
)
from .ai_dispatch import (
    AIClientInfo, build_headless_command, build_interactive_command,
    build_reusable_terminal_launch, build_sign_in_command, build_sign_in_launch, build_tmux_attach_launch,
    console_failure_recovery, detect_clients, find_existing_tmux_pane, reviewer_server_config, send_prompt_to_tmux_pane, TmuxPaneUnsafe, terminal_state,
)
from .artifacts import MODEL_KINDS, inspect_artifact
from .backend import (Connection, StudyReader, REVIEW_SEVERITIES, study_folder, parse_inventory,
                      config_file_exists, config_not_found_message, core_failure_message, core_output_for_log, declared,
                      simulation_failure, started_run,
                      parse_resinsight_launch, viewer_recovery, VIEWER_TASKS)
from .artifacts import task_result_id
from .collaboration import continuation_prompt, task_handover_prompt
from . import evidence as ev
from .theme import apply_theme, make_icon, status_colors
from . import overview as ov
from . import readiness as readiness
from .readiness_worker import ReadReadiness
from . import study_readiness as sr
from . import adoption
from . import remaster_view as rv
from .graph_view import WorkflowGraphPage
from . import review_decision as rd
from . import joint_approval as ja
from . import warning_justifications as wj
from .workbench import NativeQCWorkbench, nothing_recorded, run_interactive_decision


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


COMMAND_LIMIT_S = 30       # a command that only reads or records: longer means it hangs
BUILD_LIMIT_S = 600        # loading data, building a version or a deck with its QC, a report
VIEWER_CHECK_MS = 5000     # how long after a ResInsight launch Studio checks that it is still running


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
        self.remaster = None            # the Remaster shown (Core's record), when a Remaster is selected (#75)
        self.remaster_fresh = False
        self.remaster_names = {}        # selector key -> Remaster name
        self.listed_remasters = []      # Core's last list, kept when it fails to answer
        self.folder = None
        self.process = None
        self.run_number = None
        self.run_process = None                 # a simulation: in the background, so the pages stay usable (#342)
        self.viewer_process = None
        self.ai_process = None
        self.ai_clients: list[AIClientInfo] = []
        self.pending_observation = None
        self.study_readiness_generation = 0     # #284: Core's study readiness, read on a worker
        self.study_readiness_key = None         # (connection, study id, board fingerprint) the page last asked Core for
        self.pending_review_action = None
        self.review_thread_id = None
        self.pending_review_rows = []
        self._stored_review_context = None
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
        self._refresh_ai_clients(None)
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

        # Section header reflecting the active Project Tree item (replaces duplicated tab strip)
        self.view_title_label = QLabel('Workflow')
        self.view_title_label.setObjectName('sectionHeader')
        layout.addWidget(self.view_title_label)

        # Stacked detail workspace driven by the Project Tree (tab bar hidden to avoid duplication)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().hide()
        layout.addWidget(self.tabs, 1)

        # 0: Workflow (with dynamic per-item action bar + right-click context menu)
        self.workflow_page = QWidget()
        wf_layout = QVBoxLayout(self.workflow_page)
        wf_layout.setContentsMargins(8, 8, 8, 8)
        wf_layout.setSpacing(6)
        # The overview can grow with engineering revisions. Its content must scroll
        # rather than setting the minimum height of every tab in the main window.
        self.overview_scroll = QScrollArea()
        self.overview_scroll.setFrameShape(QFrame.NoFrame)
        self.overview_scroll.setWidgetResizable(True)
        self.overview_scroll.setMinimumHeight(140)
        self.overview_scroll.setWidget(self._build_overview())
        wf_layout.addWidget(self.overview_scroll)
        self.workflow_action_layout = QHBoxLayout()
        self.workflow_action_layout.setSpacing(6)
        self.workflow_action_hint = QLabel('Select a workflow item to see available actions (or right-click a row).')
        self.workflow_action_hint.setObjectName('sectionHint')
        self.workflow_action_layout.addWidget(self.workflow_action_hint)
        self.workflow_action_layout.addStretch()
        wf_layout.addLayout(self.workflow_action_layout)
        self.workflow_action_buttons: list[QPushButton] = []

        self.workflow = make_table(['Task', 'State', 'Dependencies', 'Note', 'Result (recorded)'])
        self.workflow.setSelectionMode(QAbstractItemView.SingleSelection)
        self.workflow.setContextMenuPolicy(Qt.CustomContextMenu)
        self.workflow.customContextMenuRequested.connect(self._show_workflow_context_menu)
        self.workflow.itemSelectionChanged.connect(self._on_workflow_selected)
        wf_layout.addWidget(self.workflow, 1)
        self.tabs.addTab(self.workflow_page, make_icon('workflow'), 'Workflow')

        # 1: Agent requests
        request_page = self.request_page = QWidget()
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

        # 2: Data readiness (sub-views driven by Project Tree -> Data Readiness)
        self.data_tabs = QTabWidget()
        self.data_tabs.setDocumentMode(True)
        self.data_tabs.tabBar().hide()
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
        from .activity_view import ActivityTimelinePanel
        self.events = make_table(['At', 'Task', 'Event', 'Actor', 'Detail'])
        self.events.itemSelectionChanged.connect(lambda: self._inspect_table_row('Activity Event', self.events))
        self.activity_panel = ActivityTimelinePanel(self.events)
        self.tabs.addTab(self.activity_panel, make_icon('activity'), 'Activity')

        # 5: Unified Reviews (Pending reviews + Review feedback + interactive Core review controls)
        self.reviews_page = QWidget()
        self.feedback_page = self.reviews_page
        reviews_layout = QVBoxLayout(self.reviews_page)
        reviews_layout.setContentsMargins(8, 8, 8, 8)
        reviews_layout.setSpacing(6)

        self.review_origin = None           # (page, words): where a review link came from, to go back (#32)
        self.review_back_btn = QPushButton('')
        self.review_back_btn.setIcon(make_icon('workflow'))
        self.review_back_btn.clicked.connect(self.return_from_review)
        self.review_back_btn.setVisible(False)
        reviews_layout.addWidget(self.review_back_btn, 0, Qt.AlignLeft)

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
        self.reject_review_btn = QPushButton('Reject…')
        self.reject_review_btn.clicked.connect(lambda: self.open_decision_dialog(reject=True))
        self.approve_together_btn = QPushButton('Approve together…')
        self.approve_together_btn.setIcon(make_icon('pending'))
        self.approve_together_btn.setToolTip('Approve two or more waiting model versions: all or none')
        self.approve_together_btn.clicked.connect(self.open_joint_approval)
        pend_bar.addWidget(self.approve_together_btn)
        pend_bar.addStretch()
        pending_layout.addLayout(pend_bar)
        pend_bar = QHBoxLayout()            # a second row: the page fits a narrow window (#32)
        pend_bar.setSpacing(6)
        self.open_workbench_btn = QPushButton('Open QC && Visualization')
        self.open_workbench_btn.setIcon(make_icon('grid'))
        self.open_workbench_btn.clicked.connect(self.open_selected_workbench)
        pend_bar.addWidget(self.open_workbench_btn)
        self.review_resinsight_btn = QPushButton('Open in ResInsight')
        self.review_resinsight_btn.setIcon(make_icon('grid'))
        self.review_resinsight_btn.setToolTip('Open initial state (deck) or geo static 3D grid in ResInsight')
        self.review_resinsight_btn.clicked.connect(self.open_selected_review_in_resinsight)
        pend_bar.addWidget(self.review_resinsight_btn)
        self.copy_workbench_cmd_btn = QPushButton('Copy CLI')
        self.copy_workbench_cmd_btn.setIcon(make_icon('handover'))
        self.copy_workbench_cmd_btn.setToolTip('Copy the ARSNT Review Workbench terminal command')
        self.copy_workbench_cmd_btn.clicked.connect(self.copy_workbench_command)
        pend_bar.addWidget(self.copy_workbench_cmd_btn)
        pend_bar.addStretch()
        pending_layout.addLayout(pend_bar)

        self.pending_reviews = make_table(['Review', 'Kind', 'Name', 'Version', 'Core ID', 'State'])
        self.pending_reviews.setSelectionMode(QAbstractItemView.SingleSelection)
        self.pending_reviews.itemSelectionChanged.connect(self._on_pending_review_selected)
        self.pending_reviews.cellDoubleClicked.connect(lambda _row, _col: self.open_selected_workbench())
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
        fb_hint.setWordWrap(True)
        fb_bar.addWidget(fb_hint, 1)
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
        reviews_scroll = QScrollArea()      # the lists scroll in a short window; the decision bar stays (#32)
        reviews_scroll.setWidgetResizable(True)
        reviews_scroll.setFrameShape(QFrame.NoFrame)
        reviews_splitter.setMinimumHeight(330)
        reviews_scroll.setWidget(reviews_splitter)
        reviews_layout.addWidget(reviews_scroll, 1)

        # Persistent decision bar: the selected target, what Core and Studio say about deciding on it (#32)
        self.review_decision_bar = QFrame()
        self.review_decision_bar.setObjectName('decisionBar')
        self.review_decision_bar.setFrameShape(QFrame.StyledPanel)
        self.review_decision_bar.setAccessibleName('Review decision')
        bar_layout = QVBoxLayout(self.review_decision_bar)
        bar_layout.setContentsMargins(8, 5, 8, 5)
        bar_layout.setSpacing(2)
        self.review_decision_title = QLabel('Select a pending review to see whether a decision can be recorded.')
        self.review_decision_title.setStyleSheet('font-weight: 700;')
        self.review_decision_title.setWordWrap(True)
        self.review_decision_detail = QLabel('')
        self.review_decision_detail.setWordWrap(True)
        self.review_decision_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bar_top = QHBoxLayout()
        bar_top.addWidget(self.review_decision_title, 1)
        bar_top.addWidget(self.approve_review_btn)      # in the fixed bar: never scrolled away (#32 review)
        bar_top.addWidget(self.reject_review_btn)
        bar_layout.addLayout(bar_top)
        bar_layout.addWidget(self.review_decision_detail)
        reviews_layout.addWidget(self.review_decision_bar)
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
        self.artifact_resinsight_btn = QPushButton('Open in ResInsight')
        self.artifact_resinsight_btn.setIcon(make_icon('grid'))
        self.artifact_resinsight_btn.setToolTip('Open selected run or deck initial state in ResInsight')
        self.artifact_resinsight_btn.clicked.connect(self.open_selected_artifact_in_resinsight)
        art_bar.addWidget(self.artifact_resinsight_btn)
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
        self.send_handover_btn = QPushButton('Send to AI')
        self.send_handover_btn.setIcon(make_icon('handover'))
        self.send_handover_btn.setToolTip('Send prompt to an existing AI terminal in this workspace, or open a reusable one')
        self.send_handover_btn.clicked.connect(self.send_handover_to_ai)
        h_bar.addWidget(self.send_handover_btn)
        self.copy_prompt = QPushButton('Copy continuation prompt')
        self.copy_prompt.setIcon(make_icon('handover'))
        self.copy_prompt.clicked.connect(self.copy_handover)
        h_bar.addWidget(self.copy_prompt)
        h_hint = QLabel('Send directly to your local AI client, open interactively, or copy to clipboard.')
        h_hint.setObjectName('sectionHint')
        h_bar.addWidget(h_hint)
        h_bar.addStretch()
        hl.addLayout(h_bar)
        hl.addWidget(self.handover, 1)
        self.tabs.addTab(self.handover_page, make_icon('handover'), 'AI handover')

        # 8: Native Desktop QC, Visualization & Approval Workbench
        self.workbench_page = NativeQCWorkbench(self)
        self.workbench_page.open_requested.connect(self.launch_embedded_workbench)
        self.workbench_page.stored_fluid_requested.connect(self.launch_stored_fluid)
        self.workbench_page.stored_decision_requested.connect(self.open_stored_decision)
        self.workbench_page.stored_review_guard = lambda reject: self._stored_review_problem(
            self._stored_review_context, reject)
        self.workbench_page.stored_rock_requested.connect(self.launch_stored_rock)
        self.workbench_page.stored_well_requested.connect(self.launch_stored_well)
        self.workbench_page.resinsight_requested.connect(
            lambda kind, vid: (
                self.open_in_resinsight(run_id=vid, label=f'run #{vid}')
                if kind == 'run'
                else self.open_in_resinsight(geo_version_id=vid, label=f'geo static view (ID {vid})')
            )
        )
        self.workbench_page.status_message.connect(self._log_info)
        self.workbench_page.decision_recorded.connect(self.refresh)
        self.workbench_page.back_requested.connect(self.return_from_review)
        self.workbench_page.ask_ai_requested.connect(self.ask_ai_about_review)
        self.workbench_page.board_check = lambda kind, vid: rd.eligibility(
            self.current, (rd.MODEL, kind, vid), fresh=self.board_fresh, connected=self.reader is not None,
            stale_reason=getattr(self, 'stale_reason', ''))
        self.workbench_page.recheck = lambda kind, vid, action, before: self._recheck_decision(
            (rd.MODEL, kind, vid), action, before)
        self.tabs.addTab(self.workbench_page, make_icon('grid'), 'QC && Visualization')

        # 9: Workflow graph (#29)
        self.graph_page = WorkflowGraphPage(lambda target: self.open_target(target, self.graph_page.study_id),
                                            lambda: self.theme_name)
        self.tabs.addTab(self.graph_page, make_icon('workflow'), 'Workflow graph')

        # 10: Readiness (#284): each engineering component as Core gives it; a study opens on it
        self.readiness_page = sr.StudyReadinessPage(self)
        self.readiness_page.evidence_requested.connect(self.show_readiness_evidence)
        self.readiness_page.adoption_requested.connect(self.update_study_baseline)
        self.readiness_page.joint_review_requested.connect(lambda: self.open_joint_approval(from_readiness=True))
        self.tabs.addTab(self.readiness_page, make_icon('status_ready_for_review'), 'Readiness')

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

        # Bottom dock (tabbed with Result Info): AI Console for direct local AI client turns
        self.ai_dock = QDockWidget('AI Console', self)
        self.ai_dock.setObjectName('AIConsoleDock')
        self.ai_dock.setAllowedAreas(Qt.BottomDockWidgetArea | Qt.TopDockWidgetArea)
        ai_container = QWidget()
        ai_layout = QVBoxLayout(ai_container)
        ai_layout.setContentsMargins(6, 4, 6, 4)
        ai_layout.setSpacing(4)

        ai_bar = QHBoxLayout()
        ai_bar.setSpacing(6)
        self.ai_stop_btn = QPushButton('Stop')
        self.ai_stop_btn.clicked.connect(self.stop_ai_turn)
        ai_bar.addWidget(self.ai_stop_btn)

        self.ai_sign_in_btn = QPushButton('Open terminal to sign in')
        self.ai_sign_in_btn.setToolTip('Start the AI client in a terminal in the workspace folder, so you can sign '
                                       'in yourself. Studio never handles your credentials.')
        self.ai_sign_in_btn.clicked.connect(self.open_client_for_sign_in)
        self.ai_sign_in_btn.setVisible(False)
        self._sign_in_for = None        # (client key, workspace folder) the button was offered for
        ai_bar.addWidget(self.ai_sign_in_btn)

        ai_clear_btn = QPushButton('Clear')
        ai_clear_btn.clicked.connect(lambda: self.ai_console_view.clear())
        ai_bar.addWidget(ai_clear_btn)

        self.ai_status_label = QLabel('Idle')
        self.ai_status_label.setObjectName('sectionHint')
        ai_bar.addWidget(self.ai_status_label)
        ai_bar.addStretch()
        ai_layout.addLayout(ai_bar)

        self.ai_console_view = QPlainTextEdit()
        self.ai_console_view.setReadOnly(True)
        self.ai_console_view.setMaximumBlockCount(1000)
        self.ai_console_view.setFont(mono)
        self.ai_console_view.setPlaceholderText(
            'Use "Send to AI" on any Workflow item or in AI Handover to stream a local AI client turn here.'
        )
        ai_layout.addWidget(self.ai_console_view, 1)
        self.ai_dock.setWidget(ai_container)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.ai_dock)
        self.tabifyDockWidget(self.info_dock, self.ai_dock)
        self._build_evidence_dock()
        self.info_dock.raise_()

    def _build_evidence_dock(self):
        """Ask an AI client about selected evidence (#33): attach, preview exactly what is sent, then Send."""
        self.evidence_items: list[ev.Evidence] = []
        self.evidence_stale: dict[tuple, str] = {}
        self.evidence_built_for = None
        self.evidence_dock = QDockWidget('Ask AI about Evidence', self)
        self.evidence_dock.setObjectName('AIEvidenceDock')
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        self.evidence_status = QLabel()
        self.evidence_status.setWordWrap(True)
        self.evidence_status.setObjectName('sectionHint')
        lay.addWidget(self.evidence_status)
        adds = QHBoxLayout()
        self.evidence_add_buttons = {}
        for key, text, slot in (('task', 'Add Selected Task', self.add_task_evidence),
                                ('feedback', 'Add Selected Feedback', self.add_feedback_evidence),
                                ('pinned', 'Add Pinned Finding / Plot Point', self.add_pinned_evidence),
                                ('artifact', 'Add Selected Artifact', self.add_artifact_evidence)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            adds.addWidget(btn)
            self.evidence_add_buttons[key] = btn
        adds.addStretch()
        lay.addLayout(adds)
        self.evidence_list = QListWidget()
        self.evidence_list.setMaximumHeight(110)
        self.evidence_list.itemChanged.connect(lambda _i: self.update_evidence_controls())
        lay.addWidget(self.evidence_list)
        form = QHBoxLayout()
        form.addWidget(QLabel('Request:'))
        self.evidence_request = QComboBox()
        for key, (label, _text) in ev.REQUEST_TYPES.items():
            self.evidence_request.addItem(label, key)
        self.evidence_request.currentIndexChanged.connect(lambda _i: self.update_evidence_controls())
        form.addWidget(self.evidence_request)
        form.addWidget(QLabel('Question:'))
        self.evidence_question = QLineEdit()
        self.evidence_question.setPlaceholderText('What do you want to know? (optional)')
        self.evidence_question.textChanged.connect(lambda _t: self.update_evidence_controls())
        form.addWidget(self.evidence_question, 1)
        lay.addLayout(form)
        self.evidence_preview = QPlainTextEdit()
        self.evidence_preview.setPlaceholderText('Build the preview: this exact text, with any edits, is what Send '
                                                 'sends.')
        lay.addWidget(self.evidence_preview, 1)
        bar = QHBoxLayout()
        self.evidence_build_btn = QPushButton('Build Preview')
        self.evidence_build_btn.clicked.connect(self.build_evidence_preview)
        self.evidence_send_btn = QPushButton('Send')
        self.evidence_send_btn.clicked.connect(self.send_evidence)
        self.evidence_clear_btn = QPushButton('Clear')
        self.evidence_clear_btn.clicked.connect(self.clear_evidence)
        self.evidence_hint = QLabel()
        self.evidence_hint.setObjectName('sectionHint')
        self.evidence_hint.setWordWrap(True)
        for w in (self.evidence_build_btn, self.evidence_send_btn, self.evidence_clear_btn):
            bar.addWidget(w)
        bar.addWidget(self.evidence_hint, 1)
        lay.addLayout(bar)
        scroll = QScrollArea()              # fits a short window (#32)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(box)
        self.evidence_dock.setWidget(scroll)
        self.evidence_dock.visibilityChanged.connect(
            lambda visible: visible and self.update_evidence_controls(observe=True))
        self.addDockWidget(Qt.BottomDockWidgetArea, self.evidence_dock)
        self.tabifyDockWidget(self.info_dock, self.evidence_dock)

    # ------------------------------------------------------------ Ask AI about evidence (#33)
    def _evidence_inputs(self):
        keys = tuple(item.key for item in self._checked_evidence())
        return (self.evidence_request.currentData(), self.evidence_question.text(), keys)

    def _checked_evidence(self) -> list:
        out = []
        for i in range(self.evidence_list.count()):
            row = self.evidence_list.item(i)
            if row.checkState() == Qt.Checked and i < len(self.evidence_items):
                out.append(self.evidence_items[i])
        return out

    def _show_evidence_list(self):
        self.evidence_list.blockSignals(True)
        checked = {item.key for item in self._checked_evidence()}
        self.evidence_list.clear()
        for item in self.evidence_items:
            why = self.evidence_stale.get(item.key)
            row = QListWidgetItem(f'{item.label}' + (f'  —  STALE: {why}' if why else ''))
            if why:
                row.setFlags(row.flags() & ~Qt.ItemIsUserCheckable & ~Qt.ItemIsEnabled)
                row.setCheckState(Qt.Unchecked)
            else:
                row.setFlags(row.flags() | Qt.ItemIsUserCheckable)
                row.setCheckState(Qt.Checked if item.key in checked or item.key not in self._listed_keys else
                                  Qt.Unchecked)
            self.evidence_list.addItem(row)
        self._listed_keys = {item.key for item in self.evidence_items}
        self.evidence_list.blockSignals(False)
        self.update_evidence_controls()

    _listed_keys: set = set()

    def _add_evidence(self, item):
        if item.kind == 'remaster':                  # #75: a Remaster is its own project
            if not self.remaster_fresh or self.remaster is None or item.study_id != self.remaster['id']:
                return
        elif self.current is None or item.study_id != self.current['study']['id']:
            return
        if any(i.key == item.key for i in self.evidence_items):
            self.statusBar().showMessage('That evidence is already attached.')
            return
        if self.evidence_items and self.evidence_items[0].study_id != item.study_id:
            return
        self.evidence_items.append(item)
        self._show_evidence_list()
        self.evidence_dock.setVisible(True)
        self.evidence_dock.raise_()

    def add_task_evidence(self):
        row = self.selected_workflow_task() if self.board_fresh else None
        if row is None:
            self.statusBar().showMessage('Select a workflow task first.')
            return
        self._add_evidence(ev.from_task(self.current, row))

    def _selected_feedback_row(self):
        if self.current is None or self.review_thread_id is None:
            return None
        reviews = self.current.get('reviews')
        rows = reviews['feedback'] if reviews else [{**r, 'status': 'open'} for r in self.current['open_feedback']]
        return next((r for r in rows if r['id'] == self.review_thread_id), None)

    def add_feedback_evidence(self):
        row = self._selected_feedback_row() if self.board_fresh else None
        if row is None:
            self.statusBar().showMessage('Select a feedback item in Reviews first.')
            return
        self._add_evidence(ev.from_feedback(self.current, row))

    def add_pinned_evidence(self):
        pinned = self.workbench_page.pinned_evidence() if self.board_fresh else None
        if pinned is None:
            self.statusBar().showMessage('Pin a QC finding or a plot point in the QC workbench first.')
            return
        self._add_evidence(ev.from_workbench(self.current, pinned))

    def ask_ai_about_review(self):
        """Ask AI from the QC workbench (#32): the pinned finding or point, or the version under review."""
        found = self.workbench_page.version_evidence() if self.board_fresh else None
        if found is None:
            self.statusBar().showMessage('Load a model version in the QC workbench first.')
            return
        self._add_evidence(ev.from_workbench(self.current, found))

    def add_artifact_evidence(self):
        artifact = self.selected_artifact() if self.board_fresh else None
        if artifact is None:
            self.statusBar().showMessage('Select an artifact in the catalog first.')
            return
        self._add_evidence(ev.from_artifact(self.current, artifact))

    def clear_evidence(self):
        self.evidence_items, self.evidence_stale, self.evidence_built_for = [], {}, None
        self.evidence_preview.clear()
        self._show_evidence_list()

    def _evidence_after_refresh(self):
        """Mark what the new board contradicts: another study, or a record that moved on."""
        if self.evidence_items and self.current is None and self.remaster is not None:      # #75
            for item in self.evidence_items:
                why = rv.recheck(item, self.remaster) if item.kind == 'remaster' else \
                    f'it belongs to study {item.study}, not Remaster {self.remaster["name"]}'
                if why:
                    self.evidence_stale[item.key] = why
            self._show_evidence_list()
            self.update_evidence_controls(observe=True)
            return
        if not self.evidence_items or self.current is None:
            self.update_evidence_controls(observe=True)
            return
        for item in self.evidence_items:
            if item.kind == 'remaster':
                self.evidence_stale[item.key] = f'it belongs to Remaster {item.study}, not study ' \
                                                f'{self.current["study"]["name"]}'
                continue
            if item.study_id != self.current['study']['id']:
                self.evidence_stale[item.key] = f'it belongs to study {item.study}, not {self.current["study"]["name"]}'
                continue
            known = item.kind == 'task' or (item.kind == 'artifact' and 'artifacts' in self.current) or \
                (item.kind not in ('task', 'artifact') and 'reviews' in self.current)
            why = ev.recheck(item, self.current) if known else None
            if why:
                self.evidence_stale[item.key] = why
        self._show_evidence_list()
        self.update_evidence_controls(observe=True)

    def build_evidence_preview(self):
        items = self._checked_evidence()
        try:
            text = ev.compose(self.evidence_request.currentData(), self.evidence_question.text(), items,
                              workspace=str(self.connection.working_dir) if self.connection else '',
                              config=str(self.connection.config) if self.connection else '',
                              stamp=QTime.currentTime().toString(Qt.ISODate))
        except ValueError as exc:
            self.evidence_hint.setText(str(exc))
            return
        self.evidence_preview.setPlainText(text)
        self.evidence_built_for = self._evidence_inputs()
        self.update_evidence_controls()

    def _evidence_send_blocker(self) -> str | None:
        client = self.selected_ai_client()
        if self.connection is None:
            return 'Connect a workspace first.'
        if not (self.board_fresh or self.remaster_fresh):
            return 'The board is stale: refresh it first.'
        if client is None:
            return 'No local AI client is available.'
        reviewer = self._reviewer_blocker(client)
        if reviewer:
            return reviewer
        if not self._can_send_to_ai():
            return 'An AI console turn is still running.'
        if not self._checked_evidence():
            return 'Attach and tick at least one piece of evidence.'
        if self.evidence_built_for != self._evidence_inputs():
            return 'The evidence or request changed: build the preview again.'
        if not self.evidence_preview.toPlainText().strip():
            return 'The preview is empty.'
        return None

    def update_evidence_controls(self, *, observe: bool = False):
        """observe: look at the client's terminal again (tmux); otherwise the last observation is shown."""
        if not hasattr(self, 'evidence_send_btn'):
            return
        client = self.selected_ai_client()
        if observe or getattr(self, '_evidence_observed_for', None) != (client and client.key,
                                                                          self.selected_ai_mode()):
            self._evidence_terminal = None
            if client and self.selected_ai_mode() == 'terminal' and self.connection is not None \
                    and self.evidence_dock.isVisible():
                self._evidence_terminal = terminal_state(self.connection.working_dir, client.key)
                self._evidence_observed_for = (client.key, self.selected_ai_mode())
        task = self.selected_workflow_task() if self.current else None
        if client is None:
            state = 'no local AI client found on PATH'
        elif self.ai_process is not None:
            state = 'a console turn is running'
        elif self.selected_ai_mode() == 'terminal':
            state = self._evidence_terminal or 'terminal not checked yet'
        else:
            state = 'idle'
        mode = self.ai_mode_combo.currentText()
        self.evidence_status.setText(
            f"Client: {client.label + ' (' + client.executable + ')' if client else 'none'} · Mode: {mode} · "
            f"State: {state} · Sign-in: not checked (Studio can't see it; the client reports it when it runs) · "
            f"Current task: {task['task'] + ' (' + task['status'] + ')' if task else 'none selected'}")
        blocker = self._evidence_send_blocker()
        self.evidence_send_btn.setEnabled(blocker is None)
        self.evidence_build_btn.setEnabled(bool(self._checked_evidence()))
        self.evidence_hint.setText(blocker or f'Ready: Send sends the preview above to {client.label}.')
        has_board = bool(self.board_fresh and self.current)
        for btn in self.evidence_add_buttons.values():
            btn.setEnabled(has_board)

    def _evidence_still_current(self, items) -> bool:
        """Read the study again and compare each item with it: nothing goes out that the database no longer says.
        Warns and returns False when something changed."""
        study_id = items[0].study_id
        if items[0].kind == 'remaster':               # #75: read the Remaster again through Core
            try:
                fresh = self.reader.remaster(items[0].study, fresh=True)
            except Exception as exc:
                QMessageBox.warning(self, 'Not sent', f'Could not read the Remaster again: {exc}')
                return False
            if self.remaster is None or self.remaster['id'] != study_id:
                QMessageBox.warning(self, 'Not sent', 'The selected project changed. Nothing was sent.')
                return False
            problems = {item.key: why for item in items if (why := rv.recheck(item, fresh))}
            if problems:
                self.evidence_stale.update(problems)
                self._show_evidence_list()
                self.update_evidence_controls()
                QMessageBox.warning(self, 'Not sent', 'Nothing was sent: some evidence is no longer current.\n\n'
                                    + '\n'.join(f'• {why}' for why in problems.values()))
                return False
            return True
        try:
            fresh = self.reader.snapshot(study_id, include_artifacts=True, include_reviews=True)
        except Exception as exc:
            QMessageBox.warning(self, 'Not sent', f'Could not read the study again: {exc}')
            return False
        if self.current is None or self.current['study']['id'] != study_id:
            QMessageBox.warning(self, 'Not sent', 'The selected study changed. Nothing was sent.')
            return False
        problems = {item.key: why for item in items if (why := ev.recheck(item, fresh))}
        if problems:
            self.evidence_stale.update(problems)
            self._show_evidence_list()
            self.update_evidence_controls()
            QMessageBox.warning(self, 'Not sent', 'Nothing was sent: some evidence is no longer current.\n\n'
                                + '\n'.join(f'• {why}' for why in problems.values())
                                + '\n\nRemove or re-add it, then build the preview again.')
            return False
        return True

    def send_evidence(self):
        blocker = self._evidence_send_blocker()
        if blocker:
            QMessageBox.warning(self, 'Not sent', blocker)
            return
        items = self._checked_evidence()
        if not self._evidence_still_current(items):
            return
        client = self.selected_ai_client()
        text = self.evidence_preview.toPlainText()
        if QMessageBox.question(
                self, 'Send evidence to AI client',
                f'Send exactly the preview ({len(text)} characters, {len(items)} attachment(s)) to {client.label} '
                f'via {self.ai_mode_combo.currentText()}?\n\nThe client runs under its own identity and the '
                f'workspace permissions; human review decisions stay with you.') != QMessageBox.Yes:
            self._log_info('Evidence not sent: cancelled.')
            return
        # The question stayed open as long as the engineer liked: check everything again (#59)
        blocker = self._evidence_send_blocker()
        if blocker or self.selected_ai_client() is not client or self._checked_evidence() != items \
                or self.evidence_preview.toPlainText() != text:
            QMessageBox.warning(self, 'Not sent', 'Nothing was sent: '
                                + (blocker or 'the client, the evidence or the preview changed while you decided.'))
            return
        if not self._evidence_still_current(items):
            return
        label = 'evidence: ' + '; '.join(item.label for item in items)
        self._log_info(f'Sending {len(items)} piece(s) of evidence to {client.label}: '
                       + '; '.join(item.label for item in items))
        self.send_prompt_to_ai(text, label=label, confirmed=True)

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

        # AI Client selector toolbar (top-level client & dispatch mode controls)
        self.ai_toolbar = QToolBar('AI Client', self)
        self.ai_toolbar.setObjectName('AIClientToolBar')
        self.ai_toolbar.setMovable(True)
        self.ai_toolbar.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.TopToolBarArea, self.ai_toolbar)

        self.ai_toolbar.addWidget(QLabel('  AI Client: '))
        self.ai_client_combo = QComboBox()
        self.ai_client_combo.setMinimumWidth(190)
        self.ai_client_combo.currentIndexChanged.connect(self._update_ai_controls)
        self.ai_toolbar.addWidget(self.ai_client_combo)

        self.ai_toolbar.addWidget(QLabel('  Mode: '))
        self.ai_mode_combo = QComboBox()
        self.ai_mode_combo.addItem('Reuse terminal', 'terminal')
        self.ai_mode_combo.addItem('In-Studio console', 'console')
        self.ai_mode_combo.setToolTip(
            'Reuse terminal: detects an existing AI terminal for this workspace and sends to it (or opens one reusable terminal).\n'
            'In-Studio console: runs a headless turn and streams output here.'
        )
        self.ai_mode_combo.currentIndexChanged.connect(self._update_ai_controls)
        self.ai_toolbar.addWidget(self.ai_mode_combo)

        self.ai_toolbar.addWidget(QLabel('  '))
        self.ai_continue_check = QCheckBox('Continue session')
        self.ai_continue_check.setToolTip('Pass --continue to clients that support resuming the latest conversation')
        self.ai_toolbar.addWidget(self.ai_continue_check)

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

        self.actions_toolbar.addSeparator()
        self.resinsight_run_action = QAction(make_icon('grid'), 'Run Results (3D & Summary)', self)
        self.resinsight_run_action.triggered.connect(self.open_study_run_in_resinsight)
        self.resinsight_init_action = QAction(make_icon('grid'), 'Initial State (Time Zero)', self)
        self.resinsight_init_action.triggered.connect(self.open_study_init_in_resinsight)
        self.resinsight_geo_action = QAction(make_icon('grid'), 'Geo Static View (3D Grid)', self)
        self.resinsight_geo_action.triggered.connect(self.open_study_geo_in_resinsight)

        self.resinsight_menu = QMenu(self)
        self.resinsight_menu.addAction(self.resinsight_run_action)
        self.resinsight_menu.addAction(self.resinsight_init_action)
        self.resinsight_menu.addAction(self.resinsight_geo_action)

        self.resinsight_toolbar_btn = QToolButton(self)
        self.resinsight_toolbar_btn.setIcon(make_icon('grid'))
        self.resinsight_toolbar_btn.setText('Open in ResInsight')
        self.resinsight_toolbar_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.resinsight_toolbar_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.resinsight_toolbar_btn.setMenu(self.resinsight_menu)
        self.resinsight_toolbar_btn.setToolTip(
            'Open the active study run results, deck initial state, or geo static 3D grid in ResInsight'
        )
        self.resinsight_toolbar_btn.clicked.connect(self.open_smart_resinsight)
        self.actions_toolbar.addWidget(self.resinsight_toolbar_btn)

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
        view_menu.addAction(self.ai_dock.toggleViewAction())
        view_menu.addAction(self.evidence_dock.toggleViewAction())
        view_menu.addSeparator()
        view_menu.addAction(self.workspace_toolbar.toggleViewAction())
        view_menu.addAction(self.study_toolbar.toggleViewAction())
        view_menu.addAction(self.ai_toolbar.toggleViewAction())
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
        resinsight_submenu = study_menu.addMenu('Open in ResInsight')
        resinsight_submenu.addAction(self.resinsight_run_action)
        resinsight_submenu.addAction(self.resinsight_init_action)
        resinsight_submenu.addAction(self.resinsight_geo_action)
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
        self.run_badge = QLabel('')             # a simulation started here, and for how long (#342)
        self.run_badge.setObjectName('runBadge')
        self.run_badge.hide()
        bar.addPermanentWidget(self.run_badge)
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
        self.addDockWidget(Qt.BottomDockWidgetArea, self.ai_dock)
        self.tabifyDockWidget(self.info_dock, self.ai_dock)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.evidence_dock)
        self.tabifyDockWidget(self.info_dock, self.evidence_dock)
        self.info_dock.raise_()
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
        self.workbench_page.set_theme(self.theme_name)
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
            self.workbench_page.set_model_versions(snap['reviews'].get('model_versions', []))
            self.workbench_page.set_study(snap['study']['name'])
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
            open_reqs = open_fb = event_count = artifact_count = 0
            tasks = []
            pending_count = None
            root_label = 'No study selected' if self.reader else 'No workspace connected'
            if self.remaster is not None:
                root_label = f"{self.remaster['name']} · Remaster ({self.remaster['status']})"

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

        add_node(root, 'Readiness', 'status_ready_for_review', 10)                       # #284: first, the landing page
        counted = ov.progress(self.current) if self.current is not None else None      # the overview's count
        wf_label = f'Workflow ({counted.done}/{counted.applicable})' if tasks and counted else 'Workflow'
        add_node(root, wf_label, 'workflow', 0)
        add_node(root, 'Workflow Graph', 'workflow', 9)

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
        add_node(collab_group, 'QC & Visualization', 'grid', 8)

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
        tab_index = self.tabs.currentIndex()
        sub_index = self.data_tabs.currentIndex() if tab_index == 2 else None
        if tab_index == 2 and sub_index is not None:
            title = f'Data Readiness — {self.data_tabs.tabText(sub_index)}'
        else:
            title = self.tabs.tabText(tab_index) or 'Workspace'
        self.view_title_label.setText(title)
        if self._syncing_nav:
            return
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
            counted = ov.progress(self.current)
            add_group('Study', [
                ('Name', st['name']),
                ('Status', st['status']),
                ('Tasks done', f'{counted.done} of {counted.applicable} applicable'),
                ('Open requests', str(len(self.current['requests']))),
                ('Open feedback', str(len(self.current.get('open_feedback', [])))),
                ('Requirement', st.get('requirement') or '—'),
            ])
        elif self.remaster is not None:
            r = self.remaster
            verdict = rv.comparison_verdict(r)
            add_group('Remaster', [
                ('Name', r['name']),
                ('Project ID', r['id']),
                ('Status', r['status']),
                ('Comparison', verdict.badge),
                ('Source', (r.get('source') or {}).get('name') or '—'),
                ('Updated', r.get('updated') or '—'),
                ('Folder', r['root']),
            ])
        else:
            add_group('Study', [
                ('State', 'No study selected' if self.reader else 'Disconnected'),
            ])

        add_group('Workspace', [
            ('Mode', 'Read-only'),
            ('Board state', 'Fresh' if self.board_fresh or self.remaster_fresh else
             ('Stale' if self.reader else 'Disconnected')),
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
        has_client = self.selected_ai_client() is not None
        self.send_handover_btn.setEnabled(can_copy and has_client and self._can_send_to_ai())
        for observation in (self.loaded_data, self.raw_inbox):
            observation.check.setEnabled(active and self.process is None)
        self.read_loaded_action.setEnabled(active and self.process is None)
        self.check_inbox_action.setEnabled(active and self.process is None)
        can_folder = active and self.folder is not None
        self.open_folder.setEnabled(can_folder)
        self.open_folder_action.setEnabled(can_folder)
        self.open_file.setEnabled(can_folder)
        self.refresh_action.setEnabled(self.reader is not None)
        self.workbench_page.set_active(active and self.process is None)
        self.overview_review_btn.setEnabled(active and self.process is None and self.overview_review is not None)
        self.overview_models.setEnabled(active and self.process is None)
        self.update_workflow_actions()
        self.update_resinsight_actions()
        self.update_artifact_action()
        self.update_review_actions()

    def refresh_detail_tab(self, _index):
        if self.tabs.currentWidget() in (self.artifact_page, self.reviews_page,
                                         self.handover_page, self.workbench_page):
            self.refresh()
        elif self.tabs.currentWidget() is self.readiness_page:
            self.study_readiness_key = None               # entering the page asks Core again
            self.load_study_readiness()

    # ---- #284: study readiness -------------------------------------------------------------------------------

    def _board_fingerprint(self) -> str:
        """What the board shows that readiness follows; Core is asked again when it changes (not every 5 s tick)."""
        snap = self.current or {}
        return json.dumps([snap.get('tasks'), snap.get('model_versions'), snap.get('pending_reviews'),
                           [e.get('id') for e in (snap.get('events') or [])[:1]]], default=str, sort_keys=True)

    def load_study_readiness(self):
        """Ask Core for the study's readiness, when the Readiness page shows and the board changed (#284 D1)."""
        if self.tabs.currentWidget() is not self.readiness_page:
            return
        if self.current is None or not self.board_fresh or self.connection is None:
            self.study_readiness_key = None
            self.readiness_page.clear('Select a study to see its readiness.' if self.reader else
                                      'Connect a workspace to see a study\'s readiness.')
            return
        key = (self.connection, self.current['study']['id'], self._board_fingerprint())
        if key == self.study_readiness_key:
            return
        self.study_readiness_key = key
        self.study_readiness_generation += 1
        name = self.current['study']['name']
        self.readiness_page.set_loading(name)
        job = sr.ReadStudyReadiness(self.study_readiness_generation, self.connection, name)
        job.signals.guarded_adoption.connect(self._study_adoption_capability, Qt.QueuedConnection)
        job.signals.finished.connect(self._study_readiness_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _study_adoption_capability(self, generation, supported):
        if generation == self.study_readiness_generation and self.board_fresh:
            self.readiness_page.set_adoption_capability(supported)

    def _study_readiness_finished(self, generation, data, error):
        if (generation != self.study_readiness_generation or self.current is None or not self.board_fresh
                or self.study_readiness_key != (self.connection, self.current['study']['id'], self._board_fingerprint())):
            return
        if data is not None and data.get('study') != self.current['study']['name']:
            return                                      # another study is shown now
        if error == 'Core does not declare study readiness.':
            self.readiness_page.set_not_provided()      # D6: an older Core
        elif error:
            self.study_readiness_key = None             # try again on the next refresh
            self.readiness_page.set_error(error)
        else:
            self.readiness_page.set_data(data)

    def _adoption_context(self):
        if (not self.board_fresh or self.current is None or self.reader is None or self.connection is None
                or self.process is not None or self.tabs.currentWidget() is not self.readiness_page
                or self.study_readiness_key != (self.connection, self.current['study']['id'], self._board_fingerprint())):
            return None
        observation = self.readiness_page.adoption_observation()
        target = adoption.bind(*observation, self.current) if observation else None
        if target is not None:
            return self.connection, self.study_readiness_generation, target
        return None

    def _refresh_after_adoption(self):
        self.study_readiness_generation += 1
        self.study_readiness_key = None
        self.readiness_page.clear('Refresh Readiness to see the current study baseline.')
        self.refresh()

    def update_study_baseline(self):
        context = self._adoption_context()
        if context is None:
            QMessageBox.warning(self, 'Cannot update baseline', 'The selection changed. Refresh Readiness first.')
            self._refresh_after_adoption()
            return
        _, _, target = context
        if QMessageBox.question(self, 'Update study baseline', target.confirmation(),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        # The modal dialog can process board refreshes, study switches or other actions.
        if self._adoption_context() != context:
            QMessageBox.warning(self, 'Cannot update baseline', 'The displayed study or revision changed. Review it again.')
            self._refresh_after_adoption()
            return
        try:
            program, args = self.reader.guarded_adoption_command(target)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot update baseline', str(exc))
            self._refresh_after_adoption()
            return
        if self._adoption_context() != context:
            QMessageBox.warning(self, 'Cannot update baseline', 'The displayed study or revision changed. Review it again.')
            self._refresh_after_adoption()
            return
        self.study_readiness_generation += 1
        self.readiness_page.set_loading(target.study)
        self._run_review_cli(program, args, f'Update {target.kind} baseline in {target.study}',
                             on_result=lambda stdout, stderr, code, normal:
                             self._adoption_finished(target, stdout, stderr, code, normal))

    def _adoption_finished(self, target, stdout, stderr, code, normal):
        try:
            if not normal or code != 0:
                title = 'Baseline update not confirmed'
                message = (core_failure_message(stdout, stderr, code) +
                           '\n\nRefresh and check the actual adopted revision before trying again.')
                QMessageBox.warning(self, title, message)
                return
            try:
                affected = adoption.parse_result(stdout, target)
            except ValueError as exc:
                QMessageBox.warning(self, 'Baseline update: outcome unknown', str(exc) +
                                    '\nRefresh and check the actual adopted revision before trying again.')
                return
            waiting = ', '.join(affected) if affected else 'None newly reset by this operation'
            QMessageBox.information(self, 'Study baseline updated',
                                    f'{target.study}: {target.kind} now uses version ID {target.after}.\n'
                                    f'Core reports tasks waiting again: {waiting}.\n'
                                    'Check refreshed Readiness for the next build or run. Historical cases and runs are retained.')
        finally:
            self._refresh_after_adoption()

    def show_readiness_evidence(self, target):
        """D4: open the page that already holds the evidence; nothing new is drawn, no action is run."""
        if not target or not self.board_fresh or self.reader is None:
            return
        kind, ident = target
        if kind == 'init':
            self.launch_stored_init(ident)
            return
        self.tabs.setCurrentWidget(self.workbench_page)  # entering this page refreshes again
        if not self.workbench_page.select_model_version(kind, ident):
            self.statusBar().showMessage(f'{kind} version {ident} is not in the QC workbench list.')
            return
        opener = {'fluid': self.launch_stored_fluid, 'res': self.launch_stored_rock,
                  'well': self.launch_stored_well}.get(kind)
        if opener is not None:
            opener(ident)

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
            self.workflow_page: ('Workflow Task', self.workflow),
            self.artifact_page: ('Artifact', self.artifact_table),
            self.activity_panel: ('Activity Event', self.events),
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
        e = self.review_eligibility(pending)
        self.approve_review_btn.setEnabled(active and e is not None and e.approve)
        self.reject_review_btn.setEnabled(active and e is not None and e.reject)
        self._show_review_decision(e)
        joint = active and len(self._joint_candidates()) >= 2
        self.approve_together_btn.setEnabled(joint)
        if hasattr(self, 'readiness_page'):
            self.readiness_page.set_adoption_active(active)
            self.readiness_page.joint_review_btn.setEnabled(
                joint and self.reader is not None and
                declared(self.reader.contract, 'review approve-together', '--model') and
                len(self._contextual_joint_candidates()) >= 2)
        self.open_workbench_btn.setEnabled(active and is_model)
        can_ri = active and pending is not None and (
            pending['review'] == 'Initial state' or (is_model and pending['kind'] == 'geo')
        )
        self.review_resinsight_btn.setEnabled(can_ri)
        self.copy_workbench_cmd_btn.setEnabled(active and is_model)
        can_reply = active and self.review_thread_id is not None and bool(self.reply_input.text().strip())
        self.reply_input.setEnabled(bool(self.board_fresh and self.review_thread_id is not None and self.process is None))
        self.send_reply_btn.setEnabled(can_reply)

    def review_eligibility(self, pending=None):
        """rd.Eligibility of a pending review row (the selected one by default), on the board as it is."""
        pending = pending or self.selected_pending_review()
        if pending is None:
            return None
        return rd.eligibility(self.current, (pending['review'], pending['kind'], pending['core_id']),
                              fresh=self.board_fresh, connected=self.reader is not None,
                              stale_reason=getattr(self, 'stale_reason', ''))

    def _joint_candidates(self):
        return ja.candidates(self.current, fresh=self.board_fresh, connected=self.reader is not None)

    def _contextual_joint_candidates(self):
        return [e for e in self._joint_candidates()
                if rd.shown(e).get('qc_report') and rd.shown(e).get('submitted')]

    def _core_findings(self, e) -> tuple[list[dict], str]:
        """What QC found for the version e shows, as Core lists it, and why it couldn't be read ('' when it was).
        Core refuses an approval without a justification it needs, so a failed read never lets one through."""
        _, kind, version_id = e.target
        try:
            target = readiness.target_for(self.current, kind, version_id)
            if target is None:
                raise ValueError('the version is not on the board')
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                data = self.reader.read_review_readiness(target)
            finally:
                QApplication.restoreOverrideCursor()
            if not wj.declared_by(self.reader.contract):
                return [], ''                    # an older Core: it asks for none
            if data.get(wj.FIELD) is None:       # not as submitted: Core's guard says why
                raise ValueError(data['legacy_review']['message'])
            return wj.parse(data[wj.FIELD]), ''
        except Exception as exc:
            return [], f"What QC found could not be read ({str(exc).rstrip('.')}). ARSNT Core checks it again."

    def _show_review_decision(self, e):
        if e is None:
            self.review_decision_title.setText('Select a pending review to see whether a decision can be recorded.')
            self.review_decision_detail.setText('')
            return
        self.review_decision_title.setText(e.summary())
        lines = [f'⚠ {b}' for b in e.blockers] + [f'· {n}' for n in e.notes]
        if e.approve or e.reject:
            lines.append(f"Recording needs the confirmation word '{e.confirm_word if e.approve else 'reject'}'"
                         + (" (or 'reject')" if e.approve and e.reject else '') + ', typed by you.')
        self.review_decision_detail.setText('\n'.join(lines))

    def _set_review_origin(self):
        """Remember the task the engineer was on before a review link, to go back to it (#32)."""
        page = self.tabs.currentWidget()
        if page is self.graph_page and self.graph_page.selected():
            self.review_origin = (page, f'Back to {self.graph_page.selected()} in the Workflow Graph')
        elif page is self.workflow_page and self.selected_workflow_task():
            self.review_origin = (page, f"Back to {self.selected_workflow_task()['task']} in Workflow")
        elif page not in (self.reviews_page, self.workbench_page):
            self.review_origin = None
        self._show_review_origin()

    def _show_review_origin(self):
        words = self.review_origin[1] if self.review_origin else ''
        for button in (self.review_back_btn, self.workbench_page.back_btn):
            button.setText(words)
            button.setVisible(bool(words))

    def _from_task(self, go):
        """A Workflow table button into a review: remember the task first, for the way back."""
        self._set_review_origin()
        go()

    def return_from_review(self):
        if self.review_origin is not None:
            self.tabs.setCurrentWidget(self.review_origin[0])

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
             'version': None, 'core_id': row['id'],
             'state': 'Waiting again' if row.get('since') else 'Awaiting decision'}     # #73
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

    # ------------------------------------------------------------ Workflow task actions
    def selected_workflow_task(self) -> dict | None:
        if not self.current:
            return None
        tasks = self.current.get('tasks') or []
        selected = self.workflow.selectedItems()
        if selected and selected[0].row() < len(tasks):
            return tasks[selected[0].row()]
        return None

    def _on_workflow_selected(self):
        self.update_workflow_actions()
        self.update_evidence_controls()
        self._inspect_table_row('Workflow Task', self.workflow)

    def _workflow_candidates(self, task):
        """Use the pending projection available on every page, including Workflow."""
        pending = self.current.get('pending_reviews') or {}
        if task in MODEL_KINDS:
            versions = {v['version_id']: v for v in self.current.get('model_versions', [])
                        if v['kind'] == task and v['status'] == 'qc_ready'}
            choices = {}
            for row in pending.get('models', []):
                if row['kind'] != task:
                    continue
                vid = row['version_id']
                version = versions.get(vid)
                if version is None:
                    continue
                label = f"{row['model_name']} v{row['version']} (ID {vid})"
                choices[label] = (vid, version.get('qc_report_file_id'), version.get('qc_report_sha256'),
                                  version.get('qc_ready_at'))
            return choices
        return {f"Deck #{d['id']} — {d['name']}": (d['id'], d.get('init_view_sha256'))
                for d in pending.get('decks', [])}

    def _pending_evidence_action(self, task, label, enabled):
        from PySide6.QtWidgets import QInputDialog

        study_id = self.current['study']['id']
        connection = self.connection
        candidates = self._workflow_candidates(task)
        if not candidates:
            return []

        def current():
            return (self.board_fresh and self.process is None and connection is not None
                    and self.connection is connection and self.selector.currentData() == study_id
                    and self.current is not None and self.current['study']['id'] == study_id
                    and self._workflow_candidates(task) == candidates)

        def open_evidence():
            if not current():
                self._overview_target_gone('Refresh Workflow and select the current evidence')
                return
            choice = next(iter(candidates))
            if len(candidates) > 1:
                choice, ok = QInputDialog.getItem(self, label, 'Choose pending evidence', list(candidates), 0, False)
                if not ok or choice not in candidates:
                    return
            self.refresh()
            if not current():
                self._overview_target_gone('Pending evidence changed. Refresh Workflow')
                return
            self._set_review_origin()
            self.tabs.setCurrentWidget(self.workbench_page)
            # Entering QC loads the full review projection and can invalidate the selection.
            if not current():
                self._overview_target_gone('Pending evidence changed. Refresh Workflow')
                return
            ident = candidates[choice][0]
            if task == 'deck':
                self.launch_stored_init(ident)
            elif not self.workbench_page.select_model_version(task, ident):
                self._overview_target_gone('Model revision is no longer in this study')
            elif task == 'fluid':
                self.launch_stored_fluid(ident)
            else:
                self.launch_embedded_workbench(task, ident, choice)

        return [(label + ('…' if len(candidates) > 1 else ''), 'review', open_evidence, enabled)]

    def workflow_actions_for(self, task_row: dict) -> list[tuple[str, str, object, bool]]:
        """Return context-sensitive (label, icon, callback, enabled) actions for a workflow item."""
        active = bool(self.board_fresh and self.current is not None)
        cli_idle = active and self.process is None
        viewer_idle = active and self.viewer_process is None
        task = task_row['task']
        state = task_row['status']
        try:
            res = json.loads(task_row.get('result_json') or '{}')
        except (TypeError, ValueError):
            res = {}
        if not isinstance(res, dict):
            res = {}
        targets = self._study_resinsight_targets() if active else {}
        actions: list[tuple[str, str, object, bool]] = []

        if task == 'data':
            actions.append(('Check Raw Inbox', 'inbox', lambda: self.read_data(self.raw_inbox), cli_idle))
            actions.append(('Loaded Inventory', 'data', lambda: self.read_data(self.loaded_data), cli_idle))
            if state != 'done':
                actions.append(('Load Data (Core)', 'data',
                                lambda: self.run_workflow_action('data', 'data_load', 'Load study data from inbox'),
                                cli_idle))
            else:
                actions.append(('Reopen Data', 'refresh',
                                lambda: self.run_workflow_action('data', 'reopen', 'Reopen data task'), cli_idle))

        elif task in MODEL_KINDS:
            vid = res.get('version_id') if type(res.get('version_id')) is int else None
            if state in ('ready', 'in_progress', 'blocked', 'failed'):
                actions.append((f'Build {task.capitalize()} (Core)', 'workflow',
                                lambda t=task: self.run_workflow_action(t, 'build', f'Build {t} model'), cli_idle))
            if active:
                name = dict(ov.ENGINEERING_COMPONENTS)[task]
                actions.extend(self._pending_evidence_action(task, f'Open {name} QA/QC', cli_idle))
            if vid is not None:
                actions.append(('Open QC & Visualization', 'grid',
                                lambda t=task, v=vid: self._from_task(lambda: self.launch_embedded_workbench(t, v, f'{t} version #{v}')),
                                cli_idle))
            actions.append(('Open Reviews', 'feedback',
                            lambda: self._from_task(lambda: self.tabs.setCurrentWidget(self.reviews_page)), active))
            if task == 'geo' and vid is not None:
                actions.append(('Open 3D in ResInsight', 'grid',
                                lambda v=vid: self.open_in_resinsight(geo_version_id=v, label=f'geo static view (ID {v})',
                                                                       from_board=True),
                                viewer_idle))
            if state == 'done':
                actions.append((f'Reopen {task}', 'refresh',
                                lambda t=task: self.run_workflow_action(t, 'reopen', f'Reopen {t} task'), cli_idle))

        elif task == 'deck':
            did = res.get('deck_id') if type(res.get('deck_id')) is int else None
            pending = self._pending_evidence_action(task, 'Inspect Init & FIP QA/QC', cli_idle) if active else []
            pending_ids = {v[0] for v in self._workflow_candidates(task).values()} if pending else set()
            if state in ('ready', 'in_progress', 'blocked', 'failed'):
                actions.append(('Build Deck (Core)', 'workflow',
                                lambda: self.run_workflow_action('deck', 'build', 'Build simulation deck'), cli_idle))
            actions.extend(pending)
            if did is not None and did not in pending_ids:
                label = f'Inspect adopted deck #{did}' if pending else 'Inspect Init & FIP QA/QC'
                actions.append((label, 'review', lambda d=did: self.launch_stored_init(d), cli_idle))
            if did is None and len(pending_ids) == 1:
                did = next(iter(pending_ids))
            if did is not None:
                actions.append(('Initial State in ResInsight', 'grid',
                                lambda d=did: self.open_in_resinsight(deck_id=d, label=f'initial state of deck #{d}',
                                                                       from_board=True),
                                viewer_idle))
            actions.append(('Open Reviews', 'feedback',
                            lambda: self._from_task(lambda: self.tabs.setCurrentWidget(self.reviews_page)), active))
            if state == 'done':
                actions.append(('Reopen Deck', 'refresh',
                                lambda: self.run_workflow_action('deck', 'reopen', 'Reopen deck task'), cli_idle))

        elif task == 'run':
            rid = res.get('run_id') if type(res.get('run_id')) is int else targets.get('run_id')
            if state in ('ready', 'in_progress', 'blocked', 'failed'):
                actions.append(('Run Simulation (Flow)', 'workflow',
                                lambda: self.run_workflow_action('run', 'run', 'Run OPM Flow simulation'), cli_idle))
            if rid is not None:
                actions.append(('Inspect Run QA/QC', 'review',
                                lambda r=rid: self.launch_stored_sim(r), cli_idle))
                actions.append(('Open Run in ResInsight', 'grid',
                                lambda r=rid: self.open_in_resinsight(run_id=r, label=f'run #{r}', from_board=True),
                                viewer_idle))
            if state == 'done':
                actions.append(('Reopen Run', 'refresh',
                                lambda: self.run_workflow_action('run', 'reopen', 'Reopen run task'), cli_idle))

        elif task == 'view':
            if state in ('ready', 'in_progress', 'done', 'failed'):
                actions.append(('Generate Study Report', 'artifact',
                                lambda: self.run_workflow_action('view', 'report', 'Generate study report'), cli_idle))
            actions.append(('Open Artifacts', 'artifact', lambda: self.tabs.setCurrentWidget(self.artifact_page), active))
            if targets.get('run_id') is not None:
                rid = targets['run_id']
                actions.append(('Inspect Run QA/QC', 'review',
                                lambda r=rid: self.launch_stored_sim(r), cli_idle))
                actions.append(('Open Run in ResInsight', 'grid', self.open_study_run_in_resinsight, viewer_idle))

        elif task in ('match', 'forecast'):
            if targets.get('run_id') is not None:
                actions.append(('Open Run in ResInsight', 'grid', self.open_study_run_in_resinsight, viewer_idle))
            actions.append(('Open Reviews', 'feedback',
                            lambda: self._from_task(lambda: self.tabs.setCurrentWidget(self.reviews_page)), active))
            if state == 'done':
                actions.append((f'Reopen {task}', 'refresh',
                                lambda t=task: self.run_workflow_action(t, 'reopen', f'Reopen {t} task'), cli_idle))

        # Unified AI client handoff for every workflow item (reuses existing AI terminal when available)
        has_ai = self.selected_ai_client() is not None
        actions.append(('Send to AI', 'handover',
                        lambda row=task_row: self.send_task_to_ai(row),
                        active and has_ai and self._can_send_to_ai()))
        actions.append(('Copy AI Prompt', 'handover', lambda row=task_row: self.copy_task_ai_prompt(row), active))
        return actions

    def update_workflow_actions(self):
        for btn in self.workflow_action_buttons:
            self.workflow_action_layout.removeWidget(btn)
            btn.deleteLater()
        self.workflow_action_buttons.clear()

        task_row = self.selected_workflow_task()
        if not self.board_fresh or task_row is None:
            self.workflow_action_hint.setText('Select a workflow item to see available actions (or right-click a row).')
            return

        self.workflow_action_hint.setText(f"{task_row['task']} ({task_row['status']}):")
        insert_at = 1
        for label, icon_name, callback, enabled in self.workflow_actions_for(task_row):
            btn = QPushButton(label.replace('&', '&&'))
            btn.setIcon(make_icon(icon_name))
            btn.setEnabled(enabled)
            btn.clicked.connect(lambda _checked=False, cb=callback: cb())
            self.workflow_action_layout.insertWidget(insert_at, btn)
            self.workflow_action_buttons.append(btn)
            insert_at += 1

    def _show_workflow_context_menu(self, pos):
        item = self.workflow.itemAt(pos)
        if item is not None:
            self.workflow.selectRow(item.row())
        task_row = self.selected_workflow_task()
        if not self.board_fresh or task_row is None:
            return
        menu = QMenu(self)
        for label, icon_name, callback, enabled in self.workflow_actions_for(task_row):
            act = menu.addAction(make_icon(icon_name), label)
            act.setEnabled(enabled)
            act.triggered.connect(lambda _checked=False, cb=callback: cb())
        menu.exec(self.workflow.viewport().mapToGlobal(pos))

    def run_workflow_action(self, task: str, action: str, description: str):
        if not self.board_fresh or self.process is not None or self.reader is None or self.current is None:
            return
        study_name = self.current['study']['name']
        simulation = (task, action) == ('run', 'run')
        if simulation and self.run_process is not None:
            QMessageBox.information(self, 'A simulation is running', f'{self.run_badge.text()}.\n\nStudio runs one '
                                    'simulation at a time. Start another when it ends, or in a terminal: '
                                    f'arsnt study run {shlex.quote(study_name)}')
            return
        try:
            program, args = self.reader.workflow_action_command(study_name, task, action)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot run workflow action', str(exc))
            return
        if QMessageBox.question(
            self, 'Run ARSNT workflow action',
            f'{description} for study "{study_name}" via ARSNT Core?'
        ) != QMessageBox.Yes:
            return
        if simulation:
            self._start_simulation(program, args, f'{description} ({study_name})', study_name)
            return
        self._run_review_cli(program, args, f'{description} ({study_name})', failure_title='Workflow action refused',
                             limit_s=None if action == 'reopen' else BUILD_LIMIT_S)

    def copy_task_ai_prompt(self, task_row: dict):
        if not self.board_fresh or not self.current:
            return
        prompt = task_handover_prompt(self.current, task_row)
        if not prompt:
            return
        QApplication.clipboard().setText(prompt)
        self._log_info(f"Copied focused AI prompt for workflow task '{task_row['task']}' ({task_row['status']}).")
        self.statusBar().showMessage(f"Copied AI prompt for '{task_row['task']}' to clipboard")

    def clear_collaboration(self):
        self.review_thread_id = None
        self.pending_review_rows = []
        self.reply_input.clear()
        self.display_requests()
        self.display_feedback({})
        fill_table(self.pending_reviews, [], status_columns=(5,), theme=self.theme_name)
        self.workbench_page.set_model_versions([])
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
        can_open = bool(self.board_fresh and artifact and available)
        self.open_artifact.setEnabled(can_open)
        ri_artifact = bool(
            self.board_fresh and artifact and self.viewer_process is None
            and artifact.kind in {'Run folder', 'Run summary', 'Deck'}
        )
        self.artifact_resinsight_btn.setEnabled(ri_artifact)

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
        if not config_file_exists(config):
            QMessageBox.warning(self, 'ARSNT configuration not found', config_not_found_message(config))
            self._log_info(f'ARSNT configuration not found: {config}')
            return
        try:
            conn = Connection.load(Path(config))
            reader = StudyReader(conn)
            studies = reader.list_studies()
        except Exception as exc:
            QMessageBox.warning(self, 'Connection failed', str(exc))
            return
        self.connection, self.reader = conn, reader
        self.study_readiness_generation += 1
        self.study_readiness_key = None
        self.readiness_page.clear('Loading the selected study…')
        self.clear_evidence()          # evidence from another workspace never carries over
        self.evidence_question.clear()  # nor does the question asked about it (#59)
        self._show_sign_in(None)       # nor does an offer to sign in
        self.path_label.setText(str(conn.config))
        self.last_refresh_at = None
        self.graph_page.show_message('Loading the board…')
        self.current = None
        self.board_fresh = False
        self.folder = None
        self.workbench_page.stop_workbench()
        self.stop_ai_turn()
        self._refresh_ai_clients(conn.working_dir)
        self.reset_observations()
        self.clear_collaboration()
        self.display_artifacts([])
        self.remaster, self.remaster_fresh, self.listed_remasters = None, False, []
        self._log_info(f'Connected to workspace: {conn.config} ({len(studies)} studies)')
        self.populate(self._with_remasters(studies))

    # ------------------------------------------------------------ Study overview (#31)
    def _build_overview(self) -> QFrame:
        box = QFrame()
        box.setObjectName('overviewPanel')
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.overview_progress = QLabel('')
        self.overview_progress.setObjectName('overviewProgress')
        top.addWidget(self.overview_progress)
        self.overview_verdict = QLabel('')
        self.overview_verdict.setObjectName('verdictBadge')
        self.overview_verdict.setVisible(False)
        top.addWidget(self.overview_verdict)
        self.overview_bar = QProgressBar()
        self.overview_bar.setTextVisible(False)
        self.overview_bar.setMaximumHeight(8)
        self.overview_bar.setMinimumWidth(160)
        top.addWidget(self.overview_bar, 1)
        self.overview_fresh = QLabel('')
        self.overview_fresh.setObjectName('sectionHint')
        top.addWidget(self.overview_fresh)
        lay.addLayout(top)
        self.overview_definition = QLabel('')
        self.overview_definition.setObjectName('sectionHint')
        self.overview_definition.setWordWrap(True)
        lay.addWidget(self.overview_definition)
        self.overview_review = None
        self.overview_review_btn = QPushButton()
        self.overview_review_btn.setToolTip('Open the existing QA/QC workbench for this exact revision. No approval is recorded.')
        self.overview_review_btn.clicked.connect(self.open_overview_review)
        self.overview_review_btn.hide()
        lay.addWidget(self.overview_review_btn)
        self.overview_models_panel = QWidget()
        models_layout = QVBoxLayout(self.overview_models_panel)
        models_layout.setContentsMargins(0, 0, 0, 0)
        models_layout.setSpacing(3)
        models_title = QLabel('Engineering model review')
        models_title.setObjectName('sectionHeader')
        models_layout.addWidget(models_title)
        models_note = QLabel('Recorded revisions and QC reports; not acceptance eligibility or the adopted case baseline.')
        models_note.setObjectName('sectionHint')
        models_note.setWordWrap(True)
        models_layout.addWidget(models_note)
        self.overview_models = make_table(['Component', 'Revision', 'Recorded state', 'QC report', 'Review', 'Readiness'])
        self.overview_models_signature = None
        self.overview_models.setMaximumHeight(165)
        self.overview_models.setSelectionMode(QAbstractItemView.NoSelection)
        models_layout.addWidget(self.overview_models)
        self.readiness_generation = 0
        self.readiness_request = None
        self.readiness_loading = False
        self.readiness_label = QLabel()
        self.readiness_label.setTextFormat(Qt.PlainText)
        self.readiness_label.setWordWrap(True)
        self.readiness_label.hide()
        models_layout.addWidget(self.readiness_label)
        self.overview_models_panel.hide()
        lay.addWidget(self.overview_models_panel)
        self.overview_list = QListWidget()
        self.overview_list.setMaximumHeight(170)
        self.overview_list.setToolTip('Click an item to go to it.')
        self.overview_list.itemClicked.connect(self.open_overview_target)
        self.overview_list.itemActivated.connect(self.open_overview_target)        # Enter
        lay.addWidget(self.overview_list)
        self.overview_study = None
        self.last_refresh_at = None
        self._show_overview_lines(ov.not_connected())
        self.overview_bar.setVisible(False)
        return box

    def _show_overview_lines(self, lines):
        self.overview_list.clear()
        indent = '    ' if any(line.heading for line in lines) else ''
        for line in lines:
            item = QListWidgetItem(line.text if line.heading else indent + line.text)
            if line.heading:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setFlags(Qt.ItemIsEnabled)
            else:
                item.setData(Qt.UserRole, line.target)
                if line.target is None:
                    item.setFlags(Qt.ItemIsEnabled)
                colors = status_colors({'ok': 'done', 'fail': 'failed', 'warn': 'open'}.get(line.tone), self.theme_name)
                if colors is not None:
                    item.setForeground(colors[1])
            self.overview_list.addItem(item)

    def _set_overview_verdict(self, text: str = '', tone: str = ''):
        """Show or clear the separate Remaster comparison verdict badge next to stage completion (#80)."""
        self.overview_verdict.setText(text)
        self.overview_verdict.setProperty('verdict', tone)
        self.overview_verdict.style().unpolish(self.overview_verdict)
        self.overview_verdict.style().polish(self.overview_verdict)
        self.overview_verdict.setVisible(bool(text))

    # ------------------------------------------------------------ a Remaster (#75)
    def _leave_remaster(self):
        self.remaster, self.remaster_fresh = None, False
        self.overview_study = None
        self._set_overview_verdict()
        self.overview_list.clear()

    def _leave_study(self):
        """Nothing of the study shown stays when a Remaster is selected: its board, observations and selections."""
        self.current = None
        self.board_fresh = False
        self.folder = None
        self.workbench_page.stop_workbench()
        self.reset_observations()
        for t in (self.workflow, self.events):
            fill_table(t, [], theme=self.theme_name)
        self.clear_collaboration()
        self.display_artifacts([])
        self.review_origin = None
        self._show_review_origin()

    def show_remaster(self, key):
        """Read the selected Remaster through Core and show it in the overview, the graph and the summary. Study
        actions stay off (board_fresh stays False). An answer for a Remaster no longer selected is discarded."""
        if self.current is not None:
            self._leave_study()
        if self.remaster is not None and f"remaster:{self.remaster['id']}" != key:
            self._leave_remaster()
        if self.remaster is None:
            self.graph_page.show_message('Loading the selected Remaster…')
            self.tree.setVisible(False)
        name = self.remaster_names.get(key)
        try:
            record = self.reader.remaster(name)
        except Exception as exc:
            if self.selector.currentData() == key:
                self.mark_stale(f'Remaster {name} not read: {exc}')
            return
        if self.selector.currentData() != key:           # switched while Core answered: not this one's
            return
        if f"remaster:{record['id']}" != key:
            self.mark_stale(f'Remaster {name} was removed and made again: refresh the list')
            return
        self.remaster, self.remaster_fresh = record, True
        if self.tabs.currentWidget() is self.readiness_page:     # a Remaster has no readiness (#284): its overview
            self.tabs.setCurrentWidget(self.workflow_page)
            self.readiness_page.clear('A Remaster has no study readiness: its overview is on the Workflow page.')
        self.last_refresh_at = QTime.currentTime().toString(Qt.ISODate)
        self.summary.setText(rv.summary(record))
        self.show_overview()
        self.graph_page.set_remaster(record, key)
        self._evidence_after_refresh()
        prompt = rv.continuation_prompt(record)
        if self.handover.toPlainText() != prompt:
            self.handover.setPlainText(prompt)
        root = Path(record['root'])
        if root.is_dir():
            if self.tree.isHidden() or self.model.rootPath() != str(root):
                self.tree.setRootIndex(self.model.setRootPath(str(root)))
            self.tree.setVisible(True)
        self.statusBar().showMessage(f'Remaster {name} read through Core — read-only')
        self._set_connection_badge('Connected', 'ok')
        self._rebuild_project_tree()
        self._update_property_editor()
        self.set_actions(False)

    def open_remaster_target(self, target, key):
        """A Remaster link: a stage in the graph, its recovered data folder, its report, a recorded evidence file,
        or attaching it as AI evidence. A missing output says so; nothing outside the Remaster's folder opens."""
        r = self.remaster
        if not self.remaster_fresh or r is None or f"remaster:{r['id']}" != key or self.selector.currentData() != key:
            return
        kind, root = target[0], Path(r['root'])
        if kind == 'stage':
            self.tabs.setCurrentWidget(self.graph_page)
            self.graph_page.select(target[1])
            return
        if kind == 'remaster-evidence':
            self._add_evidence(rv.evidence(r, target[1] if len(target) > 1 else None))
            return
        out = r.get('outputs') or {}
        path = {'remaster-folder': out.get('raw'), 'remaster-report': out.get('report')}.get(kind)
        if kind == 'remaster-file':
            path = str(root / target[1])
        what = {'remaster-folder': 'The recovered data folder', 'remaster-report': 'The report'}.get(kind, 'The file')
        try:
            inside = path is not None and Path(path).resolve().is_relative_to(root.resolve())
        except (OSError, ValueError):
            inside = False
        if not inside or not Path(path).exists():
            self._overview_target_gone(f'{what} of Remaster {r["name"]} is missing ({path or "none recorded"})')
            return
        local = f'{Path(path).as_posix()}/' if Path(path).is_dir() else str(path)
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(local)):
            QMessageBox.warning(self, 'Open failed', f'Could not open {local}.')

    def show_overview(self):
        """Fill the overview from the board just read, or with guidance when there is no board."""
        self.overview_list.setEnabled(True)
        self._invalidate_changed_readiness()
        self.overview_review = None
        self.overview_review_btn.hide()
        self.overview_review_btn.setEnabled(False)
        if self.current is None or self.connection is None:
            self.overview_models_panel.hide()
            self.overview_models.setRowCount(0)
            self.overview_models_signature = None
        if self.connection is not None and self.current is None and self.remaster is not None:
            r = self.remaster
            self.overview_study = f"remaster:{r['id']}"
            done = sum(1 for st in r['stages'] if st['status'] == 'done')
            verdict = rv.comparison_verdict(r)
            self.overview_progress.setText(f"{r['name']} · Remaster · {r['status']} · {done} of "
                                           f"{len(r['stages'])} stages done")
            self._set_overview_verdict(verdict.badge, verdict.tone)
            self.overview_bar.setVisible(True)
            self.overview_bar.setRange(0, max(len(r['stages']), 1))
            self.overview_bar.setValue(done)
            self.overview_definition.setText('A Remaster recovers data from an existing deck, outside every Study. '
                                             'Copying any of it into a Study is your decision, made outside Studio.')
            self.overview_fresh.setText(f'Read through Core {self.last_refresh_at}')
            self._show_overview_lines(rv.overview_lines(r))
            return
        self._set_overview_verdict()
        if self.connection is None:
            self.overview_study = None
            self.overview_progress.setText('')
            self.overview_definition.setText('')
            self.overview_fresh.setText('')
            self.overview_bar.setVisible(False)
            self._show_overview_lines(ov.not_connected())
            return
        if self.current is None:
            self.overview_study = None
            self.overview_progress.setText('No studies')
            self.overview_definition.setText('')
            self.overview_fresh.setText(f'Refreshed {self.last_refresh_at}' if self.last_refresh_at else '')
            self.overview_bar.setVisible(False)
            self._show_overview_lines(ov.empty_workspace(str(self.connection.working_dir),
                                                         str(self.connection.config)))
            return
        snap = self.current
        progress = ov.progress(snap)
        self.overview_study = snap['study']['id']
        self.overview_progress.setText(f"{snap['study']['name']} · {snap['study']['status']} · {progress.text}")
        self.overview_bar.setVisible(progress.applicable > 0)
        self.overview_bar.setRange(0, max(progress.applicable, 1))
        self.overview_bar.setValue(progress.done)
        self.overview_definition.setText(progress.definition)
        self.overview_fresh.setText(f'Refreshed {self.last_refresh_at}')
        self.overview_review = ov.direct_model_review(snap)
        if self.overview_review is not None:
            self.overview_review_btn.setText(self.overview_review.text.replace('&', '&&'))
            self.overview_review_btn.setVisible(True)
            self.overview_review_btn.setEnabled(self.board_fresh and self.process is None)
        self._show_engineering_models(snap)
        lines = ov.attention(snap)
        self._show_overview_lines((lines or [ov.Line('Nothing needs your attention now.')]) + ov.next_steps(snap))

    def _show_engineering_models(self, snap):
        rows = ov.engineering_model_reviews(snap)
        table = self.overview_models
        study_id, connection = self.overview_study, self.connection
        signature = (id(connection), study_id, tuple(rows), self.overview_review, self.theme_name)
        # Timer refreshes must not replace an unchanged list or reset the engineer's scroll.
        if self.overview_models_signature == signature:
            table.setEnabled(self.board_fresh and self.process is None)
            self.overview_models_panel.show()
            return
        self.overview_models_signature = signature
        table.setRowCount(0)
        fill_table(table, [[r.component, r.revision, r.state, r.report, '', ''] for r in rows],
                   status_columns=(2,), theme=self.theme_name)
        for index, row in enumerate(rows):
            table.item(index, 2).setText({'qc_ready': 'QC ready', 'approved': 'Approved',
                                          'draft': 'Draft', 'rejected': 'Rejected'}.get(row.state, row.state))
            if row.action is None:
                continue
            _, _, kind, version_id = row.action.target
            check = QPushButton('Check')
            check.setToolTip('Read Core review readiness for this exact revision (optional, no decision).')
            check.setEnabled(not self.readiness_loading)
            check.clicked.connect(
                lambda checked=False, k=kind, v=version_id, sid=study_id, conn=connection:
                self._check_overview_readiness(k, v, sid, conn))
            table.setCellWidget(index, 5, check)
            if self.overview_review == row.action:
                table.item(index, 4).setText('Review above')
                continue
            button = QPushButton('Open QA/QC')
            button.setToolTip(row.action.text)
            button.clicked.connect(
                lambda checked=False, a=row.action, sid=study_id, conn=connection:
                self._open_exact_overview_review(a, sid, conn))
            table.setCellWidget(index, 4, button)
        table.resizeRowsToContents()
        table.setEnabled(self.board_fresh and self.process is None)
        self.overview_models_panel.show()

    def _readiness_is_current(self):
        if self.readiness_request is None:
            return False
        connection, study_id, target = self.readiness_request
        return (self.board_fresh and self.connection is connection and self.current is not None
                and self.current['study']['id'] == study_id and self.selector.currentData() == study_id
                and readiness.target_for(self.current, target.kind, target.version_id) == target)

    def _set_readiness_checks_enabled(self, enabled):
        for row in range(self.overview_models.rowCount()):
            button = self.overview_models.cellWidget(row, 5)
            if button is not None:
                button.setEnabled(enabled)

    def _clear_overview_readiness(self):
        self.readiness_generation += 1
        self.readiness_request = None
        self.readiness_loading = False
        self._set_readiness_checks_enabled(True)
        self.readiness_label.clear()
        self.readiness_label.hide()

    def _invalidate_changed_readiness(self):
        if self.readiness_request is not None and not self._readiness_is_current():
            self._clear_overview_readiness()

    def _check_overview_readiness(self, kind, version_id, study_id, connection):
        if (not self.board_fresh or self.process is not None or self.connection is not connection
                or self.current is None or self.current['study']['id'] != study_id
                or self.selector.currentData() != study_id):
            return
        target = readiness.target_for(self.current, kind, version_id)
        if target is None or self.readiness_loading:
            return
        self._clear_overview_readiness()
        self.readiness_loading = True
        self._set_readiness_checks_enabled(False)
        self.readiness_request = (connection, study_id, target)
        self.readiness_label.setText(f'{target.title} — reading Core review readiness…')
        self.readiness_label.show()
        job = ReadReadiness(self.readiness_generation, connection, target)
        job.signals.finished.connect(self._overview_readiness_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _overview_readiness_finished(self, generation, data, error):
        if generation != self.readiness_generation or not self._readiness_is_current():
            return
        # Refresh before showing a result; the revision may have changed while Core was reading.
        self.refresh()
        if generation != self.readiness_generation or not self._readiness_is_current():
            return
        self.readiness_loading = False
        self._set_readiness_checks_enabled(True)
        target = self.readiness_request[2]
        text = f'{target.title} — Core observation at {QTime.currentTime().toString(Qt.ISODate)}'
        if error:
            text += f'\nReadiness unavailable: {error}'
        else:
            text += '\n' + readiness.summary(data)
        text += '\nPoint-in-time observation only; does not authorize acceptance. Recheck if evidence changes.'
        self.readiness_label.setText(text)

    def _overview_stale(self, reason: str):
        self._clear_overview_readiness()
        when = QTime.currentTime().toString(Qt.ISODate)
        last = f' Last successful refresh: {self.last_refresh_at}.' if self.last_refresh_at else ''
        self.overview_fresh.setText(f'STALE since {when}')
        self.overview_definition.setText(f'STALE: {reason}.{last} What is shown is the last recorded board; links '
                                         f'and actions are off until a refresh succeeds.')
        self.overview_list.setEnabled(False)
        self.overview_review_btn.setEnabled(False)
        self.overview_models.setEnabled(False)

    def open_overview_review(self):
        """Navigate to a still-pending exact revision, using the existing review session."""
        self._open_exact_overview_review(self.overview_review, self.overview_study, self.connection)

    def _open_exact_overview_review(self, action, study_id, connection):
        if (action is None or not self.board_fresh or self.process is not None
                or connection is None or self.connection is not connection
                or self.selector.currentData() != study_id):
            return

        def still_pending():
            return (self.board_fresh and self.connection is connection and self.process is None
                    and self.current is not None and self.current['study']['id'] == study_id
                    and action in ov.pending_model_actions(self.current))

        self.refresh()
        if not still_pending():
            self._overview_target_gone('Pending model review changed; select the current revision')
            return
        self._set_review_origin()
        self.tabs.setCurrentWidget(self.workbench_page)  # entering this page refreshes again
        if not still_pending():
            self._overview_target_gone('Pending model review changed; select the current revision')
            return
        _, _, kind, version_id = action.target
        if not self.workbench_page.select_model_version(kind, version_id):
            self._overview_target_gone('Model revision is no longer in the study')
            return
        self.launch_embedded_workbench(kind, version_id, action.text.removeprefix('Review '))

    def open_overview_target(self, item):
        self.open_target(item.data(Qt.UserRole), self.overview_study)

    def open_target(self, target, study_id):
        """Go to a link's exact target: a task row, a request, a pending review, a feedback thread or the artifacts.
        study_id: the study the link was made for; a link from another study, or on a stale board, does nothing."""
        if target and target[0] == 'copy':          # a command to run in a terminal: no board needed
            QApplication.clipboard().setText(target[1])
            self.statusBar().showMessage('Command copied: paste it in a terminal.')
            return
        if isinstance(study_id, str) and study_id.startswith('remaster:'):     # #75
            if target:
                self.open_remaster_target(target, study_id)
            return
        if not target or not self.board_fresh or self.current is None or self.current['study']['id'] != study_id:
            return
        kind = target[0]
        if kind == 'artifact':                  # ('artifact', kind, reference prefix, text in the reference)
            self.artifact_table.clearSelection()     # the refresh must not restore another artifact
            if self.tabs.currentWidget() is self.artifact_page:
                self.refresh()
            else:
                self.tabs.setCurrentWidget(self.artifact_page)
            self.artifact_table.clearSelection()
            for row, artifact in enumerate(self.catalog):
                if artifact.kind == target[1] and artifact.reference.startswith(target[2]) \
                        and target[3] in artifact.reference:
                    self.artifact_table.selectRow(row)
                    break
            else:
                self._overview_target_gone(f'{target[1]} {target[2].strip()} is not in the catalog')
            return
        if kind == 'task':
            self.tabs.setCurrentWidget(self.workflow_page)
            for row in range(self.workflow.rowCount()):
                if self.workflow.item(row, 0) and self.workflow.item(row, 0).text() == target[1]:
                    self.workflow.selectRow(row)
                    break
            else:
                self.workflow.clearSelection()      # never leave another task's actions on offer
                self._overview_target_gone(f'Task {target[1]} is not on the board')
        elif kind == 'request':
            self.tabs.setCurrentWidget(self.request_page)
            for row in range(self.requests.rowCount()):
                if self.requests.item(row, 0) and self.requests.item(row, 0).text() == str(target[1]):
                    self.requests.selectRow(row)
                    break
        elif kind == 'feedback':
            self._set_review_origin()
            if self.review_thread_id != target[1]:
                self.reply_input.clear()        # a draft for another thread never goes to this one
            self.review_thread_id = target[1]
            self._show_reviews_page()           # refreshes, and selects the thread if it is still there
            if self.review_thread_id != target[1]:
                self._overview_target_gone(f'Feedback #{target[1]} is no longer on the Reviews page')
        elif kind == 'review':
            self._set_review_origin()
            self.pending_reviews.clearSelection()       # the refresh must not restore another review (#31 review)
            self._show_reviews_page()
            self.pending_reviews.clearSelection()
            for row, pending in enumerate(getattr(self, 'pending_review_rows', [])):
                if (pending['review'], pending['kind'], pending['core_id']) == target[1:]:
                    self.pending_reviews.selectRow(row)
                    break
            else:
                self._overview_target_gone(f'{target[1]} {target[2]} #{target[3]} is no longer waiting for review')
            self.update_review_actions()

    def _show_reviews_page(self):
        if self.tabs.currentWidget() is self.reviews_page:
            self.refresh()
        else:
            self.tabs.setCurrentWidget(self.reviews_page)

    def _overview_target_gone(self, what: str):
        self.statusBar().showMessage(f'{what}: the board has moved on. Nothing is selected.')
        self._log_info(f'{what}; nothing selected.')

    def populate(self, projects):
        """Studies, then Remasters (#75). A Study's item data is its id, as before; a Remaster's is 'remaster:<id>',
        never equal to a Study's, so a Study and a Remaster of the same name stay apart."""
        old = self.selector.currentData() if (self.current is not None or self.remaster is not None) else None
        self.selector.blockSignals(True)
        self.selector.clear()
        self.remaster_names = {}
        for s in projects:
            if s.get('type') == 'remaster':
                key = f"remaster:{s['id']}"
                self.remaster_names[key] = s['name']
                self.selector.addItem(f"{s['name']} · Remaster", key)
                self.selector.setItemData(self.selector.count() - 1,
                                          f"Remaster {s['name']} ({s['status']}): {s['root']}", Qt.ToolTipRole)
            else:
                self.selector.addItem(s['name'], s['id'])
        idx = self.selector.findData(old)
        self.selector.setCurrentIndex(idx if idx >= 0 else (0 if projects else -1))
        self.selector.blockSignals(False)
        self.refresh()
        if getattr(self, '_remaster_list_failed', None):
            self.mark_stale(f'Remasters not listed: {self._remaster_list_failed}')

    def _with_remasters(self, studies, reader=None):
        """The studies, then the Remasters Core lists. Core failing keeps the Remasters it listed last and marks the
        board stale (populate); an older Core, or no `arsnt` on PATH, lists none, as before."""
        reader = reader or self.reader
        self._remaster_list_failed = None
        try:
            self.listed_remasters = reader.remasters()
        except ValueError as exc:
            self._remaster_list_failed = str(exc)
        support = getattr(reader, 'remaster_support', '')
        if support in ('older-core', 'no-core') and getattr(self, '_told_remasters', None) != support:
            self._told_remasters = support
            self._log_info('Remasters are not listed: ' + ('this ARSNT has none (its contract declares no `projects`).'
                                                           if support == 'older-core' else
                                                           'Studio reads them through the ARSNT CLI, not on PATH.'))
        return [dict(s, type='study') for s in studies] + self.listed_remasters

    def reload(self):
        if not self.reader:
            return
        try:
            studies = self.reader.list_studies()
        except Exception as exc:
            self.mark_stale(f'list refresh failed: {exc}')
            return
        self.populate(self._with_remasters(studies))

    def reset_observations(self):
        self.pending_observation = None
        self.loaded_data.clear()
        self.raw_inbox.clear()

    def mark_stale(self, reason):
        self.board_fresh = False
        self.remaster_fresh = False
        self.stale_reason = reason
        self.statusBar().showMessage(f'STALE — {reason}')
        self._set_connection_badge('STALE', 'stale')
        self.summary.setText('STALE — refresh failed. The last recorded board is not current.')
        self._overview_stale(reason)
        self.graph_page.set_stale(reason)
        for observation in (self.loaded_data, self.raw_inbox):
            if observation.observed or observation is self.pending_observation:
                observation.clear('Unknown. The study board became stale. Recheck after it refreshes.')
        self.pending_observation = None
        self.handover.clear()
        self._log_info(f'STALE: {reason}')
        self._update_property_editor()
        self.set_actions(False)
        self.update_evidence_controls()

    def refresh(self, *_):
        if not self.reader:
            return
        study_id = self.selector.currentData()
        if isinstance(study_id, str) and study_id.startswith('remaster:'):
            self.show_remaster(study_id)
            return
        if self.remaster is not None:          # back from a Remaster: none of it stays (#75)
            self._leave_remaster()
            self.graph_page.show_message('Loading the selected study…')
        if study_id is None:
            try:
                self.reader.list_studies()      # read something: "refreshed" must mean the database answered
            except Exception as exc:
                self.mark_stale(f'list refresh failed: {exc}')
                return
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
            self.last_refresh_at = QTime.currentTime().toString(Qt.ISODate)
            self.show_overview()
            self.graph_page.show_message('No studies in this workspace: see the Workflow page to create one.')
            return
        if self.current and self.current['study']['id'] != study_id:
            self.current = None
            self.board_fresh = False
            self.folder = None
            self.tree.setVisible(False)
            self.workbench_page.stop_workbench()
            self.reset_observations()
            for t in (self.workflow, self.events):
                fill_table(t, [], theme=self.theme_name)
            self.clear_collaboration()
            self.display_artifacts([])
            self.graph_page.show_message('Loading the selected study…')     # never the previous study's graph
            self.review_origin = None                                         # its task is another study's
            self._show_review_origin()
        try:
            page = self.tabs.currentWidget()
            if page is self.artifact_page:
                snap = self.reader.snapshot(study_id, include_artifacts=True)
            elif page in (self.reviews_page, self.handover_page, self.workbench_page):
                snap = self.reader.snapshot(study_id, include_reviews=True, feedback_id=self.review_thread_id)
            else:
                snap = self.reader.snapshot(study_id)
        except Exception as exc:
            self.mark_stale(f'refresh failed: {exc}')
            return
        opened = self.current is None or self.current['study']['id'] != snap['study']['id']
        self.current = snap
        self.board_fresh = True
        self.last_refresh_at = QTime.currentTime().toString(Qt.ISODate)
        self.show_overview()
        self.graph_page.set_board(snap)
        self._evidence_after_refresh()
        st = snap['study']
        tasks = snap['tasks']
        req = snap['requests']
        self.summary.setText(       # the same count as the overview (#31)
            f"{st['name']}  |  {st['status']}  |  {ov.progress(snap).text}  |  {len(req)} open requests\n"
            f"{st.get('requirement','')}"
        )
        fill_table(
            self.workflow,
            [[t['task'], t['status'], t.get('depends_on'), t.get('note'), t.get('result_json')] for t in tasks],
            status_columns=(1,),
            theme=self.theme_name,
        )
        self.display_requests()
        self.activity_panel.set_events(snap['events'], study_name=st.get('name'))
        if 'reviews' in snap or self.review_thread_id is None:
            self.display_feedback(snap)
        if 'reviews' in snap:
            self.display_pending_reviews(snap['reviews'])
            self.workbench_page.set_model_versions(snap['reviews'].get('model_versions', []))
            self.workbench_page.set_study(snap['study']['name'])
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
        if opened:                                      # #284 D2: a study opens on its Readiness page
            self.tabs.setCurrentWidget(self.readiness_page)
        self.load_study_readiness()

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

    def _run_review_cli(self, program: str, args: list[str], description: str, on_success=None, *,
                        failure_title: str = 'ARSNT action not recorded', on_result=None,
                        limit_s: float | None = None):
        if not self.board_fresh or self.process is not None:
            return
        limit_s = limit_s or COMMAND_LIMIT_S
        process = QProcess(self)
        self.process = process
        self.pending_review_action = (description, on_success, failure_title)
        if on_result is not None:
            self.pending_review_action += (on_result,)
        self.set_actions(True)
        self._log_info(f'Running ARSNT review command: {description}…')
        process.setWorkingDirectory(str(self.connection.working_dir))
        process.setProgram(program)
        process.setArguments(args)
        process.finished.connect(lambda code, status: self._review_cli_finished(process, code, status))
        process.errorOccurred.connect(lambda error: self._review_cli_error(process, error))
        QTimer.singleShot(int(limit_s * 1000), lambda: self._give_up(process, limit_s))
        process.start()

    def _give_up(self, process, limit_s: float):
        if self.process is process:
            process.setProperty('gave_up_after', limit_s)
            process.kill()

    def _start_simulation(self, program: str, args: list[str], description: str, study_name: str):
        """Run the study's deck in the background, for as long as it takes: Core waits for Flow, stores the results
        and completes the task. The pages stay usable meanwhile (#342)."""
        if self.run_process is not None:
            return
        process = QProcess(self)
        self.run_process = process
        connection, started, said = self.connection, time.monotonic(), {'stderr': ''}

        def show_elapsed():
            s = int(time.monotonic() - started)
            took = f'{s // 3600} h {s % 3600 // 60:02d} min' if s >= 3600 else f'{s // 60} min {s % 60:02d} s'
            self.run_badge.setText(f'Simulation of {study_name} running: {took}')

        def read_stderr():                      # the start notice, which names the run
            said['stderr'] += bytes(process.readAllStandardError()).decode('utf-8', errors='replace')
            self.run_number = started_run(said['stderr'])

        def release() -> bool:
            if self.run_process is not process:
                return False
            ticker.stop()
            self.run_process = self.run_number = None
            self.run_badge.hide()
            process.deleteLater()
            return True

        def finished(code, status):
            read_stderr()
            stdout = bytes(process.readAllStandardOutput()).decode('utf-8', errors='replace').strip()
            stderr, run = said['stderr'].strip(), started_run(said['stderr'])
            if not release():
                return
            here = self.connection is connection    # else another workspace was opened meanwhile
            if status == QProcess.NormalExit and code == 0:
                self._log_info(f'{description}: {stdout or "completed."}')
                self.statusBar().showMessage(f'Simulation of {study_name} finished')
            else:
                self._log_info(f'{description} failed:\n{core_output_for_log(stdout, stderr, code)}')
                state, note = StudyReader(connection).run_state(run) if run else ('', '')
                title, text = simulation_failure(stdout, stderr, code, crashed=status != QProcess.NormalExit,
                                                 status=state, note=note)
                QMessageBox.warning(self, title, f'{description}: {text}')
            if here and self.connection is connection:
                self.refresh()

        def failed_to_start(error):
            if error == QProcess.FailedToStart and release():
                msg = f'ARSNT could not start: {process.errorString()}'
                self._log_info(msg)
                QMessageBox.warning(self, 'Workflow action refused', msg)

        ticker = QTimer(process)
        ticker.timeout.connect(show_elapsed)
        ticker.start(1000)
        show_elapsed()
        self.run_badge.show()
        self._log_info(f'Running ARSNT command in the background: {description}…')
        process.setWorkingDirectory(str(connection.working_dir))
        process.setProgram(program)
        process.setArguments(args)
        process.readyReadStandardError.connect(read_stderr)
        process.finished.connect(finished)
        process.errorOccurred.connect(failed_to_start)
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
                if len(action) == 4:
                    action[3]('', msg, -1, False)
                else:
                    QMessageBox.warning(self, action[2], msg)

    def _review_cli_finished(self, process, code, status):
        action = self._release_review_cli(process)
        if action is None:
            return
        description, on_success, failure_title = action[:3]
        gave_up = process.property('gave_up_after')
        stdout = bytes(process.readAllStandardOutput()).decode('utf-8', errors='replace').strip()
        stderr = bytes(process.readAllStandardError()).decode('utf-8', errors='replace').strip()
        if len(action) == 4:
            self._log_info(f'{description}: {core_output_for_log(stdout, stderr, code)}')
            action[3](stdout, stderr, code, status == QProcess.NormalExit)
            return
        if gave_up:                             # Studio ended it: Core refused nothing, and may have recorded it
            text = (f'{description}: no answer after {gave_up} seconds, so Studio closed the command. Studio can\'t '
                    'tell whether ARSNT Core recorded it: check the refreshed board before trying again.')
            self._log_info(f'{text}\n{core_output_for_log(stdout, stderr, code)}')
            QMessageBox.warning(self, 'No answer from ARSNT', text)
            self.refresh()
            return
        if status != QProcess.NormalExit or code != 0:
            self._log_info(f'{description} failed:\n{core_output_for_log(stdout, stderr, code)}')   # all of it
            QMessageBox.warning(self, failure_title, f'{description}: {core_failure_message(stdout, stderr, code)}')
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
        self._run_review_cli(program, args, f'Review comment on {kind} #{version_id}',
                             failure_title='Review comment not recorded')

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
        self._run_review_cli(program, args, f'Reply on feedback #{feedback_id}', on_success=self.reply_input.clear,
                             failure_title='Reply not recorded')

    def _remember_stored_review(self, kind, ident):
        """Snapshot the exact waiting decision before loading the independent stored evidence."""
        self._stored_review_context = None
        if not self.board_fresh or self.current is None or self.reader is None:
            return
        target = (rd.DECK, 'deck', ident) if kind == 'deck' else (rd.MODEL, kind, ident)
        pending = next((r for r in self.pending_review_rows
                        if (r['review'], r['kind'], r['core_id']) == target), None)
        if pending is not None:
            before = self.review_eligibility(pending)
            self._stored_review_context = (self.connection, self.current['study']['id'], dict(pending), before)

    def _stored_review_problem(self, context, reject, expected_loaded=None):
        """Do not allow a context switch, failed read or a new submission to inherit an older view."""
        if (context is None or self._stored_review_context is not context or not self.board_fresh
                or self.reader is None or self.current is None or self.process is not None
                or self.tabs.currentWidget() is not self.workbench_page):
            return 'Reopen the current engineering evidence before deciding.'
        connection, study_id, pending, before = context
        if self.connection != connection or self.current['study']['id'] != study_id:
            return 'The workspace or study changed. Reopen its engineering evidence.'
        loaded = self.workbench_page.stored_decision_identity()
        if loaded is None or loaded[:3] != (pending['kind'], connection, pending['core_id']):
            return 'The displayed engineering evidence is not the original loaded decision target.'
        if expected_loaded is not None and loaded != expected_loaded:
            return 'The loaded evidence changed while you were reviewing it. Reopen the decision.'
        shown = rd.shown(before)
        if pending['review'] == rd.DECK:
            if not shown.get('view_sha256') or loaded[3] != shown['view_sha256']:
                return 'The displayed initialization view does not match the decision digest. Reload it.'
        elif not shown.get('qc_report') or not shown.get('submitted'):
            return 'The exact QC report and submission are unavailable. Refresh and reopen the evidence.'
        action = ('reject-init' if reject else 'accept-init') if pending['review'] == rd.DECK else (
            'reject' if reject else 'approve')
        options = ('--view-sha256',) if pending['review'] == rd.DECK else ('--qc-report', '--submitted')
        if not all(declared(self.reader.contract, f'review {action}', opt) for opt in options):
            return 'This Core does not declare exact decision binding. Update Core before deciding from this view.'
        current = self.review_eligibility(pending)
        return rd.changed(before, current, 'reject' if reject else 'approve')

    def open_stored_decision(self, reject: bool):
        context = self._stored_review_context
        why = self._stored_review_problem(context, reject)
        if why:
            QMessageBox.information(self, 'No decision possible', why)
            return
        _, _, pending, before = context
        loaded = self.workbench_page.stored_decision_identity()
        why = self._recheck_decision(before.target, 'reject' if reject else 'approve', before)
        if why:
            QMessageBox.information(self, 'No decision possible', why)
            self.refresh()
            return
        self.open_decision_dialog(reject=reject, pending=pending, before=before,
                                  context_check=lambda: self._stored_review_problem(context, reject, loaded))

    def open_decision_dialog(self, *, reject: bool, pending=None, before=None, context_check=None):
        if pending is None:
            pending = self.selected_pending_review()
        if not self.board_fresh or pending is None or self.reader is None:
            return
        is_model = pending['review'] == 'Model QC'
        action = ('reject' if reject else 'approve') if is_model else ('reject-init' if reject else 'accept-init')
        verb = 'Reject' if reject else ('Approve' if is_model else 'Accept Initial State')
        confirm_word = 'reject' if reject else ('approve' if is_model else 'accept')

        before = before or self.review_eligibility(pending)
        if not (before.reject if reject else before.approve):
            QMessageBox.information(self, 'No decision possible', '\n'.join([before.summary(), *before.blockers]))
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(f"{verb} — {pending['kind']} {pending['name']}")
        dialog.resize(580, 340)
        layout = QVBoxLayout(dialog)

        info = QLabel(
            f"Target: {pending['review']} · {pending['kind']} {pending['name']}"
            + (f" v{pending['version']}" if pending['version'] is not None else '')
            + f" (Core ID {pending['core_id']})\n\n"
            f"Decides on: {rd.shown_text(before)}\n\n"
            f"Type '{confirm_word}' below to record this human decision directly through ARSNT Core, "
            + ('The decision is bound to the displayed evidence.' if context_check is not None
               else 'or copy the verified CLI command to run in your terminal.')
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        if before.blockers or before.notes:
            warn = QLabel('\n'.join([f'⚠ {b}' for b in before.blockers] + [f'· {n}' for n in before.notes]))
            warn.setStyleSheet('color: #9B1C1C; font-weight: 600;')
            warn.setWordWrap(True)
            layout.addWidget(warn)

        justify = wj.JustificationForm(dialog)               # why each material warning is acceptable (#318)
        findings_error = ''
        if is_model and not reject:
            rows, why = self._core_findings(before)
            findings_error = why
            justify.show_findings(rows)
            layout.addWidget(justify)
            if why:
                unread = QLabel(f'⚠ {why}')
                unread.setWordWrap(True)
                layout.addWidget(unread)

        comment_edit = QLineEdit(dialog)
        comment_edit.setPlaceholderText('Required reason for rejection…' if reject else 'Optional review comment…')
        confirm_edit = QLineEdit(dialog)
        confirm_edit.setPlaceholderText(f"Type '{confirm_word}' to confirm")
        form = QFormLayout()
        form.addRow('Comment:' if not reject else 'Reason (required):', comment_edit)
        form.addRow(f"Type '{confirm_word}':", confirm_edit)
        layout.addLayout(form)

        cmd_view = QPlainTextEdit(dialog)
        cmd_view.setReadOnly(True)
        cmd_view.setMaximumHeight(64)
        mono = QFont('Monospace')
        mono.setStyleHint(QFont.Monospace)
        cmd_view.setFont(mono)
        layout.addWidget(cmd_view)

        buttons = QDialogButtonBox(dialog)
        run_btn = buttons.addButton(f'Confirm && {verb}', QDialogButtonBox.AcceptRole)
        if not is_model:
            view_init_btn = buttons.addButton('View Initial State in ResInsight', QDialogButtonBox.ActionRole)
            view_init_btn.clicked.connect(
                lambda: self.open_in_resinsight(
                    deck_id=pending['core_id'], label=f"initial state of deck #{pending['core_id']}",
                )
            )
        copy_btn = buttons.addButton('Copy terminal command', QDialogButtonBox.ActionRole)
        # Contextual actions must retain the exact loaded evidence. The legacy Reviews page still offers its
        # terminal handoff (including older Core fallback); do not offer that fallback from a stored view.
        if context_check is not None:
            copy_btn.hide()
        buttons.addButton(QDialogButtonBox.Close)
        layout.addWidget(buttons)

        def refresh_cmd():
            try:
                cmd = self.reader.review_decision_shell_command(
                    pending['review'], pending['kind'], pending['core_id'], action,
                    comment=comment_edit.text(), shown=rd.shown(before),     # what this dialog shows (#71)
                    justifications=justify.justifications(),
                )
                cmd_view.setPlainText(cmd)
                valid_cmd = True
            except Exception as exc:
                cmd_view.setPlainText(str(exc))
                valid_cmd = False
            valid_cmd = valid_cmd and justify.complete()
            if context_check is not None and (context_check() or findings_error):
                valid_cmd = False
            copy_btn.setEnabled(valid_cmd and context_check is None)
            typed = confirm_edit.text().strip().lower()
            run_btn.setEnabled(valid_cmd and typed == confirm_word)

        comment_edit.textChanged.connect(refresh_cmd)
        confirm_edit.textChanged.connect(refresh_cmd)
        justify.changed.connect(refresh_cmd)
        refresh_cmd()

        def do_execute():
            if not run_btn.isEnabled():
                return
            why = context_check() if context_check is not None else None
            if why:
                QMessageBox.warning(self, 'Not recorded', why)
                dialog.reject()
                return
            ok = self.execute_review_decision(
                pending['review'], pending['kind'], pending['core_id'], action,
                confirm_word=confirm_edit.text().strip().lower(),
                comment=comment_edit.text(), before=before, justifications=justify.justifications(),
            )
            if ok or ok is None:            # None: refused, the target moved on; the dialog's target is gone
                dialog.accept()

        def do_copy():
            text = cmd_view.toPlainText().strip()
            if text and copy_btn.isEnabled():
                why = self._recheck_decision((pending['review'], pending['kind'], pending['core_id']), action, before)
                if why:                     # the command would decide on what changed (#32 review)
                    QMessageBox.warning(self, 'Not copied', f"Nothing was copied: {why.rstrip('.')}.")
                    dialog.reject()
                    self.refresh()
                    return
                try:                        # built again, with Core's contract read now: Core may be upgraded
                    text = self.reader.review_decision_shell_command(
                        pending['review'], pending['kind'], pending['core_id'], action,
                        comment=comment_edit.text(), shown=rd.shown(before), fresh=True,
                        justifications=justify.justifications())
                except Exception as exc:
                    QMessageBox.warning(self, 'Not copied', f'Nothing was copied: {exc}')
                    return
                QApplication.clipboard().setText(text)
                self._log_info(f'Copied human review command: {text}')
                dialog.accept()

        run_btn.clicked.connect(do_execute)
        copy_btn.clicked.connect(do_copy)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def _recheck_decision(self, target, action, before):
        """Read the study again: why a decision on target must not be recorded now, or None."""
        if self.reader is None or self.current is None or not self.board_fresh:
            return 'the board is not current'
        study_id = self.current['study']['id']
        try:
            fresh = self.reader.snapshot(study_id, include_reviews=True, fresh_core=True)   # Core asked now (#73)
        except Exception as exc:
            self.mark_stale(f'recheck before a decision failed: {exc}')
            return f'could not read the study again ({exc})'
        if self.current is None or self.current['study']['id'] != study_id:
            return 'the selected study changed'
        return rd.changed(before or rd.eligibility(self.current, target), rd.eligibility(fresh, target),
                          'reject' if action.startswith('reject') else 'approve')

    def execute_review_decision(self, review_type: str, kind: str, target_id: int, action: str, *,
                                confirm_word: str, comment: str | None = None, before=None,
                                justifications: dict[str, str] | None = None) -> bool | None:
        """Record a human decision through Core's CLI, after reading the study again: if the target or what the
        engineer saw about it (before, an rd.Eligibility) changed, nothing is recorded and None is returned."""
        if not self.board_fresh or self.reader is None or self.connection is None or self.current is None:
            return False
        target = (review_type, kind, target_id)
        if before is None:
            before = rd.eligibility(self.current, target)
        why = self._recheck_decision(target, action, before)
        if why:
            QMessageBox.warning(self, 'Not recorded', f"Nothing was recorded: {why.rstrip('.')}.\n\nThe board is refreshed: "
                                'look at the target again before deciding.')
            self._log_info(f'Decision {action} on {kind} #{target_id} not recorded: {why}')
            self.refresh()
            return None
        try:
            program, args = self.reader.review_decision_command(
                review_type, kind, target_id, action, comment=comment,
                shown=rd.shown(before),     # Core refuses if what the engineer saw changed (agugun/arsnt#339, #71)
                **({'justifications': justifications} if justifications else {}),
            )
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot record decision', str(exc))
            return False
        return self._run_decision(program, args, confirm_word, f'{action} on {kind} #{target_id}')

    def _run_decision(self, program, args, confirm_word: str, what: str) -> bool | None:
        """Give Core the engineer's word: True when recorded, None when refused or not known, False when not run."""
        self._log_info(f'Recording human review decision via ARSNT Core ({what})…')
        try:
            ok, output = run_interactive_decision(program, args, self.connection.working_dir, confirm_word)
        except Exception as exc:
            QMessageBox.warning(self, 'Review decision failed', str(exc))
            self._log_info(f'Review decision failed: {exc}')
            return False
        if not ok:          # say why, show the board as it is now, never retry (#71)
            if nothing_recorded(output):                        # Core's own answer: nothing was recorded
                QMessageBox.warning(self, 'Review decision not recorded', f'{output}\n\nThe board is refreshed: '
                                    'look at the target again before deciding.')
                self._log_info(f'Review decision not recorded: {output}')
            else:           # a timeout or a crash after the word was sent: Core may have recorded it (#71 review)
                QMessageBox.warning(self, 'Review decision: outcome unknown',
                                    f'Studio could not tell whether Core recorded the decision:\n{output}\n\n'
                                    "The board is refreshed: check the target's status before deciding again.")
                self._log_info(f'Review decision outcome unknown: {output}')
            self.refresh()
            return None
        self._log_info(f'Decision recorded: {output}')
        self.statusBar().showMessage(f'Recorded {what}')
        self.refresh()
        return True

    def open_joint_approval(self, *, from_readiness=False):
        versions = self._contextual_joint_candidates() if from_readiness else self._joint_candidates()
        if (not self.board_fresh or self.reader is None or self.current is None
                or self.process is not None or len(versions) < 2):
            return
        if from_readiness and not declared(self.reader.contract, 'review approve-together', '--model'):
            return
        connection, study_id = self.connection, self.current['study']['id']
        dialog = ja.JointApprovalDialog(versions, self._core_findings, self)
        if dialog.exec() == QDialog.Accepted:
            if (self.connection != connection or self.current is None or self.current['study']['id'] != study_id
                    or not self.board_fresh or self.process is not None):
                QMessageBox.warning(self, 'Not recorded', 'The workspace or study changed. Review again.')
                return
            self.execute_joint_approval(dialog.chosen(), comment=dialog.comment.text(),
                                        justifications=dialog.justifications())

    def execute_joint_approval(self, versions, *, comment: str | None = None,
                               justifications: dict[str, str] | None = None) -> bool | None:
        """Approve versions (rd.Eligibility, as shown) through Core, all or none, after reading the study again."""
        for before in versions:
            why = self._recheck_decision(before.target, 'approve', before)
            if why:
                QMessageBox.warning(self, 'Not recorded', f"Nothing was recorded: {why.rstrip('.')}.\n\nThe board is "
                                    'refreshed: look at the versions again before deciding.')
                self._log_info(f'Joint approval not recorded: {why}')
                self.refresh()
                return None
        try:
            shown = [(e, rd.shown(e)) for e in versions]
            program, args = self.reader.approve_together_command(
                [(e.target[1], e.target[2], s.get('qc_report'), s.get('submitted')) for e, s in shown],
                comment=comment, justifications=justifications)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot record decision', str(exc))
            return False
        return self._run_decision(program, args, ja.WORD,
                                  'approval of ' + ', '.join(f'{e.target[1]} #{e.target[2]}' for e in versions))

    def open_selected_workbench(self):
        pending = self.selected_pending_review()
        if not self.board_fresh or pending is None or pending['review'] != 'Model QC' or self.reader is None:
            return
        label = f"{pending['kind']} {pending['name']} v{pending['version']}"
        self.workbench_page.select_model_version(pending['kind'], pending['core_id'])
        self.launch_embedded_workbench(pending['kind'], pending['core_id'], label)

    def launch_stored_rock(self, version_id: int):
        if not self.board_fresh or self.reader is None or self.connection is None or self.process is not None:
            return
        self.workbench_page.open_stored_rock(self.connection, version_id)

    def launch_stored_fluid(self, version_id: int):
        if not self.board_fresh or self.reader is None or self.connection is None or self.process is not None:
            return
        self._remember_stored_review('fluid', version_id)
        self.workbench_page.open_stored_fluid(self.connection, version_id)

    def launch_stored_well(self, version_id: int):
        if not self.board_fresh or self.reader is None or self.connection is None or self.process is not None:
            return
        self.workbench_page.open_stored_well(self.connection, version_id)

    def launch_stored_sim(self, run_id: int):
        if not self.board_fresh or self.reader is None or self.connection is None or self.process is not None:
            return
        self.tabs.setCurrentWidget(self.workbench_page)
        self.workbench_page.open_stored_sim(self.connection, run_id)

    def launch_stored_init(self, deck_id: int):
        if not self.board_fresh or self.reader is None or self.connection is None or self.process is not None:
            return
        self.tabs.setCurrentWidget(self.workbench_page)
        self._remember_stored_review('deck', deck_id)
        self.workbench_page.open_stored_init(self.connection, deck_id)

    def launch_embedded_workbench(self, kind: str, version_id: int, label: str):
        if not self.board_fresh or self.reader is None or self.connection is None:
            return
        try:
            program, args = self.reader.review_workbench_command(kind, version_id, no_open=True, port=0)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot start QC & Visualization workbench', str(exc))
            return
        self.tabs.setCurrentWidget(self.workbench_page)
        self.workbench_page.open_model_workbench(
            program, args, self.connection.working_dir, kind, version_id, label,
        )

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

    # ------------------------------------------------------------ ResInsight handoff
    def _study_resinsight_targets(self) -> dict[str, int | None]:
        targets: dict[str, int | None] = {'run_id': None, 'deck_id': None, 'geo_version_id': None}
        if not self.current:
            return targets
        for task in self.current.get('tasks') or []:
            try:
                res = json.loads(task.get('result_json') or '{}')
            except (TypeError, ValueError):
                res = {}
            if not isinstance(res, dict):
                continue
            if task['task'] == 'run' and type(res.get('run_id')) is int:
                targets['run_id'] = res['run_id']
            elif task['task'] == 'deck' and type(res.get('deck_id')) is int:
                targets['deck_id'] = res['deck_id']
            elif task['task'] == 'geo' and type(res.get('version_id')) is int:
                targets['geo_version_id'] = res['version_id']
        reviews = self.current.get('reviews') or {}
        if targets['deck_id'] is None and reviews.get('pending_decks'):
            targets['deck_id'] = reviews['pending_decks'][0]['id']
        if targets['geo_version_id'] is None:
            for m in reviews.get('model_versions') or []:
                if m.get('kind') == 'geo' and type(m.get('version_id')) is int:
                    targets['geo_version_id'] = m['version_id']
                    break
        return targets

    def update_resinsight_actions(self):
        ready = bool(self.board_fresh and self.current is not None and self.viewer_process is None)
        targets = self._study_resinsight_targets() if ready else {}
        has_run = targets.get('run_id') is not None
        has_deck = targets.get('deck_id') is not None
        has_geo = targets.get('geo_version_id') is not None
        self.resinsight_run_action.setEnabled(ready and has_run)
        self.resinsight_init_action.setEnabled(ready and has_deck)
        self.resinsight_geo_action.setEnabled(ready and has_geo)
        # Each action names the record it opens; none: what's missing
        self.resinsight_run_action.setText(
            f"Run Results — run #{targets['run_id']}" if has_run else 'Run Results (no run on the board)')
        self.resinsight_init_action.setText(
            f"Initial State — deck #{targets['deck_id']}" if has_deck else 'Initial State (no deck on the board)')
        self.resinsight_geo_action.setText(
            f"Geo Static View — geo version #{targets['geo_version_id']}" if has_geo
            else 'Geo Static View (no geo version on the board)')
        self.resinsight_toolbar_btn.setEnabled(ready and (has_run or has_deck or has_geo))

    def open_smart_resinsight(self):
        if not self.board_fresh or not self.current:
            return
        # Prefer the active review/geo context when relevant, otherwise run -> initial state -> geo static
        if self.tabs.currentWidget() is self.reviews_page:
            pending = self.selected_pending_review()
            if pending is not None and (pending['review'] == 'Initial state' or pending['kind'] == 'geo'):
                self.open_selected_review_in_resinsight()
                return
        if self.tabs.currentWidget() is self.workbench_page:
            loaded = self.workbench_page.loaded_version()
            target = self.workbench_page._resinsight_target()       # the version under review, when one is loaded
            if target is not None:
                self.open_in_resinsight(geo_version_id=target, label=f"geo static view (ID {target})")
                return
            if loaded is not None:                                  # a non-geo version under review: not another
                self.statusBar().showMessage('The version under review has no 3D grid to open in ResInsight.')
                return
        targets = self._study_resinsight_targets()
        if targets['run_id'] is not None:
            self.open_study_run_in_resinsight()
        elif targets['deck_id'] is not None:
            self.open_study_init_in_resinsight()
        elif targets['geo_version_id'] is not None:
            self.open_study_geo_in_resinsight()

    def open_study_run_in_resinsight(self):
        targets = self._study_resinsight_targets()
        if targets['run_id'] is not None:
            self.open_in_resinsight(run_id=targets['run_id'], label=f"run #{targets['run_id']}", from_board=True)

    def open_study_init_in_resinsight(self):
        targets = self._study_resinsight_targets()
        if targets['deck_id'] is not None:
            self.open_in_resinsight(
                deck_id=targets['deck_id'], label=f"initial state of deck #{targets['deck_id']}", from_board=True,
            )

    def open_study_geo_in_resinsight(self):
        targets = self._study_resinsight_targets()
        if targets['geo_version_id'] is not None:
            self.open_in_resinsight(
                geo_version_id=targets['geo_version_id'],
                label=f"geo static view (ID {targets['geo_version_id']})", from_board=True,
            )

    def open_selected_review_in_resinsight(self):
        pending = self.selected_pending_review()
        if not self.board_fresh or pending is None:
            return
        if pending['review'] == 'Initial state':
            self.open_in_resinsight(
                deck_id=pending['core_id'], label=f"initial state of deck #{pending['core_id']}",
            )
        elif pending['review'] == 'Model QC' and pending['kind'] == 'geo':
            self.open_in_resinsight(
                geo_version_id=pending['core_id'], label=f"geo static view (ID {pending['core_id']})",
            )

    def open_selected_artifact_in_resinsight(self):
        artifact = self.selected_artifact()
        if not self.board_fresh or artifact is None:
            return
        if artifact.kind in {'Run folder', 'Run summary'}:
            m = re.search(r'Run #(\d+)', artifact.reference)
            if m:
                rid = int(m.group(1))
                self.open_in_resinsight(run_id=rid, label=f'run #{rid}')
        elif artifact.kind == 'Deck':
            m = re.search(r'Deck #(\d+)', artifact.reference)
            if m:
                did = int(m.group(1))
                self.open_in_resinsight(deck_id=did, label=f'initial state of deck #{did}')

    def open_in_resinsight(self, *, run_id: int | None = None, deck_id: int | None = None,
                           geo_version_id: int | None = None, label: str | None = None, from_board: bool = False):
        """Open one record of the study on screen. Studio checks it is still that study's (Core opens any ID) and
        never lets Core choose a run: the target is the one shown, or nothing opens."""
        if not self.board_fresh or self.reader is None or self.connection is None or self.viewer_process is not None:
            return
        chosen = [(k, v) for k, v in (('run', run_id), ('deck', deck_id), ('geo', geo_version_id)) if v is not None]
        if len(chosen) != 1 or self.current is None:
            return
        kind, target = chosen[0]
        study_id = self.current['study']['id']
        if self.selector.currentData() != study_id:
            self.mark_stale('the selected study changed before ResInsight opened')
            QMessageBox.warning(self, 'ResInsight not opened',
                                'The selected study changed. Nothing was opened: refresh the board and choose again.')
            return
        try:
            if from_board:      # "the study's run": what the board showed its task recording must still hold (#58)
                task, field = VIEWER_TASKS[kind]
                shown = task_result_id({t['task']: t for t in self.current.get('tasks') or []}, task, field)
                desc = self.reader.viewer_target(study_id, kind, target, board_recorded=shown)
            else:
                desc = self.reader.viewer_target(study_id, kind, target)
            program, args = self.reader.resinsight_command(
                run_id=run_id, deck_id=deck_id, geo_version_id=geo_version_id,
            )
        except Exception as exc:
            self._log_info(f'ResInsight not opened ({label or kind}): {exc}')
            QMessageBox.warning(self, 'ResInsight not opened',
                                f'{exc}\n\nNothing was opened. Refresh the board and choose again.')
            return
        self._log_info(f'Launching ResInsight via ARSNT Core ({desc})…')
        self.statusBar().showMessage(f'Opening {desc} in ResInsight…')
        process = QProcess(self)
        self.viewer_process = process
        self.update_resinsight_actions()
        self.update_artifact_action()
        process.setWorkingDirectory(str(self.connection.working_dir))
        process.setProcessEnvironment(viewer_environment())
        process.setProgram(program)
        process.setArguments(args)
        process.finished.connect(lambda code, status: self._viewer_finished(process, code, status, desc))
        process.errorOccurred.connect(lambda err: self._viewer_error(process, err))
        QTimer.singleShot(30000, lambda: process.kill() if self.viewer_process is process else None)
        process.start()

    def _release_viewer(self, process):
        if self.viewer_process is not process:
            return False
        self.viewer_process = None
        self.update_resinsight_actions()
        self.update_artifact_action()
        process.deleteLater()
        return True

    def _viewer_error(self, process, error):
        if error == QProcess.FailedToStart and self._release_viewer(process):
            msg = f'Could not start ARSNT to launch ResInsight: {process.errorString()}'
            self._log_info(msg)
            QMessageBox.warning(self, 'ResInsight launch failed', msg)

    def _viewer_finished(self, process, code, status, desc: str):
        if not self._release_viewer(process):
            return
        stdout = bytes(process.readAllStandardOutput()).decode('utf-8', errors='replace').strip()
        stderr = bytes(process.readAllStandardError()).decode('utf-8', errors='replace').strip()
        launch = parse_resinsight_launch(stdout, code)
        detail = launch.message if (launch.ok or stdout) else (stderr or launch.message)
        if status != QProcess.NormalExit or not launch.ok:
            self._log_info(f'ResInsight ({desc}) not opened: {detail}')
            self.statusBar().showMessage(f'ResInsight could not open {desc}')
            QMessageBox.warning(self, 'ResInsight not opened', f'{detail}\n\n{viewer_recovery(detail)}')
            return
        # Core started the process; whether its window shows the case, Studio can't see
        started = f'process {launch.pid}' if launch.pid else 'process'
        self._log_info(f'ResInsight started ({started}) for {desc}: {launch.case or detail}. {detail}')
        if launch.pid and not launch.windows:
            self.statusBar().showMessage(f'ResInsight started for {desc}; checking it is still running…')
            QTimer.singleShot(VIEWER_CHECK_MS, self, lambda: self._viewer_still_running(launch, desc))
        else:   # a Windows process (WSL) or no process ID: Studio can't follow it (#58)
            self.statusBar().showMessage(f'ResInsight started for {desc}. Studio cannot check it from here: look for '
                                         f'its window.')

    def _viewer_still_running(self, launch, desc: str):
        """A few seconds after the launch: still running is all Studio can confirm, not what the window shows."""
        try:
            os.kill(launch.pid, 0)
            if _exited_unreaped(launch.pid):      # a zombie answers kill(0) but has exited (#58)
                raise ProcessLookupError
        except ProcessLookupError:
            tail = ''
            if launch.log:
                try:
                    tail = '\n'.join(Path(launch.log).read_text(errors='replace').splitlines()[-8:])
                except OSError:
                    pass
            msg = (f'ResInsight (process {launch.pid}) exited within {VIEWER_CHECK_MS / 1000:g} s of starting for '
                   f'{desc}.' + (f' Its log, {launch.log}:\n\n{tail}' if launch.log else ''))
            self._log_info(msg)
            self.statusBar().showMessage(f'ResInsight exited right after starting for {desc}')
            QMessageBox.warning(self, 'ResInsight exited', msg)
            return
        except PermissionError:
            pass       # it exists, owned by someone else: still running
        msg = (f'ResInsight is running (process {launch.pid}) for {desc}. Studio cannot see its window: check that it '
               f'shows {Path(launch.case).name if launch.case else "the case"}.')
        self._log_info(msg)
        self.statusBar().showMessage(msg)

    def closeEvent(self, event):
        if self.run_process is not None:
            n = self.run_number
            if QMessageBox.question(
                self, 'A simulation is running',
                f'{self.run_badge.text()}.\n\nIf you close Studio, Flow goes on, but nobody stores its results or '
                'completes the run task. Afterwards you would do that in a terminal, with arsnt runs store '
                f'{n or "<run>"} and arsnt study task … run complete.\n\nClose Studio anyway?',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            ) != QMessageBox.Yes:
                event.ignore()
                return
            process, self.run_process = self.run_process, None
            process.kill()                      # the ARSNT command that waits; Flow is its own process
            process.waitForFinished(3000)
        self.workbench_page.stop_workbench()
        self.stop_ai_turn()
        super().closeEvent(event)

    # ------------------------------------------------------------ Local AI client dispatch
    def _refresh_ai_clients(self, workspace_dir: Path | None):
        previous = self.selected_ai_client()
        prev_key = previous.key if previous else None
        self.ai_clients = detect_clients(workspace_dir)
        self.ai_client_combo.blockSignals(True)
        self.ai_client_combo.clear()
        for client in self.ai_clients:
            self.ai_client_combo.addItem(client.display_name, client)
        if not self.ai_clients:
            self.ai_client_combo.addItem('No local AI CLI found', None)
        elif prev_key is not None:
            for idx, client in enumerate(self.ai_clients):
                if client.key == prev_key:
                    self.ai_client_combo.setCurrentIndex(idx)
                    break
        self.ai_client_combo.blockSignals(False)
        self._update_ai_controls()

    def selected_ai_client(self) -> AIClientInfo | None:
        data = self.ai_client_combo.currentData()
        return data if isinstance(data, AIClientInfo) else None

    def _reviewer_blocker(self, client: AIClientInfo) -> str | None:
        """Core's reviewer server in a config the client reads here: Studio sends nothing to it and starts none (#59)."""
        return reviewer_server_config(client.key, self.connection.working_dir if self.connection else None)

    def _refuse_for_reviewer(self, client: AIClientInfo, title: str) -> bool:
        why = self._reviewer_blocker(client)
        if why:
            QMessageBox.warning(self, title, why)
            self._log_info(f'Not sent to {client.label}: {why}')
        return bool(why)

    def selected_ai_mode(self) -> str:
        mode = self.ai_mode_combo.currentData()
        return mode if mode in ('terminal', 'console') else 'terminal'

    def _can_send_to_ai(self) -> bool:
        if self.selected_ai_client() is None:
            return False
        return self.selected_ai_mode() == 'terminal' or self.ai_process is None

    def _update_ai_controls(self):
        client = self.selected_ai_client()
        running = self.ai_process is not None
        self.ai_continue_check.setEnabled(bool(client and client.supports_continue and not running))
        if client and not client.supports_continue:
            self.ai_continue_check.setChecked(False)
        self.ai_stop_btn.setEnabled(running)
        self.update_evidence_controls()
        if self.current is not None:
            self.update_workflow_actions()
            can_copy = self.board_fresh and bool(self.handover.toPlainText())
            self.send_handover_btn.setEnabled(can_copy and client is not None and self._can_send_to_ai())

    def send_task_to_ai(self, task_row: dict):
        if not self.board_fresh or not self.current:
            return
        prompt = task_handover_prompt(self.current, task_row)
        if prompt:
            self.send_prompt_to_ai(prompt, label=f"workflow task '{task_row['task']}'")

    def send_handover_to_ai(self):
        if self.board_fresh and self.handover.toPlainText().strip():
            self.send_prompt_to_ai(self.handover.toPlainText(), label='study handover')

    def send_prompt_to_ai(self, prompt: str, *, label: str, confirmed: bool = False):
        client = self.selected_ai_client()
        if client is not None and self._refuse_for_reviewer(client, 'Not sent to the AI client'):
            return
        if self.selected_ai_mode() == 'terminal':
            self.open_prompt_in_terminal(prompt, label=label)
            return
        client = self.selected_ai_client()
        if not self.board_fresh or client is None or self.connection is None or self.ai_process is not None:
            return
        use_continue = client.supports_continue and self.ai_continue_check.isChecked()
        try:
            program, args = build_headless_command(
                client.key, client.executable, prompt, continue_session=use_continue,
            )
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot send prompt to AI', str(exc))
            return
        if not confirmed and QMessageBox.question(
            self, 'Send prompt to local AI client',
            f'Send {label} prompt to {client.label}'
            + (' (continuing last session)' if use_continue else '')
            + ' in the AI Console?\n\n'
            'The client runs under its own agent identity and workspace permissions.'
        ) != QMessageBox.Yes:
            return

        self.ai_dock.setVisible(True)
        self.ai_dock.raise_()
        stamp = QTime.currentTime().toString(Qt.ISODate)
        self.ai_console_view.appendPlainText(f'\n=== [{stamp}] {client.label} · {label} ===')
        self.ai_status_label.setText(f'Running {client.label}…')
        self._log_info(f'Sent {label} prompt to {client.label} (in-Studio AI Console).')

        process = QProcess(self)
        self.ai_process = process
        self._ai_turn_client, self._ai_turn_streams = client.key, {'stdout': '', 'stderr': ''}
        self._show_sign_in(None)
        self._update_ai_controls()
        process.setWorkingDirectory(str(self.connection.working_dir))
        process.setProgram(program)
        process.setArguments(args)
        process.readyReadStandardOutput.connect(lambda: self._append_ai_stream(process, stderr=False))
        process.readyReadStandardError.connect(lambda: self._append_ai_stream(process, stderr=True))
        process.finished.connect(lambda code, status: self._ai_turn_finished(process, code, status, client.label))
        process.errorOccurred.connect(lambda err: self._ai_turn_error(process, err, client.label))
        process.start()
        process.closeWriteChannel()     # the prompt is an argument: no input, so no client waits on stdin

    def _append_ai_stream(self, process: QProcess, *, stderr: bool):
        data = process.readAllStandardError() if stderr else process.readAllStandardOutput()
        text = bytes(data).decode('utf-8', errors='replace')
        if text and process is self.ai_process:      # both streams: Claude reports signing out on stdout
            key = 'stderr' if stderr else 'stdout'
            self._ai_turn_streams[key] = (self._ai_turn_streams[key] + text)[-8000:]
        if text:
            self.ai_console_view.moveCursor(self.ai_console_view.textCursor().MoveOperation.End)
            self.ai_console_view.insertPlainText(text)

    def _release_ai_process(self, process: QProcess) -> bool:
        if self.ai_process is not process:
            return False
        self.ai_process = None
        self._update_ai_controls()
        process.deleteLater()
        return True

    def _ai_turn_error(self, process: QProcess, error, label: str):
        if error == QProcess.FailedToStart and self._release_ai_process(process):
            msg = f'{label} failed to start: {process.errorString()}'
            self.ai_status_label.setText('Failed')
            self.ai_console_view.appendPlainText(f'\n[error] {msg}\n')
            self._log_info(msg)
            QMessageBox.warning(self, 'AI client failed', msg)

    def _ai_turn_finished(self, process: QProcess, code: int, status, label: str):
        self._append_ai_stream(process, stderr=False)
        self._append_ai_stream(process, stderr=True)
        if not self._release_ai_process(process):
            return
        if status != QProcess.NormalExit or code != 0:
            self.ai_status_label.setText(f'{label} exited ({code})')
            self.ai_console_view.appendPlainText(f'\n[finished with code {code}]\n')
            self._log_info(f'{label} finished with exit code {code}.')
            client_key = getattr(self, '_ai_turn_client', '')
            recovery = console_failure_recovery(client_key, self._ai_turn_streams['stdout'],
                                                self._ai_turn_streams['stderr'],
                                                self.connection.working_dir if self.connection else None)
            if recovery:
                self.ai_status_label.setText(f'{label} {recovery.status}')
                self.ai_console_view.appendPlainText(f'[what to do] {recovery.message}\n')
                self._log_info(recovery.message)
                if recovery.kind == 'sign_in':
                    self._show_sign_in(client_key)
        else:
            self.ai_status_label.setText(f'{label} done')
            self.ai_console_view.appendPlainText('\n[done — refreshing study board]\n')
            self._log_info(f'{label} turn completed; refreshing study board.')
        self.refresh()

    def stop_ai_turn(self):
        process = self.ai_process
        if process is None:
            return
        self.ai_process = None
        process.terminate()
        if not process.waitForFinished(1500):
            process.kill()
            process.waitForFinished(1000)
        process.deleteLater()
        self.ai_status_label.setText('Stopped')
        self.ai_console_view.appendPlainText('\n[stopped by user]\n')
        self._log_info('Stopped running AI client turn.')
        self._update_ai_controls()

    def _show_sign_in(self, client_key: str | None):
        workspace = self.connection.working_dir if (client_key and self.connection) else None
        self._sign_in_for = (client_key, workspace) if workspace else None
        self.ai_sign_in_btn.setVisible(self._sign_in_for is not None)

    def open_client_for_sign_in(self):
        """Start the client that needs signing in, with no prompt, in a terminal in the workspace (#52)."""
        offered = self._sign_in_for
        if offered is None or self.connection is None or self.connection.working_dir != offered[1]:
            self._show_sign_in(None)        # offered for another workspace: never opens this one
            return
        client = next((c for c in self.ai_clients if c.key == offered[0]), None)
        if client is None or self._refuse_for_reviewer(client, 'Not opened'):
            return
        working_dir = self.connection.working_dir
        try:
            term_exe, term_args, session_name = build_sign_in_launch(
                build_sign_in_command(client.key, client.executable), working_dir, client.key)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot open a terminal to sign in', str(exc))
            return
        if not start_detached(term_exe, term_args, str(working_dir)):
            QMessageBox.warning(self, 'Cannot open a terminal to sign in', 'Failed to start the desktop terminal emulator.')
            return
        self._show_sign_in(None)
        where = f'session {session_name}' if session_name else 'a new terminal'
        self.ai_status_label.setText(f'{client.label}: sign in in the terminal, then send again')
        self.ai_console_view.appendPlainText(f'[sign in] Opened {client.label} in {where}, in {working_dir}. '
                                             'Sign in there, then send again.\n')
        self._log_info(f'Opened {client.label} in a terminal ({where}) to sign in.')

    def open_prompt_in_terminal(self, prompt: str, *, label: str):
        client = self.selected_ai_client()
        if not self.board_fresh or client is None or self.connection is None:
            return
        if self._refuse_for_reviewer(client, 'Not sent to the AI client'):
            return
        working_dir = self.connection.working_dir
        stamp = QTime.currentTime().toString(Qt.ISODate)

        try:
            existing = find_existing_tmux_pane(working_dir, client.key)
        except TmuxPaneUnsafe as exc:
            QMessageBox.warning(self, 'Cannot send prompt to existing AI terminal', str(exc))
            self._log_info(f'Not sent to {client.label}: {exc}')
            return
        if existing is not None:
            try:
                send_prompt_to_tmux_pane(existing, prompt)
                if not existing.attached:
                    attach_exe, attach_args = build_tmux_attach_launch(existing.session_name, working_dir)
                    if not start_detached(attach_exe, attach_args, str(working_dir)):
                        self._log_info(f'Sent to {existing.session_name}, but its terminal window could not be '
                                       f'opened: run "tmux attach -t {existing.session_name}" to see it.')
            except Exception as exc:
                QMessageBox.warning(self, 'Cannot send prompt to existing AI terminal', str(exc))
                return
            self.ai_status_label.setText(f'Sent to {existing.session_name}')
            self.ai_console_view.appendPlainText(
                f'\n=== [{stamp}] {client.label} · {label} -> reused terminal ({existing.pane_target}) ==='
            )
            self._log_info(f'Sent {label} prompt to existing {client.label} terminal ({existing.pane_target}).')
            self.statusBar().showMessage(f'Sent to existing {client.label} terminal ({existing.session_name})')
            return

        use_continue = client.supports_continue and self.ai_continue_check.isChecked()
        try:
            cmd = build_interactive_command(
                client.key, client.executable, prompt, continue_session=use_continue,
            )
            term_exe, term_args, session_name = build_reusable_terminal_launch(cmd, working_dir, client.key)
        except Exception as exc:
            QMessageBox.warning(self, 'Cannot open AI in terminal', str(exc))
            return
        if not start_detached(term_exe, term_args, str(working_dir)):
            QMessageBox.warning(self, 'Cannot open AI in terminal', 'Failed to start the desktop terminal emulator.')
            return
        note = f'reusable session {session_name}' if session_name else 'new terminal'
        self.ai_status_label.setText(f'Opened ({note})')
        self.ai_console_view.appendPlainText(f'\n=== [{stamp}] {client.label} · {label} -> opened ({note}) ===')
        self._log_info(f'Opened interactive {client.label} in terminal ({note}) for {label}.')
        self.statusBar().showMessage(f'Opened {client.label} in terminal ({note})')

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


def _exited_unreaped(pid: int) -> bool:
    """Whether a process exists only as a zombie (exited, not yet reaped), on Linux; False where /proc can't tell."""
    try:
        stat = Path(f'/proc/{pid}/stat').read_text()
    except OSError:
        return False
    return stat[stat.rfind(')') + 2:].startswith('Z')


def viewer_environment() -> QProcessEnvironment:
    """Studio's environment for Core's ResInsight launch, without QT_QPA_PLATFORM (#64). ResInsight inherits it
    through Core, and its Linux build has only the xcb plugin: Studio's own wayland or offscreen would stop it at
    once. Without it, Core's own default (xcb) applies."""
    env = QProcessEnvironment.systemEnvironment()
    env.remove('QT_QPA_PLATFORM')
    return env


def start_detached(program: str, args: list[str], working_dir: str) -> bool:
    """Start a detached process; whether it started. PySide6's QProcess.startDetached returns (ok, pid), and a
    tuple is truthy even when ok is False (#56)."""
    result = QProcess.startDetached(program, args, working_dir)
    return bool(result[0]) if isinstance(result, tuple) else bool(result)


def main():
    from importlib.metadata import PackageNotFoundError, version
    try:
        studio_version = version('arsnt-studio')
    except PackageNotFoundError:        # run from a source tree that isn't installed
        studio_version = 'unknown'
    parser = argparse.ArgumentParser(prog='arsnt-studio')
    parser.add_argument('--config')
    parser.add_argument('--version', action='version', version=f'arsnt-studio {studio_version}')   # arsnt doctor (#87)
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
