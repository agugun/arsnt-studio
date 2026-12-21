"""100% Native Desktop QC, Visualization & Approval Workbench for ARSNT Studio.

Connects to ARSNT Core's local loopback ReviewApp JSON API (`arsnt review open --no-open`)
and renders all QC findings, interactive 2D scientific plots, anchored comments/threads,
and human approval/rejection controls natively in PySide6 Qt Widgets — zero browser,
zero WebEngine, zero duplicated engineering logic.
"""
from __future__ import annotations

import errno
import json
import os
import pty
import re
import select
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QFrame, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .plot_canvas import NativePlotCanvas
from .fluid_view import FluidStoredView
from .rock_view import RockStoredView
from .backend import Connection
from .review_client import ReviewClient, ReviewClientError
from .theme import make_icon, status_colors

WORKBENCH_URL_RE = re.compile(r'http://127\.0\.0\.1:(\d+)/\?version_id=(\d+)#token=([A-Za-z0-9_-]+)')
CONFIRM_WORDS = frozenset({'approve', 'accept', 'reject'})


def extract_workbench_url(text: str) -> str | None:
    """The workbench link from `review open --json`: its first complete JSON line (agugun/arsnt#325). The link must
    still be a loopback workbench URL; anything else is ignored."""
    for line in text.replace('\r', '\n').split('\n'):
        line = line.strip()
        if not line.startswith('{'):
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue        # a line still arriving: the next poll reads it whole
        url = data.get('url') if isinstance(data, dict) else None
        if isinstance(url, str) and WORKBENCH_URL_RE.fullmatch(url):
            return url
    return None


def redact_token(text: str) -> str:
    return re.sub(r'(#token=)[A-Za-z0-9_-]+', r'\1<redacted>', text)


def _clean_pty_output(raw: str) -> str:
    text = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', raw)
    return text.replace('\r\n', '\n').replace('\r', '\n').strip()


REFUSED_BEFORE_PROMPT = '(Core refused before asking for the confirmation word.)'


def nothing_recorded(output: str) -> bool:
    """Whether Core's answer says nothing was recorded: it refused before asking for the word, or said so itself
    (agugun/arsnt#336, #339), or the engineer's word was refused ("Cancelled."). Anything else after the word was
    sent (a timeout, a crash, a killed process) leaves the outcome unknown (#71 review)."""
    low = output.lower()
    return (REFUSED_BEFORE_PROMPT.lower() in low or 'nothing was recorded' in low
            or low.rstrip().endswith('cancelled.')) and 'traceback' not in low


def run_interactive_decision(
    program: str,
    args: list[str],
    working_dir: Path,
    confirm_word: str,
    *,
    timeout: float = 20.0,
) -> tuple[bool, str]:
    """Run a verified Core review decision CLI in a local PTY after human typed confirmation.

    Returns (ok, output). ok is True when Core exited 0; False when it refused or the outcome is unknown: tell the two
    apart with nothing_recorded(output)."""
    word = confirm_word.strip().lower()
    if word not in CONFIRM_WORDS:
        raise ValueError(f'Unsupported confirmation word: {confirm_word!r}')

    master_fd, slave_fd = pty.openpty()
    proc = None
    output_chunks: list[str] = []
    sent_confirmation = False
    try:
        proc = subprocess.Popen(
            [program, *args],
            cwd=str(working_dir),
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            close_fds=True,
            start_new_session=True,
        )
        os.close(slave_fd)
        slave_fd = -1
        os.set_blocking(master_fd, False)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([master_fd], [], [], 0.08)
            if ready:
                try:
                    chunk = os.read(master_fd, 4096)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                text = chunk.decode('utf-8', errors='replace')
                output_chunks.append(text)
                combined = ''.join(output_chunks)
                if not sent_confirmation and 'to confirm:' in combined.lower():
                    os.write(master_fd, f'{word}\n'.encode('utf-8'))
                    sent_confirmation = True
            if proc.poll() is not None:
                while True:
                    try:
                        chunk = os.read(master_fd, 4096)
                        if not chunk:
                            break
                        output_chunks.append(chunk.decode('utf-8', errors='replace'))
                    except (BlockingIOError, OSError):
                        break
                break
        else:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
            return False, 'ARSNT Core decision command timed out.'

        code = proc.wait(timeout=2)
        cleaned = _clean_pty_output(''.join(output_chunks))
        if code != 0 and code > 0 and not sent_confirmation and 'Traceback' not in cleaned:
            cleaned = f'{cleaned}\n{REFUSED_BEFORE_PROMPT}'.strip()   # refused before the word: nothing was sent
        return code == 0, cleaned or (f'ARSNT exited with {code}.' if code != 0 else 'Decision recorded.')
    finally:
        if slave_fd >= 0:
            try:
                os.close(slave_fd)
            except OSError:
                pass
        try:
            os.close(master_fd)
        except OSError:
            pass
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()


class WorkbenchServer(QObject):
    """Manages one local `arsnt review open --no-open` child server attached to a PTY."""

    ready = Signal(str, str, int)   # url, kind, version_id
    failed = Signal(str)
    stopped = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._proc: subprocess.Popen | None = None
        self._master_fd: int = -1
        self._buffer = ''
        self._url: str | None = None
        self._kind: str | None = None
        self._version_id: int | None = None
        self._deadline: float = 0.0
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(60)
        self._poll_timer.timeout.connect(self._poll)

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def active_url(self) -> str | None:
        return self._url if self.is_running else None

    def start(self, program: str, args: list[str], working_dir: Path, kind: str, version_id: int,
              *, timeout: float = 15.0):
        self.stop()
        self._buffer = ''
        self._url = None
        self._kind = kind
        self._version_id = version_id
        self._deadline = time.monotonic() + timeout

        master_fd, slave_fd = pty.openpty()
        try:
            self._proc = subprocess.Popen(
                [program, *args],
                cwd=str(working_dir),
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                start_new_session=True,
            )
            os.close(slave_fd)
            slave_fd = -1
            os.set_blocking(master_fd, False)
            self._master_fd = master_fd
            self._poll_timer.start()
        except Exception as exc:
            if slave_fd >= 0:
                try:
                    os.close(slave_fd)
                except OSError:
                    pass
            try:
                os.close(master_fd)
            except OSError:
                pass
            self._proc = None
            self.failed.emit(f'Could not start ARSNT review workbench: {exc}')

    def _drain_fd(self):
        if self._master_fd < 0:
            return
        while True:
            try:
                chunk = os.read(self._master_fd, 4096)
                if not chunk:
                    break
                self._buffer += chunk.decode('utf-8', errors='replace')
            except BlockingIOError:
                break
            except OSError:
                break

    def _poll(self):
        self._drain_fd()
        if self._url is None:
            found = extract_workbench_url(self._buffer)
            if found:
                self._url = found
                self.ready.emit(found, self._kind or '', self._version_id or 0)
                return

        if self._proc is not None and self._proc.poll() is not None:
            code = self._proc.returncode
            detail = _clean_pty_output(redact_token(self._buffer))
            had_url = self._url is not None
            self.stop()
            if not had_url:
                self.failed.emit(detail or f'ARSNT review workbench exited with code {code}.')
            return

        if self._url is None and time.monotonic() > self._deadline:
            detail = _clean_pty_output(redact_token(self._buffer))
            self.stop()
            self.failed.emit(detail or 'Timed out waiting for ARSNT review workbench to start.')

    def stop(self):
        self._poll_timer.stop()
        was_active = self._proc is not None or self._url is not None
        if self._proc is not None:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=2)
            self._proc = None
        if self._master_fd >= 0:
            try:
                os.close(self._master_fd)
            except OSError:
                pass
            self._master_fd = -1
        self._url = None
        self._kind = None
        self._version_id = None
        self._buffer = ''
        if was_active:
            self.stopped.emit()


def _make_compact_table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(22)
    table.setAlternatingRowColors(True)
    table.setWordWrap(True)
    return table


class NativeQCWorkbench(QWidget):
    """Fully native desktop QC visualization, review, and human approval panel."""

    open_requested = Signal(str, int, str)   # kind, version_id, label
    stored_rock_requested = Signal(int)
    stored_fluid_requested = Signal(int)     # exact selected fluid revision, read only
    resinsight_requested = Signal(str, int)  # kind, version_id
    status_message = Signal(str)
    decision_recorded = Signal()             # emitted after Core approves/rejects or posts comment
    ask_ai_requested = Signal()              # the engineer asks AI about the version under review (#32)
    back_requested = Signal()                # back to the task the review was opened from (#32)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._theme = 'light'
        self._stored_visible = False
        self._active = False
        self._model_versions: list[dict] = []
        self._client: ReviewClient | None = None
        self._version_id: int | None = None
        self._meta: dict | None = None
        self._current_spec: dict | None = None
        self._active_anchor: dict | None = None
        self._pinned: dict | None = None        # what is pinned: a QC finding or a plot point, for pinned_evidence
        self._comments: list[dict] = []
        self._arg_widgets: dict[str, QWidget] = {}
        self._building_controls = False
        self._study = ''
        # set by the app (#32): board_check(kind, version_id) -> review_decision.Eligibility on the board as it is;
        # recheck(kind, version_id, action, before) -> why not, after reading the study again, or None
        self.board_check = None
        self.recheck = None
        self._shown_decision: tuple | None = None   # Core's decision state as rendered, compared before deciding
        self._shown_submission: tuple = (None, None)  # the QC report and submission shown: Core checks them (#69)

        self.server = WorkbenchServer(self)
        self.server.ready.connect(self._on_server_ready)
        self.server.failed.connect(self._on_server_failed)
        self.server.stopped.connect(self._on_server_stopped)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)
        # everything but the decision bar scrolls in a small window; the decision bar stays in sight (#32)
        self.review_scroll = QScrollArea()
        self.review_scroll.setWidgetResizable(True)
        self.review_scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        content.setMinimumHeight(380)
        root = QVBoxLayout(content)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        # Top toolbar
        top = QHBoxLayout()
        top.setSpacing(6)
        self.back_btn = QPushButton('')
        self.back_btn.setIcon(make_icon('workflow'))
        self.back_btn.setVisible(False)
        self.back_btn.clicked.connect(self.back_requested.emit)
        top.addWidget(self.back_btn)
        top.addWidget(QLabel('Model version:'))
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(150)
        self.model_combo.currentIndexChanged.connect(self._on_model_selected)
        top.addWidget(self.model_combo)

        self.open_btn = QPushButton('Load QC && Visualization')
        self.open_btn.setIcon(make_icon('grid'))
        self.open_btn.clicked.connect(self._emit_open_selected)
        top.addWidget(self.open_btn)

        self.refresh_btn = QPushButton('Refresh')
        self.refresh_btn.setIcon(make_icon('refresh'))
        self.refresh_btn.clicked.connect(self._refresh_visible)
        top.addWidget(self.refresh_btn)

        top.addStretch()
        root.addLayout(top)
        top = QHBoxLayout()                 # a second row: the page fits a narrow window (#32)
        top.setSpacing(6)
        self.stored_fluid_btn = QPushButton('Load fluid QA/QC')
        self.stored_fluid_btn.setToolTip('Read native stored PVT and captured lab evidence without starting a review session')
        self.stored_fluid_btn.clicked.connect(self._emit_stored_fluid)
        top.addWidget(self.stored_fluid_btn)
        self.stored_rock_btn = QPushButton("Load rock QA/QC")
        self.stored_rock_btn.clicked.connect(self._emit_stored_rock)
        top.addWidget(self.stored_rock_btn)
        self.reset_zoom_btn = QPushButton('Reset zoom')
        self.reset_zoom_btn.clicked.connect(
            lambda: self._active_stored().reset_zoom() if self._stored_visible else self.canvas.reset_view())
        top.addWidget(self.reset_zoom_btn)

        self.stop_btn = QPushButton('Disconnect')
        self.stop_btn.clicked.connect(self.stop_workbench)
        top.addWidget(self.stop_btn)

        self.resinsight_btn = QPushButton('Open 3D in ResInsight')
        self.resinsight_btn.setIcon(make_icon('grid'))
        self.resinsight_btn.setToolTip('Open the selected geo model static 3D grid in ResInsight via ARSNT Core')
        self.resinsight_btn.clicked.connect(self._emit_resinsight_selected)
        top.addWidget(self.resinsight_btn)

        self.ask_ai_btn = QPushButton('Ask AI…')
        self.ask_ai_btn.setIcon(make_icon('feedback'))
        self.ask_ai_btn.setToolTip('Add the version under review, or the pinned finding or point, to the AI evidence')
        self.ask_ai_btn.clicked.connect(self.ask_ai_requested.emit)
        top.addWidget(self.ask_ai_btn)
        top.addStretch()
        root.addLayout(top)

        # What is under review, always in sight (#32)
        self.context_label = QLabel('No model version loaded.')
        self.context_label.setObjectName('reviewContext')
        self.context_label.setStyleSheet('font-weight: 700;')
        self.context_label.setWordWrap(True)
        self.context_label.setAccessibleName('Review context')
        outer.insertWidget(0, self.context_label)      # fixed above the scroll area: always in sight (#32 review)

        self.status_label = QLabel(
            'Select a model version and click "Load QC & Visualization" to inspect QC findings, '
            'native 2D plots, anchored comments, and human approval controls.'
        )
        self.status_label.setObjectName('sectionHint')
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        # Main horizontal splitter: Left = Visualization + QC Findings, Right = Native Approval & Review Panel
        main_split = QSplitter(Qt.Horizontal)

        # ---- Left pane: View Controls + Native Plot Canvas + QC Findings
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(6)

        # Dynamic view controls bar
        ctrl_bar = QHBoxLayout()
        ctrl_bar.setSpacing(6)
        ctrl_bar.addWidget(QLabel('View:'))
        self.view_combo = QComboBox()
        self.view_combo.setMinimumWidth(110)
        self.view_combo.currentIndexChanged.connect(self._on_view_changed)
        ctrl_bar.addWidget(self.view_combo)

        self.dynamic_controls = QHBoxLayout()
        self.dynamic_controls.setSpacing(6)
        ctrl_bar.addLayout(self.dynamic_controls)
        ctrl_bar.addStretch()
        left_layout.addLayout(ctrl_bar)

        viz_split = QSplitter(Qt.Vertical)

        # Plot / Fluid Spec stack
        plot_box = QWidget()
        plot_layout = QVBoxLayout(plot_box)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        plot_layout.setSpacing(3)

        self.viz_stack = QStackedWidget()
        self.canvas = NativePlotCanvas(self)
        self.canvas.point_clicked.connect(self._on_canvas_clicked)
        self.canvas.hover_changed.connect(self._on_canvas_hover)
        self.viz_stack.addWidget(self.canvas)

        self.spec_tree = QTreeWidget()
        self.spec_tree.setHeaderLabels(['Parameter / Metric', 'Value'])
        self.spec_tree.setAlternatingRowColors(True)
        self.spec_tree.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.spec_tree.header().setStretchLastSection(True)
        self.viz_stack.addWidget(self.spec_tree)
        plot_layout.addWidget(self.viz_stack, 1)

        self.hover_label = QLabel('Wheel: zoom · Right-drag or Shift+drag: pan · Double-click: reset · Click: pin anchor')
        self.hover_label.setObjectName('sectionHint')
        plot_layout.addWidget(self.hover_label)
        viz_split.addWidget(plot_box)

        # QC Findings table
        qc_box = QWidget()
        qc_layout = QVBoxLayout(qc_box)
        qc_layout.setContentsMargins(0, 4, 0, 0)
        qc_layout.setSpacing(4)
        qc_hdr = QHBoxLayout()
        qc_title = QLabel('QC Findings')
        qc_title.setStyleSheet('font-weight: 700;')
        qc_hdr.addWidget(qc_title)
        self.qc_rollup = QLabel('')
        self.qc_rollup.setObjectName('sectionHint')
        qc_hdr.addWidget(self.qc_rollup)
        qc_hdr.addStretch()
        qc_layout.addLayout(qc_hdr)

        self.findings_table = _make_compact_table(['Area', 'Check', 'Status', 'Detail'])
        self.findings_table.cellClicked.connect(self._on_finding_clicked)
        qc_layout.addWidget(self.findings_table, 1)
        viz_split.addWidget(qc_box)
        viz_split.setSizes([420, 170])
        left_layout.addWidget(viz_split, 1)
        main_split.addWidget(left_pane)

        # ---- Right pane: Native Approval & Review Panel
        right_pane = QWidget()
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(4, 0, 0, 0)
        right_layout.setSpacing(8)

        # 1) The decision bar: built here, placed under the splitter so it stays in sight in any window size
        approval_group = QGroupBox('Human decision')
        approval_group.setAccessibleName('Human decision')
        self.decision_bar = approval_group
        app_layout = QVBoxLayout(approval_group)
        app_layout.setContentsMargins(8, 4, 8, 4)
        app_layout.setSpacing(4)

        self.decision_header = QLabel('No model loaded.')
        self.decision_header.setStyleSheet('font-weight: 700;')
        self.decision_header.setWordWrap(True)
        app_layout.addWidget(self.decision_header)

        self.blocker_label = QLabel('')
        self.blocker_label.setStyleSheet('color: #9B1C1C; font-weight: 600;')
        self.blocker_label.setWordWrap(True)
        self.blocker_label.setVisible(False)
        app_layout.addWidget(self.blocker_label)

        self.board_label = QLabel('')
        self.board_label.setStyleSheet('color: #9B1C1C; font-weight: 600;')
        self.board_label.setWordWrap(True)
        self.board_label.setVisible(False)
        app_layout.addWidget(self.board_label)

        note_row = QHBoxLayout()
        note_row.setSpacing(6)
        note_row.addWidget(QLabel('Note / reason:'))
        self.decision_comment = QLineEdit()
        self.decision_comment.setPlaceholderText('Optional approval note / required rejection reason…')
        self.decision_comment.textChanged.connect(self._update_decision_buttons)
        self.decision_comment.setMinimumWidth(80)
        note_row.addWidget(self.decision_comment, 1)
        app_layout.addLayout(note_row)

        dec_btns = QHBoxLayout()
        dec_btns.setSpacing(6)

        self.confirm_label = QLabel('Confirm:')
        dec_btns.addWidget(self.confirm_label)
        self.confirm_input = QLineEdit()
        self.confirm_input.setPlaceholderText('Type confirmation text to unlock decision')
        self.confirm_input.textChanged.connect(self._update_decision_buttons)
        self.confirm_input.setMinimumWidth(80)
        dec_btns.addWidget(self.confirm_input, 1)
        self.approve_btn = QPushButton('Approve')
        self.approve_btn.setStyleSheet(
            'QPushButton { background-color: #166534; color: white; font-weight: 600; padding: 5px 12px; }'
            'QPushButton:disabled { background-color: #9CA3AF; color: #F3F4F6; }'
        )
        self.approve_btn.clicked.connect(lambda: self._submit_decision('approve'))
        dec_btns.addWidget(self.approve_btn)

        self.reject_btn = QPushButton('Reject')
        self.reject_btn.setStyleSheet(
            'QPushButton { background-color: #991B1B; color: white; font-weight: 600; padding: 5px 12px; }'
            'QPushButton:disabled { background-color: #9CA3AF; color: #F3F4F6; }'
        )
        self.reject_btn.clicked.connect(lambda: self._submit_decision('reject'))
        dec_btns.addWidget(self.reject_btn)
        app_layout.addLayout(dec_btns)

        # 2) Anchored Review Comment Group
        comment_group = QGroupBox('Post Review Comment')
        c_layout = QVBoxLayout(comment_group)
        c_layout.setSpacing(5)

        anchor_row = QHBoxLayout()
        self.anchor_label = QLabel('Anchor: general (click plot or finding to pin)')
        self.anchor_label.setObjectName('sectionHint')
        self.anchor_label.setWordWrap(True)
        anchor_row.addWidget(self.anchor_label, 1)
        self.clear_anchor_btn = QPushButton('Clear')
        self.clear_anchor_btn.clicked.connect(self.clear_anchor)
        self.clear_anchor_btn.setVisible(False)
        anchor_row.addWidget(self.clear_anchor_btn)
        c_layout.addLayout(anchor_row)

        sev_row = QHBoxLayout()
        sev_row.addWidget(QLabel('Severity:'))
        self.severity_combo = QComboBox()
        self.severity_combo.addItems(['change', 'question', 'note'])
        sev_row.addWidget(self.severity_combo)
        sev_row.addStretch()
        c_layout.addLayout(sev_row)

        self.comment_input = QLineEdit()
        self.comment_input.setPlaceholderText('Describe what should change or ask the modeler…')
        self.comment_input.textChanged.connect(self._update_buttons)
        c_layout.addWidget(self.comment_input)

        self.post_comment_btn = QPushButton('Post comment')
        self.post_comment_btn.setIcon(make_icon('feedback'))
        self.post_comment_btn.clicked.connect(self._post_comment)
        c_layout.addWidget(self.post_comment_btn)
        right_layout.addWidget(comment_group)

        # 3) Recorded Comments & Reply
        threads_group = QGroupBox('Model Comments')
        t_layout = QVBoxLayout(threads_group)
        t_layout.setSpacing(4)
        self.comments_table = _make_compact_table(['#', 'Sev', 'Status', 'Comment'])
        self.comments_table.itemSelectionChanged.connect(self._on_comment_selected)
        t_layout.addWidget(self.comments_table, 1)

        self.thread_view = QPlainTextEdit()
        self.thread_view.setReadOnly(True)
        self.thread_view.setMaximumHeight(96)
        self.thread_view.setPlaceholderText('Select a comment to view its thread.')
        t_layout.addWidget(self.thread_view)

        rep_row = QHBoxLayout()
        self.reply_input = QLineEdit()
        self.reply_input.setPlaceholderText('Reply to selected comment…')
        self.reply_input.textChanged.connect(self._update_buttons)
        rep_row.addWidget(self.reply_input, 1)
        self.reply_btn = QPushButton('Reply')
        self.reply_btn.clicked.connect(self._send_reply)
        rep_row.addWidget(self.reply_btn)
        t_layout.addLayout(rep_row)
        right_layout.addWidget(threads_group, 1)

        main_split.addWidget(right_pane)
        main_split.setSizes([860, 380])
        main_split.setChildrenCollapsible(False)
        self.session_stack = QStackedWidget()
        self.session_stack.addWidget(main_split)
        self.stored_fluid = FluidStoredView(self)
        self.stored_fluid.changed.connect(self._update_buttons)
        self.session_stack.addWidget(self.stored_fluid)
        self.stored_rock = RockStoredView(self)
        self.stored_rock.changed.connect(self._update_buttons)
        self.session_stack.addWidget(self.stored_rock)
        root.addWidget(self.session_stack, 1)
        self.review_scroll.setWidget(content)
        outer.addWidget(self.review_scroll, 1)
        outer.addWidget(approval_group)

        self._update_buttons()
        self._update_decision_buttons()

    # ------------------------------------------------------------ external API
    def set_theme(self, theme: str):
        self._theme = 'dark' if theme == 'dark' else 'light'
        self.canvas.set_theme(self._theme)
        self.stored_fluid.set_theme(self._theme)
        self.stored_rock.set_theme(self._theme)
        if self._meta is not None:
            self._render_findings(self._meta.get('findings') or [])

    def set_study(self, name: str):
        name = name or ''
        if self._study != name and self._stored_visible:
            self._leave_stored_view()
        self._study = name
        self._show_context()

    def _show_context(self):
        """Study, model, version, status, QC and comment counts of the version under review (#32)."""
        if self._stored_visible:
            self.context_label.setText((f'Study {self._study} · ' if self._study else '') +
                                       ('Stored rock QA/QC' if self._active_stored() is self.stored_rock else 'Stored fluid QA/QC') + ' · read-only inspection')
            return
        meta = self._meta
        if meta is None:
            self.context_label.setText(f'Study {self._study} · no model version loaded.' if self._study
                                       else 'No model version loaded.')
            return
        findings = meta.get('findings') or []
        words = [str(f.get('status') or 'unknown').lower() for f in findings]
        order = ['pass', 'warn', 'fail'] + sorted(set(words) - {'pass', 'warn', 'fail'})
        qc = ', '.join(f'{words.count(w)} {w}' for w in order if w in ('pass', 'warn', 'fail') or words.count(w)) \
            if findings else 'no findings recorded'
        open_ = [c for c in self._comments if (c.get('status') or 'open') == 'open']
        change = sum(1 for c in open_ if c.get('severity') == 'change')
        self.context_label.setText(
            (f'Study {self._study} · ' if self._study else '')
            + f"{meta.get('kind', '')} {meta.get('model_name', '')} v{meta.get('version', '')} "
            f"(version ID {self._version_id}) · {meta.get('status', '')} · "
            f"QC {qc} · "
            f"{len(open_)} open comment(s), {change} change")

    def loaded_version(self) -> tuple | None:
        """(kind, version_id) of the session shown, or None."""
        if self._meta is None or self._version_id is None:
            return None
        return self._meta.get('kind', ''), self._version_id

    def version_evidence(self) -> dict | None:
        """The pinned finding or point, or else the version under review itself, for Ask AI."""
        pinned = self.pinned_evidence()
        if pinned is not None or self._meta is None or self._version_id is None:
            return pinned
        meta = self._meta
        return {'kind': meta.get('kind', ''), 'model_name': meta.get('model_name', ''),
                'version': meta.get('version', ''), 'status': meta.get('status', ''),
                'version_id': self._version_id, 'version_only': True,
                'source': 'ARSNT review workbench (the version under review)'}

    def set_active(self, active: bool):
        self._active = active
        if not active and self._stored_visible and self._active_stored().target is not None:
            self._active_stored().invalidate('Workspace is not current. Refresh the study, then load QA/QC.')
        self._update_buttons()
        self._update_decision_buttons()

    def set_model_versions(self, versions: list[dict]):
        previous = self.selected_model_version()
        prev_key = (previous['kind'], previous['version_id']) if previous else None
        self._model_versions = list(versions)
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for row in self._model_versions:
            label = f"{row['kind']} · {row['model_name']} v{row['version']} ({row['status']})"
            self.model_combo.addItem(label, row)
        if prev_key is not None:
            for idx, row in enumerate(self._model_versions):
                if (row['kind'], row['version_id']) == prev_key:
                    self.model_combo.setCurrentIndex(idx)
                    break
        self.model_combo.blockSignals(False)
        self._on_model_selected()

    def selected_model_version(self) -> dict | None:
        idx = self.model_combo.currentIndex()
        if 0 <= idx < len(self._model_versions):
            return self._model_versions[idx]
        return None

    def select_model_version(self, kind: str, version_id: int) -> bool:
        for idx, row in enumerate(self._model_versions):
            if row['kind'] == kind and row['version_id'] == version_id:
                self.model_combo.setCurrentIndex(idx)
                return True
        return False

    def _on_model_selected(self, *_):
        row = self.selected_model_version()
        if self._stored_visible:
            view = self._active_stored()
            target = view.target
            kind = 'res' if view is self.stored_rock else 'fluid'
            if row is None or row['kind'] != kind:
                self._leave_stored_view()
            elif target is not None and target[1] != row['version_id']:
                view.invalidate('Selection changed. Load QA/QC for the selected revision.')
        self._update_buttons()

    def _emit_stored_fluid(self):
        row = self.selected_model_version()
        if self._active and row is not None and row['kind'] == 'fluid':
            self.stored_fluid_requested.emit(row['version_id'])

    def _active_stored(self):
        return self.session_stack.currentWidget()

    def _emit_stored_rock(self):
        row = self.selected_model_version()
        if self._active and row is not None and row['kind'] == 'res':
            self.stored_rock_requested.emit(row['version_id'])

    def open_stored_rock(self, connection: Connection, version_id: int):
        row = self.selected_model_version()
        if not self._active or row is None or row['kind'] != 'res' or row['version_id'] != version_id:
            return
        self._open_stored(self.stored_rock, connection, version_id)

    def open_stored_fluid(self, connection: Connection, version_id: int):
        row = self.selected_model_version()
        if not self._active or row is None or row['kind'] != 'fluid' or row['version_id'] != version_id:
            return
        self._open_stored(self.stored_fluid, connection, version_id)

    def _open_stored(self, view, connection, version_id):
        if self._stored_visible:
            self._leave_stored_view()
        # This is a separate read-only inspection: never keep another revision's
        # review session or decision controls visible alongside it.
        self.server.stop()
        self._reset_session_view()
        self._stored_visible = True
        self.session_stack.setCurrentWidget(view)
        self.decision_bar.hide()
        self.status_label.hide()
        self._show_context()
        view.load(connection, version_id)
        self._update_buttons()
        self._update_decision_buttons()

    def _leave_stored_view(self):
        if not self._stored_visible:
            return
        self._stored_visible = False
        self._active_stored().invalidate()
        self.session_stack.setCurrentIndex(0)
        self.decision_bar.show()
        self.status_label.show()
        self.status_label.setText('Select a model version and click "Load QC & Visualization" for review, '
                                  'or load native fluid or rock QA/QC.')
        self._show_context()

    def _refresh_visible(self):
        if self._stored_visible:
            if self._active:
                self._active_stored().refresh()
        else:
            self.reload_session()

    def _emit_open_selected(self):
        row = self.selected_model_version()
        if not self._active or row is None:
            return
        label = f"{row['kind']} {row['model_name']} v{row['version']}"
        self.open_requested.emit(row['kind'], row['version_id'], label)

    def _resinsight_target(self) -> int | None:
        """The geo version to open: the one under review when a session is loaded, else the selected one."""
        loaded = self.loaded_version()
        if loaded is not None:
            return loaded[1] if loaded[0] == 'geo' else None
        row = self.selected_model_version()
        return int(row['version_id']) if row is not None and row.get('kind') == 'geo' else None

    def _emit_resinsight_selected(self):
        target = self._resinsight_target()
        if self._active and target is not None:
            self.resinsight_requested.emit('geo', target)

    def open_model_workbench(self, program: str, args: list[str], working_dir: Path,
                             kind: str, version_id: int, label: str):
        self._leave_stored_view()
        self._reset_session_view()
        self.status_label.setText(f'Starting ARSNT Core QC engine for {label}…')
        self.status_message.emit(f'Starting native QC & Visualization session for {label}…')
        self.server.start(program, args, working_dir, kind, version_id)
        self._update_buttons()

    def attach_client(self, client: ReviewClient, version_id: int):
        """Directly attach a ReviewClient (used on server ready and in unit tests)."""
        self._leave_stored_view()
        self._client = client
        self._version_id = version_id
        self.reload_session()

    def stop_workbench(self):
        self._leave_stored_view()
        self.server.stop()
        self._reset_session_view()
        self.status_label.setText(
            'Select a model version and click "Load QC & Visualization" to inspect QC findings, '
            'native 2D plots, anchored comments, and human approval controls.'
        )
        self._update_buttons()
        self._update_decision_buttons()

    def _reset_session_view(self):
        self._client = None
        self._version_id = None
        self._meta = None
        self._current_spec = None
        self._active_anchor = None
        self._pinned = None
        self._comments = []
        self._clear_dynamic_controls()
        self.view_combo.blockSignals(True)
        self.view_combo.clear()
        self.view_combo.blockSignals(False)
        self.canvas.clear('No QC visualization session active.')
        self.viz_stack.setCurrentWidget(self.canvas)
        self.spec_tree.clear()
        self.findings_table.setRowCount(0)
        self.qc_rollup.setText('')
        self.comments_table.setRowCount(0)
        self.thread_view.clear()
        self.decision_header.setText('No model loaded.')
        self._shown_decision = None
        self._shown_submission = (None, None)
        self.blocker_label.setVisible(False)
        self.confirm_input.clear()
        self.decision_comment.clear()
        self.clear_anchor()
        self._show_context()

    # ------------------------------------------------------------ server callbacks
    def _on_server_ready(self, url: str, kind: str, version_id: int):
        if self._stored_visible:
            return
        try:
            client, parsed_vid = ReviewClient.from_workbench_url(url)
        except Exception as exc:
            self._on_server_failed(str(exc))
            return
        self.status_message.emit(
            f'Connected native QC & Visualization workbench for {kind} version ID {version_id} '
            f'on 127.0.0.1:{client.port}.'
        )
        self.attach_client(client, parsed_vid or version_id)

    def _on_server_failed(self, message: str):
        if self._stored_visible:
            return
        self._reset_session_view()
        self.status_label.setText(f'QC workbench failed: {message}')
        self.canvas.clear(f'Could not start ARSNT Core QC session:\n\n{message}')
        self.status_message.emit(f'Native QC workbench error: {message}')
        self._update_buttons()
        self._update_decision_buttons()

    def _on_server_stopped(self):
        self._client = None
        self._update_buttons()
        self._update_decision_buttons()

    # ------------------------------------------------------------ Core JSON sync
    def reload_session(self):
        if self._client is None or self._version_id is None:
            return
        try:
            meta = self._client.meta(self._version_id)
            comments_payload = self._client.comments(self._version_id)
        except ReviewClientError as exc:
            self.status_label.setText(f'Failed to read Core QC metadata: {exc}')
            self.status_message.emit(f'QC metadata load failed: {exc}')
            return

        self._meta = meta
        self._comments = comments_payload.get('comments') or []
        kind = meta.get('kind', '')
        mname = meta.get('model_name', '')
        ver = meta.get('version', '')
        status = meta.get('status', '')
        self.status_label.setText(
            f'Native Core QC Session — {kind} {mname} v{ver} ({status}) · '
            f'{len(meta.get("views") or [])} view(s) · {len(meta.get("findings") or [])} finding(s)'
        )

        self._render_findings(meta.get('findings') or [])
        self._render_decision_panel(meta)
        self._render_comments(self._comments)

        views = meta.get('views') or []
        prev_view = self.view_combo.currentText()
        prev_spec = self._build_spec() if prev_view else None        # the controls the engineer set
        prev_ranges = self.canvas.view_ranges()
        self._show_context()
        self._building_controls = True
        self.view_combo.blockSignals(True)
        self.view_combo.clear()
        self.view_combo.addItems(views)
        if prev_view in views:
            self.view_combo.setCurrentText(prev_view)
        self.view_combo.blockSignals(False)
        self._building_controls = False

        if views:
            self.viz_stack.setCurrentWidget(self.canvas)
            self._rebuild_view_controls()
            same_view = prev_spec is not None and prev_spec.get('fig') == self.view_combo.currentText()
            if same_view:
                self._restore_controls(prev_spec)
            self._fetch_and_render_view()
            if same_view and self._build_spec() == prev_spec:
                self.canvas.restore_ranges(prev_ranges)                 # the zoom and pan, kept (#32)
        else:
            self._clear_dynamic_controls()
            self._render_spec_tree(meta)
            self.viz_stack.setCurrentWidget(self.spec_tree)

        self._update_buttons()
        self._update_decision_buttons()

    def _restore_controls(self, spec: dict):
        self._building_controls = True
        for name, widget in self._arg_widgets.items():
            if name not in spec:
                continue
            value = spec[name]
            if isinstance(widget, QComboBox):
                index = widget.findData(value)
                widget.setCurrentIndex(index if index >= 0 else max(0, widget.findText(str(value))))
            elif isinstance(widget, QSpinBox):
                widget.setValue(int(value))
            elif isinstance(widget, QCheckBox):
                widget.setChecked(bool(value))
        self._building_controls = False

    def _render_spec_tree(self, meta: dict):
        self.spec_tree.clear()
        header = QTreeWidgetItem(self.spec_tree, ['Model Summary', ''])
        header.setExpanded(True)
        for k, v in (
            ('Kind', meta.get('kind')),
            ('Model', meta.get('model_name')),
            ('Version', f"v{meta.get('version')} (ID {meta.get('version_id')})"),
            ('Status', meta.get('status')),
            ('Unit system', meta.get('unit_system') or '—'),
        ):
            QTreeWidgetItem(header, [k, str(v)])

        spec = meta.get('spec') or {}
        if isinstance(spec, dict) and spec:
            spec_group = QTreeWidgetItem(self.spec_tree, ['Specification', ''])
            spec_group.setExpanded(True)
            for k, v in spec.items():
                QTreeWidgetItem(spec_group, [str(k), str(v)])

        assumptions = meta.get('assumptions') or []
        if assumptions:
            a_group = QTreeWidgetItem(self.spec_tree, ['Assumptions', ''])
            a_group.setExpanded(True)
            for idx, item in enumerate(assumptions, 1):
                QTreeWidgetItem(a_group, [f'#{idx}', str(item)])

    def _clear_dynamic_controls(self):
        self._arg_widgets.clear()
        while self.dynamic_controls.count():
            item = self.dynamic_controls.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_view_controls(self):
        self._clear_dynamic_controls()
        if not self._meta:
            return
        fig = self.view_combo.currentText()
        if not fig:
            return
        self._building_controls = True
        view_args = (self._meta.get('view_args') or {}).get(fig)
        if view_args is not None:
            for arg in view_args:
                name = arg['name']
                lbl = QLabel(f'{name}:')
                self.dynamic_controls.addWidget(lbl)
                if 'choices' in arg:
                    combo = QComboBox()
                    for ch in arg['choices']:
                        combo.addItem(str(ch), ch)
                    combo.currentIndexChanged.connect(self._on_control_changed)
                    self.dynamic_controls.addWidget(combo)
                    self._arg_widgets[name] = combo
                elif 'min' in arg and 'max' in arg:
                    spin = QSpinBox()
                    spin.setRange(int(arg['min']), int(arg['max']))
                    spin.setValue(int(arg.get('default', arg['min'])))
                    spin.valueChanged.connect(self._on_control_changed)
                    self.dynamic_controls.addWidget(spin)
                    self._arg_widgets[name] = spin
        else:
            # Geo views expose keywords, grid, wells, versions in meta
            keywords = self._meta.get('keywords') or []
            grid = self._meta.get('grid') or [1, 1, 1]
            wells = self._meta.get('wells') or []
            if fig in ('layer_map', 'section', 'diff_map') and keywords:
                self.dynamic_controls.addWidget(QLabel('Property:'))
                kw_box = QComboBox()
                kw_box.addItems([str(k) for k in keywords])
                kw_box.currentIndexChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(kw_box)
                self._arg_widgets['kw'] = kw_box
            if fig in ('layer_map', 'diff_map') and len(grid) >= 3:
                self.dynamic_controls.addWidget(QLabel('Layer:'))
                spin = QSpinBox()
                spin.setRange(1, max(1, int(grid[2])))
                spin.setValue(1)
                spin.valueChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(spin)
                self._arg_widgets['layer'] = spin
            if fig == 'section':
                self.dynamic_controls.addWidget(QLabel('Along:'))
                along = QComboBox()
                along.addItems(['x', 'y'])
                along.currentIndexChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(along)
                self._arg_widgets['along'] = along
                if wells:
                    self.dynamic_controls.addWidget(QLabel('Well:'))
                    w_box = QComboBox()
                    w_box.addItems([str(w) for w in wells])
                    w_box.currentIndexChanged.connect(self._on_control_changed)
                    self.dynamic_controls.addWidget(w_box)
                    self._arg_widgets['well'] = w_box
            if fig == 'well' and wells:
                self.dynamic_controls.addWidget(QLabel('Well:'))
                w_box = QComboBox()
                w_box.addItems([str(w) for w in wells])
                w_box.currentIndexChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(w_box)
                self._arg_widgets['well'] = w_box
            if fig in ('layer_map', 'section'):
                chk = QCheckBox('log10')
                chk.stateChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(chk)
                self._arg_widgets['log'] = chk
            if fig == 'diff_map':
                others = [v for v in (self._meta.get('versions') or []) if v.get('version_id') != self._version_id]
                if others:
                    self.dynamic_controls.addWidget(QLabel('Base:'))
                    b_box = QComboBox()
                    for v in others:
                        b_box.addItem(f"v{v['version']}", v['version_id'])
                    b_box.currentIndexChanged.connect(self._on_control_changed)
                    self.dynamic_controls.addWidget(b_box)
                    self._arg_widgets['base_version_id'] = b_box
        self._building_controls = False

    def _build_spec(self) -> dict:
        spec: dict = {'fig': self.view_combo.currentText(), 'version_id': self._version_id}
        for name, widget in self._arg_widgets.items():
            if isinstance(widget, QComboBox):
                data = widget.currentData()
                spec[name] = data if data is not None else widget.currentText()
            elif isinstance(widget, QSpinBox):
                spec[name] = widget.value()
            elif isinstance(widget, QCheckBox):
                spec[name] = widget.isChecked()
        return spec

    def _on_view_changed(self):
        if self._building_controls or self._client is None:
            return
        self._rebuild_view_controls()
        self._fetch_and_render_view()

    def _on_control_changed(self):
        if self._building_controls or self._client is None:
            return
        self._fetch_and_render_view()

    def _fetch_and_render_view(self):
        if self._client is None or not self.view_combo.currentText():
            return
        spec = self._build_spec()
        try:
            res = self._client.view(spec)
        except ReviewClientError as exc:
            self.canvas.clear(f'Core could not render view "{spec["fig"]}":\n{exc}')
            return
        self._current_spec = res.get('spec') or spec
        self.canvas.set_figure(res.get('figure'))

    # ------------------------------------------------------------ QC & anchoring
    def _render_findings(self, findings: list[dict]):
        self.findings_table.setRowCount(len(findings))
        counts = {'pass': 0, 'warn': 0, 'fail': 0}
        for r, f in enumerate(findings):
            st = str(f.get('status') or '').lower()
            if st in counts:
                counts[st] += 1
            vals = [
                str(f.get('area') or ''),
                str(f.get('check') or ''),
                str(f.get('status') or ''),
                str(f.get('detail') or f.get('message') or ''),
            ]
            for c, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                item.setToolTip(txt)
                if c == 2:
                    colors = status_colors(txt, self._theme)
                    if colors is not None:
                        item.setBackground(colors[0])
                        item.setForeground(colors[1])
                self.findings_table.setItem(r, c, item)
        self.findings_table.resizeRowsToContents()
        self.qc_rollup.setText(f"{counts['pass']} pass · {counts['warn']} warn · {counts['fail']} fail")

    def _on_finding_clicked(self, row: int, _col: int):
        if not self._meta:
            return
        findings = self._meta.get('findings') or []
        if 0 <= row < len(findings):
            f = findings[row]
            key = f"{f.get('area', '')}: {f.get('check', '')}"
            self._set_anchor({'finding': key}, f'QC finding · {key}')
            self._pinned = {'finding': {k: f.get(k) for k in ('area', 'check', 'status', 'detail') if k in f}}

    def _on_canvas_clicked(self, role: str, point: dict):
        if self._client is None or not self._current_spec:
            return
        try:
            res = self._client.locate(self._current_spec, role, point)
        except ReviewClientError:
            return
        if 'anchor' in res:
            describe = res.get('describe')
            label = res.get('label') or (describe if isinstance(describe, str) else '') or str(res['anchor'])
            self._set_anchor(res['anchor'], label)
            self._pinned = {'label': label, 'anchor': res['anchor'], 'figure': self.view_combo.currentText(),
                            'source': 'ARSNT review workbench (Core locate)'}
            if describe and describe != label:
                self._pinned['values'] = describe        # Core's values for the point, kept with its label (#59)

    def _on_canvas_hover(self, text: str):
        if text:
            self.hover_label.setText(text)
        else:
            self.hover_label.setText(
                'Wheel: zoom · Right-drag or Shift+drag: pan · Double-click: reset · Click: pin anchor'
            )

    def _set_anchor(self, anchor: dict, label: str):
        self._active_anchor = anchor
        self.anchor_label.setText(f'Pinned: {label}')
        self.clear_anchor_btn.setVisible(True)

    def pinned_evidence(self) -> dict | None:
        """The pinned QC finding or plot point, with the model version shown, or None."""
        if self._pinned is None or self._meta is None or self._version_id is None:
            return None
        meta = self._meta
        return {'kind': meta.get('kind', ''), 'model_name': meta.get('model_name', ''),
                'version': meta.get('version', ''), 'status': meta.get('status', ''),
                'version_id': self._version_id, **self._pinned}

    def clear_anchor(self):
        self._active_anchor = None
        self._pinned = None
        self.anchor_label.setText('Anchor: general (click plot or finding to pin)')
        self.clear_anchor_btn.setVisible(False)

    # ------------------------------------------------------------ native approval
    def _render_decision_panel(self, meta: dict):
        dec = meta.get('decision') or {}
        kind = meta.get('kind', '')
        name = meta.get('model_name', '')
        ver = meta.get('version', '')
        status = dec.get('status') or meta.get('status') or 'unknown'
        confirm_text = dec.get('confirm_text') or f'{name} v{ver}'
        blockers = dec.get('blockers') or []
        can_decide = bool(dec.get('can_decide'))

        before = (self._shown_decision, self._shown_submission)
        self._shown_decision = (status, confirm_text, tuple(blockers), can_decide)
        self._shown_submission = (dec.get('qc_report_file_id'), dec.get('qc_ready_at'))
        if before[0] is not None and before != (self._shown_decision, self._shown_submission):
            self.confirm_input.clear()     # typed for what was shown before: type it again for this (#69 review)
        self.decision_header.setText(f'Decision on {kind} {name} v{ver} (version ID {self._version_id}) '
                                     f'[{status}]')
        self.confirm_label.setText(f"Type '{confirm_text}':")
        self.confirm_input.setPlaceholderText(f"Type '{confirm_text}' to unlock")

        if status != 'qc_ready':
            self.blocker_label.setText(f'This version is {status} (no pending decision).')
            self.blocker_label.setStyleSheet('color: #4B5563; font-weight: 600;')
            self.blocker_label.setVisible(True)
        elif not can_decide:
            self.blocker_label.setText('Core started without TTY; approval is locked in this session.')
            self.blocker_label.setStyleSheet('color: #9B1C1C; font-weight: 600;')
            self.blocker_label.setVisible(True)
        elif blockers:
            ids = ', '.join(f'#{i}' for i in blockers)
            self.blocker_label.setText(f'Blocked: open "change" comment(s) {ids} must be answered before approval.')
            self.blocker_label.setStyleSheet('color: #9B1C1C; font-weight: 600;')
            self.blocker_label.setVisible(True)
        else:
            self.blocker_label.setVisible(False)
        self._update_decision_buttons()

    def _board(self):
        """The app's eligibility for the version under review, on the board as it is, or None."""
        loaded = self.loaded_version()
        if self.board_check is None or loaded is None:
            return None
        return self.board_check(*loaded)

    def _show_board(self, board):
        """Studio's guards (stale, disconnected, superseded, gone, a change comment Core's panel doesn't list yet)
        and a missing QC report, beside Core's own state."""
        lines = []
        if self._meta is not None and not self._meta.get('qc_report', True):
            lines.append("⚠ No QC report recorded: Core records no decision on this version.")
        if self._board_has_another_report(board):
            lines.append('⚠ The board shows another QC report for this version than the one shown here: '
                         'Refresh to see what you decide on.')
        if board is not None:
            shown = (self._shown_decision or ((), (), ()))[2]          # the change comments Core's panel lists
            lines += [f'⚠ {b}' for b in board.blockers if 'no QC report' not in b       # said once, above
                      and not any(b.startswith(f'Open change comment #{i}:') for i in shown)]
            lines += [f'· {n}' for n in board.notes]
        self.board_label.setText('\n'.join(lines))
        self.board_label.setVisible(bool(lines))

    def _board_has_another_report(self, board) -> bool:
        """The study's board has read another QC report for this version than Core's panel shows (#69)."""
        shown = self._shown_submission[0]
        on_board = (board.evidence or (None,))[0] if board is not None else None
        return shown is not None and on_board is not None and int(on_board) != int(shown)

    def _update_decision_buttons(self):
        if self._client is None or self._meta is None:
            self.approve_btn.setEnabled(False)
            self.reject_btn.setEnabled(False)
            self.confirm_input.setEnabled(False)
            self.decision_comment.setEnabled(False)
            return
        dec = self._meta.get('decision') or {}
        board = self._board()
        self._show_board(board)
        board_ok = (board is None or board.reject or board.approve) and not self._board_has_another_report(board)
        has_report = bool(self._meta.get('qc_report', True))   # Core refuses any decision without one
        ready = self._active and board_ok and has_report and (dec.get('status') == 'qc_ready') \
            and bool(dec.get('can_decide'))
        self.confirm_input.setEnabled(ready)
        self.decision_comment.setEnabled(ready)
        confirm_ok = ready and (self.confirm_input.text().strip() == (dec.get('confirm_text') or ''))
        has_blockers = bool(dec.get('blockers'))
        has_reason = bool(self.decision_comment.text().strip())
        self.approve_btn.setEnabled(confirm_ok and not has_blockers and (board is None or board.approve))
        self.reject_btn.setEnabled(confirm_ok and has_reason and (board is None or board.reject))

    def _submit_decision(self, action: str):
        if self._client is None or self._version_id is None or self._meta is None:
            return
        button = self.approve_btn if action == 'approve' else self.reject_btn
        if not button.isEnabled():
            return
        why = self._why_not_now(action)
        if why:
            QMessageBox.warning(self, 'Not recorded', f"Nothing was recorded: {why.rstrip('.')}.\n\n"
                                'Look at the version again before deciding.')
            self.status_message.emit(f'Native {action} not recorded: {why}')
            self.confirm_input.clear()
            self.reload_session()
            return
        report, submitted = self._shown_submission
        try:
            res = self._client.decide(
                self._version_id,
                action,
                confirm=self.confirm_input.text().strip(),
                comment=self.decision_comment.text().strip(),
                qc_report_file_id=report, qc_ready_at=submitted,
            )
        except ReviewClientError as exc:
            # say why, show the version as Core has it now, never resend (#69)
            if exc.refused:
                QMessageBox.warning(self, f'{action.capitalize()} not recorded', f'{exc}\n\n'
                                    'Look at the version again before deciding.')
                self.status_message.emit(f'Native {action} not recorded: {exc}')
            else:                          # no answer: Core may have recorded it before the reply was lost
                QMessageBox.warning(self, f'{action.capitalize()}: no answer from Core',
                                    f'Studio could not tell whether Core recorded the decision ({exc}).\n\n'
                                    "The version is shown again as Core has it now: check its status before "
                                    'deciding again.')
                self.status_message.emit(f'Native {action}: no answer from Core ({exc}); reloaded to check')
                self.decision_recorded.emit()      # the board refreshes too, in case it was
            self.confirm_input.clear()
            self.reload_session()
            return
        summary = res.get('spoken_summary') or f'Recorded {action} decision.'
        self.status_message.emit(summary)
        self.confirm_input.clear()
        self.decision_comment.clear()
        self.reload_session()
        self.decision_recorded.emit()

    def _why_not_now(self, action: str) -> str | None:
        """Read Core and the study again: the version, its state and its blockers must be what the engineer saw."""
        kind, vid = self.loaded_version()
        if self.recheck is not None:
            why = self.recheck(kind, vid, action, self._board())
            if why:
                return why
        try:
            meta = self._client.meta(vid)
        except ReviewClientError as exc:
            return f'could not read the version again from Core ({exc})'
        if meta.get('version_id', vid) != vid or meta.get('kind', kind) != kind:
            return 'Core answered for another version'
        dec = meta.get('decision') or {}
        now = (dec.get('status') or meta.get('status') or 'unknown', dec.get('confirm_text') or
               f"{meta.get('model_name', '')} v{meta.get('version', '')}", tuple(dec.get('blockers') or []),
               bool(dec.get('can_decide')))
        if meta.get('qc_report') != self._meta.get('qc_report'):
            return f'{kind} version ID {vid} has another QC report now'
        if (dec.get('qc_report_file_id'), dec.get('qc_ready_at')) != self._shown_submission:
            return f'{kind} version ID {vid} was resubmitted since it was shown (another QC report or submission)'
        if now != self._shown_decision:
            return (f"{kind} version ID {vid} changed since it was shown: now {now[0]}"
                    + (f", open change comment(s) {', '.join(f'#{i}' for i in now[2])}" if now[2] else ''))
        return None

    # ------------------------------------------------------------ comments & replies
    def _render_comments(self, comments: list[dict]):
        self.comments_table.setRowCount(len(comments))
        for r, c in enumerate(comments):
            vals = [str(c.get('id', '')), str(c.get('severity', '')),
                    str(c.get('status', '')), str(c.get('comment', ''))]
            for col, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                item.setToolTip(txt)
                if col in (1, 2):
                    colors = status_colors(txt, self._theme)
                    if colors is not None:
                        item.setBackground(colors[0])
                        item.setForeground(colors[1])
                self.comments_table.setItem(r, col, item)
        self.comments_table.resizeRowsToContents()
        self._on_comment_selected()

    def _selected_comment(self) -> dict | None:
        sel = self.comments_table.selectedItems()
        if sel and sel[0].row() < len(self._comments):
            return self._comments[sel[0].row()]
        return None

    def _on_comment_selected(self):
        c = self._selected_comment()
        if c is None:
            self.thread_view.clear()
        else:
            lines = [f"{c.get('created_at', '')}  {c.get('reviewer', 'reviewer')}: {c.get('comment', '')}"]
            for m in c.get('messages') or []:
                lines.append(f"{m.get('created_at', '')}  {m.get('author', '')} ({m.get('author_role', '')}): {m.get('body', '')}")
            self.thread_view.setPlainText('\n\n'.join(lines))
        self._update_buttons()

    def _post_comment(self):
        if self._client is None or self._version_id is None:
            return
        text = self.comment_input.text().strip()
        if not text:
            return
        try:
            self._client.add_comment(
                self._version_id,
                text,
                anchor=self._active_anchor,
                view=self._current_spec,
                severity=self.severity_combo.currentText(),
            )
        except ReviewClientError as exc:
            QMessageBox.warning(self, 'Could not post comment', str(exc))
            return
        self.comment_input.clear()
        self.clear_anchor()
        self.status_message.emit('Posted review comment via ARSNT Core.')
        self.reload_session()
        self.decision_recorded.emit()

    def _send_reply(self):
        c = self._selected_comment()
        if self._client is None or c is None:
            return
        body = self.reply_input.text().strip()
        if not body:
            return
        try:
            self._client.reply(int(c['id']), body)
        except ReviewClientError as exc:
            QMessageBox.warning(self, 'Could not send reply', str(exc))
            return
        self.reply_input.clear()
        self.status_message.emit(f"Sent reply on comment #{c['id']} via ARSNT Core.")
        self.reload_session()
        self.decision_recorded.emit()

    def _update_buttons(self):
        row = self.selected_model_version()
        has_model = row is not None
        connected = self._client is not None
        self.open_btn.setEnabled(self._active and has_model)
        self.stored_fluid_btn.setEnabled(self._active and has_model and row['kind'] == 'fluid'
                                         and not (self._stored_visible and self.stored_fluid.loading))
        self.stored_rock_btn.setEnabled(self._active and has_model and row['kind'] == 'res'
                                        and not (self._stored_visible and self.stored_rock.loading))
        self.stored_fluid_btn.setVisible(not has_model or row['kind'] != 'res')
        self.stored_rock_btn.setVisible(has_model and row['kind'] == 'res')
        self.resinsight_btn.setEnabled(self._active and self._resinsight_target() is not None)
        self.ask_ai_btn.setEnabled(self._active and connected)
        if self._stored_visible:
            self.refresh_btn.setEnabled(self._active and self._active_stored().target is not None and
                                        not self._active_stored().loading)
            self.reset_zoom_btn.setEnabled(self._active_stored().target is not None and not self._active_stored().loading)
        else:
            self.refresh_btn.setEnabled(connected)
            self.reset_zoom_btn.setEnabled(connected and self.viz_stack.currentWidget() is self.canvas)
        self.stop_btn.setEnabled(self._stored_visible or connected or self.server.is_running)
        self.post_comment_btn.setEnabled(connected and bool(self.comment_input.text().strip()))
        self.comment_input.setEnabled(connected)
        self.severity_combo.setEnabled(connected)
        has_comment = self._selected_comment() is not None
        self.reply_input.setEnabled(connected and has_comment)
        self.reply_btn.setEnabled(connected and has_comment and bool(self.reply_input.text().strip()))
