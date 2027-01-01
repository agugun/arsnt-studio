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

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
    QFrame, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidget, QTableWidgetItem,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .plot_canvas import NativePlotCanvas, TypedArrayError, decode_figure
from .fluid_view import FluidStoredView
from .rock_view import RockStoredView
from .well_view import NativeWellQCView
from .sim_view import NativeSimQCView
from .sim_state_view import NativeSimStateView
from .init_view import NativeInitQCView
from .backend import Connection
from .review_client import ReviewClient, ReviewClientError
from .theme import make_icon, status_colors
from .warning_justifications import JustificationForm, parse as parse_findings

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


SECTION_CONTROLS = ('through', 'cell_i', 'cell_j', 'well')     # turned into Core's 'cell' or 'well' (M0D.1)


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


class _CoreCallSignals(QObject):
    finished = Signal(str, int, object, object)          # key, generation, result, error


class _CoreCall(QRunnable):
    """One read from ARSNT Core off the GUI thread (#214 D1), as the other native views read theirs."""

    def __init__(self, key: str, generation: int, fn):
        super().__init__()
        self.key, self.generation, self.fn = key, generation, fn
        self.signals = _CoreCallSignals()

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:                          # given to the GUI thread as it came
            self.signals.finished.emit(self.key, self.generation, None, exc)
        else:
            self.signals.finished.emit(self.key, self.generation, result, None)


class NativeQCWorkbench(QWidget):
    """Fully native desktop QC visualization, review, and human approval panel."""

    open_requested = Signal(str, int, str)   # kind, version_id, label
    stored_rock_requested = Signal(int)
    stored_fluid_requested = Signal(int)     # exact selected fluid revision, read only
    stored_well_requested = Signal(int)
    stored_decision_requested = Signal(bool)  # reject?; exact loaded target checked by Studio      # exact selected well revision, read only
    resinsight_requested = Signal(str, int)  # kind, version_id
    status_message = Signal(str)
    decision_recorded = Signal()             # emitted after Core approves/rejects or posts comment
    ask_ai_requested = Signal()              # the engineer asks AI about the version under review (#32)
    back_requested = Signal()                # back to the task the review was opened from (#32)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._theme = 'light'
        self._stored_visible = False
        self.stored_review_guard = None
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
        self._building_filter = False                 # #157: setting the cell filter's controls
        # the last view drawn, {kind, model_name, spec}: offered again on another revision of the same model (M0D.1)
        self._carry: dict | None = None
        self._core_gen = 0                                # #214 D2: raised by every new read from Core
        self._core_pending: dict[str, tuple] = {}         # key -> (generation, client, done, job, label)
        self._core_pool = QThreadPool(self)                # one at a time, in order, as Core's own server answers
        self._core_pool.setMaxThreadCount(1)
        self._finding: dict | None = None            # the selected QC finding and what Core says it is about (M0D.3)
        self._finding_targets: list[dict] = []
        self._core_figure: dict | None = None        # Core's figure as drawn, without Studio's overlay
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
        self.stored_well_btn = QPushButton('Load well QA/QC')
        self.stored_well_btn.setToolTip('Read native stored well trajectory, completions, events, and QC without starting a review session')
        self.stored_well_btn.clicked.connect(self._emit_stored_well)
        top.addWidget(self.stored_well_btn)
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
        self.stored_decision_bar = QWidget()
        stored_actions = QHBoxLayout(self.stored_decision_bar)
        stored_actions.setContentsMargins(0, 0, 0, 0)
        self.stored_approve_btn = QPushButton('Approve…')
        self.stored_reject_btn = QPushButton('Reject…')
        self.stored_approve_btn.clicked.connect(lambda: self.stored_decision_requested.emit(False))
        self.stored_reject_btn.clicked.connect(lambda: self.stored_decision_requested.emit(True))
        stored_actions.addWidget(self.stored_approve_btn)
        stored_actions.addWidget(self.stored_reject_btn)
        stored_actions.addStretch()
        root.addWidget(self.stored_decision_bar)
        self.stored_decision_bar.hide()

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
        left_layout.addWidget(self._make_filter_group())            # #157: Core's cell filter, across views
        # what the axes are (Core's areal grid or grid indices), a selection notice, and the pinned Core cell with
        # its sections (M0D.1)
        self.basis_label = QLabel('')
        self.basis_label.setObjectName('sectionHint')
        self.basis_label.setWordWrap(True)
        left_layout.addWidget(self.basis_label)
        self.selection_notice = QLabel('')
        self.selection_notice.setWordWrap(True)
        self.selection_notice.setVisible(False)
        left_layout.addWidget(self.selection_notice)
        cell_row = QHBoxLayout()
        cell_row.setSpacing(6)
        self.cell_info_label = QLabel('')
        self.cell_info_label.setWordWrap(True)
        cell_row.addWidget(self.cell_info_label, 1)
        self.section_i_btn = QPushButton('Section along I')
        self.section_i_btn.setToolTip('The section along I (row J fixed) through the pinned Core cell')
        self.section_i_btn.clicked.connect(lambda: self.open_section_through_anchor('x'))
        cell_row.addWidget(self.section_i_btn)
        self.section_j_btn = QPushButton('Section along J')
        self.section_j_btn.setToolTip('The section along J (column I fixed) through the pinned Core cell')
        self.section_j_btn.clicked.connect(lambda: self.open_section_through_anchor('y'))
        cell_row.addWidget(self.section_j_btn)
        self.profile_btn = QPushButton('Profile through this column')      # #151
        self.profile_btn.setToolTip("Core's vertical profile down the pinned cell's column, with its property")
        self.profile_btn.clicked.connect(self.open_profile_through_anchor)
        cell_row.addWidget(self.profile_btn)
        self.layer_map_btn = QPushButton('Layer map at this layer')        # #162
        self.layer_map_btn.setToolTip("Core's layer map at the pinned cell's layer (K)")
        self.layer_map_btn.clicked.connect(self.open_layer_map_through_anchor)
        cell_row.addWidget(self.layer_map_btn)
        left_layout.addLayout(cell_row)
        self._show_cell_actions(None)

        viz_split = QSplitter(Qt.Vertical)

        # Plot / Fluid Spec stack
        plot_box = QWidget()
        plot_layout = QVBoxLayout(plot_box)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        plot_layout.setSpacing(3)

        self.picture_filter_label = QLabel('')               # #171: Core's filter line on a map, section, profile
        self.picture_filter_label.setWordWrap(True)
        self.picture_filter_label.setVisible(False)
        plot_layout.addWidget(self.picture_filter_label)
        self.picture_faults_label = QLabel('')               # #202 D4: the FAULTS Core drew on a map or section
        self.picture_faults_label.setWordWrap(True)
        self.picture_faults_label.setVisible(False)
        plot_layout.addWidget(self.picture_faults_label)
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
        self.viz_stack.addWidget(self._make_table_page())          # Core's table views (#162)
        plot_layout.addWidget(self.viz_stack, 1)

        # Core's numbers for a distributions or crossplot view (M0D.4, #141): shown as Core gives them
        self.stats_table = QTreeWidget()
        self.stats_table.setHeaderLabels(['Statistic (Core)', 'Value'])
        self.stats_table.setRootIsDecorated(False)
        self.stats_table.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.stats_table.header().setStretchLastSection(True)
        self.stats_table.setMaximumHeight(190)
        self.stats_table.setVisible(False)
        self.stats_table.itemClicked.connect(self._on_stats_item_clicked)     # a geometry flag's cells (#146)
        plot_layout.addWidget(self.stats_table)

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

        self.findings_table = _make_compact_table(self.FINDING_HEADS)       # #194 D1: Observed, Limits
        self.findings_table.cellClicked.connect(self._on_finding_clicked)
        qc_layout.addWidget(self.findings_table, 1)
        # what the selected finding is about, as Core recorded it (#497), and its cells to step through (M0D.3, #139)
        self.finding_affects_label = QLabel('')
        self.finding_affects_label.setWordWrap(True)
        self.finding_affects_label.setVisible(False)
        qc_layout.addWidget(self.finding_affects_label)
        nav = QHBoxLayout()
        self.finding_target_combo = QComboBox()
        self.finding_target_combo.setToolTip("The cells, layers and wells Core recorded for this finding, in its order")
        self.finding_target_combo.activated.connect(self.go_to_finding_target)
        nav.addWidget(self.finding_target_combo, 1)
        self.finding_prev_btn = QPushButton('Previous')
        self.finding_prev_btn.clicked.connect(lambda: self._step_finding_target(-1))
        nav.addWidget(self.finding_prev_btn)
        self.finding_next_btn = QPushButton('Next')
        self.finding_next_btn.clicked.connect(lambda: self._step_finding_target(1))
        nav.addWidget(self.finding_next_btn)
        self.finding_clear_btn = QPushButton('Clear')
        self.finding_clear_btn.setToolTip("Stop marking this finding's cells")
        self.finding_clear_btn.clicked.connect(lambda: self.select_finding(None))
        nav.addWidget(self.finding_clear_btn)
        self.finding_nav = QWidget()
        self.finding_nav.setLayout(nav)
        nav.setContentsMargins(0, 0, 0, 0)
        self.finding_nav.setVisible(False)
        qc_layout.addWidget(self.finding_nav)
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

        self.justify_form = JustificationForm(height=150)       # what QC found, and why it is acceptable (#318)
        self.justify_form.changed.connect(self._update_decision_buttons)
        app_layout.addWidget(self.justify_form)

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

        # where the selected comment was made: its view and anchor as Core stored them (M0D.2, #135)
        nav_row = QHBoxLayout()
        self.comment_view_label = QLabel('')
        self.comment_view_label.setWordWrap(True)
        nav_row.addWidget(self.comment_view_label, 1)
        self.show_comment_btn = QPushButton('Show on view')
        self.show_comment_btn.setToolTip("Open the view this comment was made on and pin what it is about")
        self.show_comment_btn.clicked.connect(lambda: self.show_comment_on_view(self._selected_comment()))
        nav_row.addWidget(self.show_comment_btn)
        self.open_comment_rev_btn = QPushButton('Open its revision')
        self.open_comment_rev_btn.setToolTip('Load the revision this comment was made on and show it there')
        self.open_comment_rev_btn.clicked.connect(self.open_comment_revision)
        nav_row.addWidget(self.open_comment_rev_btn)
        self.show_comment_btn.setVisible(False)
        self.open_comment_rev_btn.setVisible(False)
        t_layout.addLayout(nav_row)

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
        self.stored_well = NativeWellQCView(self)
        self.stored_well.changed.connect(self._update_buttons)
        self.session_stack.addWidget(self.stored_well)
        self.stored_sim = NativeSimQCView(self)
        self.stored_sim.changed.connect(self._update_buttons)
        self.stored_sim.resinsight_run_requested.connect(lambda rid: self.resinsight_requested.emit('run', rid))
        self.session_stack.addWidget(self.stored_sim)
        # #219: the run's restart state, a tab beside its plots, following the run the view shows
        self.sim_state = NativeSimStateView(self)
        self.stored_sim.plot_tabs.addTab(self.sim_state, 'Restart state')
        self.stored_sim.changed.connect(self._follow_sim_run)
        self.sim_state.open_geo_cell.connect(self.open_geo_cell)
        self.stored_init = NativeInitQCView(self)
        self.stored_init.open_geo_cell.connect(self.open_geo_cell)
        self.stored_init.changed.connect(self._update_buttons)
        self.session_stack.addWidget(self.stored_init)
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
        self.stored_well.set_theme(self._theme)
        self.stored_sim.set_theme(self._theme)
        self.sim_state.set_theme(self._theme)
        self.stored_init.set_theme(self._theme)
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
            active = self._active_stored()
            label = (
                'Stored rock QA/QC' if active is self.stored_rock
                else 'Stored well QA/QC' if active is self.stored_well
                else 'Stored simulation QA/QC' if active is self.stored_sim
                else 'Stored initialization & FIP QA/QC' if active is self.stored_init
                else 'Stored fluid QA/QC'
            )
            self.context_label.setText((f'Study {self._study} · ' if self._study else '') +
                                       label + ' · read-only inspection')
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
            if view not in (self.stored_sim, self.stored_init):
                target = view.target
                kind = 'res' if view is self.stored_rock else 'well' if view is self.stored_well else 'fluid'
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

    def stored_decision_identity(self):
        """Read-only view identity, independent of the model combo and the previous review session."""
        if not self._active or not self._stored_visible:
            return None
        view = self._active_stored()
        if view is self.stored_fluid:
            kind = 'fluid'
        elif view is self.stored_init:
            kind = 'deck'
        else:
            return None
        identity = view.decision_identity()
        return (kind, *identity) if identity is not None else None

    def _emit_stored_rock(self):
        row = self.selected_model_version()
        if self._active and row is not None and row['kind'] == 'res':
            self.stored_rock_requested.emit(row['version_id'])

    def _emit_stored_well(self):
        row = self.selected_model_version()
        if self._active and row is not None and row['kind'] == 'well':
            self.stored_well_requested.emit(row['version_id'])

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

    def open_stored_well(self, connection: Connection, version_id: int):
        row = self.selected_model_version()
        if not self._active or row is None or row['kind'] != 'well' or row['version_id'] != version_id:
            return
        self._open_stored(self.stored_well, connection, version_id)

    def open_stored_sim(self, connection: Connection, run_id: int):
        if not self._active or type(run_id) is not int or run_id <= 0:
            return
        self._open_stored(self.stored_sim, connection, run_id)

    def _follow_sim_run(self):
        """The restart state tab reads the run the stored simulation view shows, and is cleared with it (#219)."""
        target = self.stored_sim.target
        if target == self.sim_state.target:
            return
        if target is not None:
            self._pending_cell = None                   # #222: a cell asked from another run is not shown
        if target is None:
            self.sim_state.invalidate()
        else:
            self.sim_state.load(*target)

    def open_stored_init(self, connection: Connection, deck_id: int):
        if not self._active or type(deck_id) is not int or deck_id <= 0:
            return
        self._open_stored(self.stored_init, connection, deck_id)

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
                                  'or load native fluid, rock, or well QA/QC.')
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

    _pending_comment: tuple | None = None       # (kind, version_id, comment id) to show once that revision loads
    _pending_cell: tuple | None = None          # ('geo', version_id, [I, J, K], where from) to pin once it loads (#222)

    def open_geo_cell(self, version_id: int, ijk: list, source: str):
        """The deck's geo version from a run's restart state cell (#222 D4): opened through the normal load path,
        then the layer map at the cell's layer with the cell pinned."""
        if not self._active:
            return
        if not self.select_model_version('geo', version_id):
            for view in (self.sim_state, self.stored_init.initial_state):
                view.show_link_notice(f"Geo version #{version_id} is not in Studio's model list; refresh the study "
                                      'first.')
            return
        self._pending_comment = None
        self._pending_cell = ('geo', int(version_id), [int(n) for n in ijk], source)
        self._emit_open_selected()

    def _show_pending_cell(self, ijk: list, source: str):
        i, j, k = ijk
        grid = (self._meta or {}).get('grid') or []
        if len(grid) >= 3 and not all(1 <= ijk[n] <= int(grid[n]) for n in range(3)):
            self.clear_anchor()
            self._notice(f"Cell ({i}, {j}, {k}) {source} is outside the grid of this revision "
                         f"({' x '.join(map(str, grid[:3]))}); not pinned.")
            return
        anchor, label = {'cell': [i, j, k]}, f'cell {i},{j},{k} {source}'
        kind = 'simulation run restart state' if source.startswith('from run') else 'initialization'

        def pin():
            self._set_anchor(anchor, label)
            self._pinned = {'label': label, 'anchor': anchor, 'figure': self.view_combo.currentText(),
                            'source': f'ARSNT {kind}, {source} (Core)'}
            self._show_cell_actions(anchor)                 # IJK only: the run's values are not the geo model's
        if 'layer_map' not in ((self._meta or {}).get('views') or []):
            pin()
            self._notice("This revision has no layer map; the cell is pinned on the view shown.")
            return
        self._building_controls = True
        self.view_combo.setCurrentText('layer_map')
        self._building_controls = False
        self._rebuild_view_controls()
        self._restore_controls(self._checked_selection({'fig': 'layer_map', 'layer': k}, self._meta or {}, False))
        self._fetch_and_render_view(after=pin)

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
        self._drop_core_reads()
        self._client = client
        self._version_id = version_id
        self.reload_session()

    def stop_workbench(self):
        self.sim_state.stop_reads()                         # #252 D1: no Core read outlives the window
        for tab in self.stored_init.core_tabs:
            tab.stop_reads()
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
        self._drop_core_reads()                             # #214 D2: their answers are for the session gone
        self._client = None
        self._version_id = None
        self._meta = None
        self._current_spec = None
        self._active_anchor = None
        self._pinned = None
        self._comments = []
        self._clear_dynamic_controls()
        self._rebuild_filter_controls({})
        self.view_combo.blockSignals(True)
        self.view_combo.clear()
        self.view_combo.blockSignals(False)
        self.canvas.clear('No QC visualization session active.')
        self.basis_label.setText('')
        self.picture_faults_label.setVisible(False)
        self._notice('')
        self.viz_stack.setCurrentWidget(self.canvas)
        self.spec_tree.clear()
        self._clear_table()
        self.findings_table.setRowCount(0)
        self.select_finding(None, redraw=False)
        self._core_figure = None
        self._render_stats('', None)
        self.qc_rollup.setText('')
        self.comments_table.setRowCount(0)
        self.thread_view.clear()
        self._describe_comment_view(None)
        self.decision_header.setText('No model loaded.')
        self._shown_decision = None
        self._shown_submission = (None, None)
        self._findings_error = ''
        self.justify_form.show_findings([])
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

    # ------------------------------------------------------------ Core reads off the GUI thread (#214)
    BUSY_TEXT = 'Asking ARSNT Core…'

    def _ask_core(self, key: str, fn, done, label: str = ''):
        """Run fn (a read from Core) on the workbench's own thread; done(result, error) on the GUI thread, unless a newer read of
        the same key, a reset or another client came first (D2): then its answer is dropped unshown."""
        self._core_gen += 1
        gen, client = self._core_gen, self._client
        job = _CoreCall(key, gen, fn)
        job.signals.finished.connect(self._core_answered, Qt.QueuedConnection)
        self._core_pending[key] = (gen, client, done, job, label)
        self._show_busy()
        self._core_pool.start(job)

    def _core_answered(self, key: str, gen: int, result, error):
        held = self._core_pending.get(key)
        if held is None or held[0] != gen:
            return                                         # a newer read, or dropped: never shown
        del self._core_pending[key]
        if held[1] is not self._client:
            self._show_busy()
            return
        try:
            held[2](result, error)
        finally:
            self._show_busy()

    def _drop_core_reads(self, *keys: str):
        """Forget pending reads (all, without keys): their answers are dropped when they come (D2)."""
        for k in keys or list(self._core_pending):
            self._core_pending.pop(k, None)
        self._show_busy()

    def core_busy(self) -> bool:
        """Whether a read from Core is pending."""
        return bool(self._core_pending)

    def wait_for_core(self, timeout_ms: int = 120000) -> bool:
        """Process events until no read from Core is pending (scripts and recorders); False on timeout."""
        from PySide6.QtCore import QCoreApplication, QDeadlineTimer, QEventLoop
        deadline = QDeadlineTimer(timeout_ms)
        while self._core_pending and not deadline.hasExpired():
            QCoreApplication.processEvents(QEventLoop.AllEvents, 20)
            self._core_pool.waitForDone(5)
        return not self._core_pending

    def _show_busy(self):
        """D3: the last picture greyed while a read is pending, and the view being fetched in the status bar."""
        pending = set(self._core_pending)
        self.canvas.set_busy(self.BUSY_TEXT if pending & {'session', 'view'} else '')
        if pending & {'session', 'view'}:
            label = (self._core_pending.get('view') or self._core_pending['session'])[4]
            self.status_message.emit(f'Asking ARSNT Core for {label}…' if label else 'Asking ARSNT Core…')

    # ------------------------------------------------------------ Core JSON sync
    def reload_session(self):
        """Core's metadata and comments for the version, read in the background (#214 D1); a view or click still
        pending is dropped, since it was asked of the revision as it was."""
        if self._client is None or self._version_id is None:
            return
        client, vid = self._client, self._version_id
        self._drop_core_reads('view', 'locate')
        self._ask_core('session', lambda: (client.meta(vid), client.comments(vid)),
                       lambda res, exc: self._session_answered(vid, res, exc), label='the version')

    def _session_answered(self, vid: int, res, exc):
        if vid != self._version_id:
            return
        if exc is not None:
            if not isinstance(exc, ReviewClientError):
                raise exc
            self.status_label.setText(f'Failed to read Core QC metadata: {exc}')
            self.status_message.emit(f'QC metadata load failed: {exc}')
            return
        meta, comments_payload = res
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
        if self._finding is not None:                 # the same finding, as this report records it, or none
            key = self._finding_key(self._finding)
            self.select_finding(next((f for f in meta.get('findings') or [] if self._finding_key(f) == key), None),
                                redraw=False)
        self._render_decision_panel(meta)
        self._render_comments(self._comments)

        views = meta.get('views') or []
        prev_view = self.view_combo.currentText()
        prev_spec = self._build_spec() if prev_view else None        # the controls the engineer set
        prev_ranges = self.canvas.view_ranges()
        prev_filter = self._filter_spec()                              # #157: the filter the engineer set
        self._rebuild_filter_controls(meta)
        carried = False
        if prev_spec is None and self._carry and (self._carry['kind'], self._carry['model_name']) == (kind, mname):
            prev_view, prev_spec, carried = self._carry['spec']['fig'], dict(self._carry['spec']), True
            prev_spec['version_id'] = self._version_id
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
                prev_spec = self._checked_selection(prev_spec, meta, carried)
                self._restore_controls(prev_spec)
            if not (same_view and prev_spec.get('fig') in self._filter_views()):
                kept, notes = self._checked_filter(prev_filter, meta, 'this revision')   # #157: on a view without one
                self._set_filter(kept)
                if notes:                                  # after the view's own notice, which it would clear
                    note = 'Previous cell filter not kept: ' + '; '.join(notes) + '.'
                    self._notice(' '.join(t for t in (self.selection_notice.text(), note) if t))
            keep = same_view and not carried and self._build_spec() == prev_spec
            self._update_buttons()                          # now, whatever becomes of the view asked for
            self._update_decision_buttons()
            self._fetch_and_render_view(after=lambda: self._after_session_view(kind, keep, prev_ranges))
        else:
            self._clear_dynamic_controls()
            self._render_spec_tree(meta)
            self.viz_stack.setCurrentWidget(self.spec_tree)
            self._after_session_view(kind, False, None)

    def _after_session_view(self, kind: str, keep_ranges: bool, prev_ranges):
        """What follows a revision's first view: the zoom kept, and a comment asked for shown."""
        if keep_ranges:
            self.canvas.restore_ranges(prev_ranges)                     # the zoom and pan, kept (#32)
        pending, self._pending_comment = self._pending_comment, None
        if pending is not None and pending[:2] == (kind, self._version_id):
            c = self._comment_by_id(pending[2])
            if c is not None:
                self.select_comment(c['id'])
                self.show_comment_on_view(c)
            else:
                self._notice(f'Comment #{pending[2]} is not listed for this revision.')
        cell, self._pending_cell = self._pending_cell, None
        if cell is not None and cell[:2] == (kind, self._version_id):
            self._show_pending_cell(cell[2], cell[3])

        self._update_buttons()
        self._update_decision_buttons()

    def _restore_controls(self, spec: dict):
        self._building_controls = True
        through = self._arg_widgets.get('through')
        section = isinstance(through, QComboBox)
        if section and spec.get('fig') == 'profile':      # #151: Core's echo of a well carries its column too
            mode = 'well' if spec.get('well') else 'cell' if spec.get('column') else None
            if mode is not None and through.findData(mode) >= 0:
                through.setCurrentIndex(through.findData(mode))
            if spec.get('column'):
                self._arg_widgets['cell_i'].setValue(int(spec['column'][0]))
                self._arg_widgets['cell_j'].setValue(int(spec['column'][1]))
            w_box = self._arg_widgets.get('well')
            if spec.get('well') and isinstance(w_box, QComboBox) and w_box.findText(str(spec['well'])) >= 0:
                w_box.setCurrentIndex(w_box.findText(str(spec['well'])))
            self._sync_section_mode()
        elif section:
            mode = 'cell' if spec.get('cell') else 'well' if spec.get('well') else None
            if mode is not None and through.findData(mode) >= 0:
                through.setCurrentIndex(through.findData(mode))
            if spec.get('cell'):
                self._arg_widgets['cell_i'].setValue(int(spec['cell'][0]))
                self._arg_widgets['cell_j'].setValue(int(spec['cell'][1]))
            self._sync_section_mode()
        for name, widget in self._arg_widgets.items():
            if name not in spec or (section and name in SECTION_CONTROLS):
                continue
            value = spec[name]
            if isinstance(widget, QComboBox):
                index = widget.findData(value)
                widget.setCurrentIndex(index if index >= 0 else max(0, widget.findText(str(value))))
            elif isinstance(widget, QSpinBox):
                widget.setValue(int(value))
            elif isinstance(widget, QCheckBox):
                widget.setChecked(bool(value))
        if spec.get('fig') == 'cells':                    # #162: the page, its size and the cell gone to
            self.cells_limit.setValue(int(spec.get('limit') or self.CELLS_DEFAULT_LIMIT))
            self._cells_goto = [int(c) for c in spec['cell']] if spec.get('cell') else None
            self._cells_offset = int(spec.get('offset') or 0)
            for spin, c in zip((self.cells_go_i, self.cells_go_j, self.cells_go_k), self._cells_goto or []):
                spin.setValue(c)
        self._building_controls = False
        if spec.get('fig') in self._filter_views():      # #157: the view's own filter, or none
            self._set_filter(spec.get('filter') or {})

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
                w.hide()                    # gone now, not when the deferred delete runs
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
            geometry = [str(k) for k in self._meta.get('geometry_keywords') or []] if fig == 'layer_map' else []
            if fig in ('layer_map', 'section', 'diff_map', 'profile') and (keywords or geometry):
                self.dynamic_controls.addWidget(QLabel('Property:'))
                kw_box = QComboBox()
                kw_box.addItems([str(k) for k in keywords])
                if geometry:                              # #146: Core's geometry quantities, on layer maps only
                    kw_box.insertSeparator(kw_box.count())
                    for g in geometry:
                        kw_box.addItem(self.GEOMETRY_LABELS.get(g, g), g)
                    kw_box.setToolTip('Cell properties, then geometry quantities Core computes for this grid')
                kw_box.currentIndexChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(kw_box)
                self._arg_widgets['kw'] = kw_box
            dist = self._meta.get('distributions') if isinstance(self._meta.get('distributions'), dict) else None
            if fig in ('distributions', 'poroperm') and dist is not None:
                self._add_distribution_controls(fig, keywords, dist)
            vol = self._meta.get('volumes') if isinstance(self._meta.get('volumes'), dict) else None
            if fig == 'volumes' and vol is not None:
                self._add_volume_controls(vol)
            gq = self._meta.get('grid_quality') if isinstance(self._meta.get('grid_quality'), dict) else None
            if fig == 'grid_quality' and gq is not None:
                self._add_grid_quality_controls(gq)
            if fig in ('layer_map', 'diff_map') and len(grid) >= 3:
                self.dynamic_controls.addWidget(QLabel('Layer:'))
                spin = QSpinBox()
                spin.setRange(1, max(1, int(grid[2])))
                spin.setValue(1)
                spin.valueChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(spin)
                self._arg_widgets['layer'] = spin
            axes = [str(a) for a in self._meta.get('layer_map_axes') or []]
            if fig == 'layer_map' and 'map' in axes:      # #208 D1: only where Core offers map coordinates
                self.dynamic_controls.addWidget(QLabel('Axes:'))
                a_box = QComboBox()
                for value, label in self.AXES_LABELS.items():
                    if value in axes:
                        a_box.addItem(label, value)
                a_box.setToolTip("Cell indices (i, j), or map x, y: each cell's top face as Core draws it")
                a_box.currentIndexChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(a_box)
                self._arg_widgets['axes'] = a_box
            if fig == 'section':
                self._add_section_controls(grid, wells)
            if fig == 'profile':                          # #151: down a well's column or a column (I, J)
                self._add_section_controls(grid, wells, along=False)
            if fig == 'well' and wells:
                self.dynamic_controls.addWidget(QLabel('Well:'))
                w_box = QComboBox()
                w_box.addItems([str(w) for w in wells])
                w_box.currentIndexChanged.connect(self._on_control_changed)
                self.dynamic_controls.addWidget(w_box)
                self._arg_widgets['well'] = w_box
            if fig in ('layer_map', 'section', 'profile'):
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
        if fig == 'revision_compare':                     # #179: against another version of this model
            others = [v for v in (self._meta.get('versions') or []) if v.get('version_id') != self._version_id]
            self.dynamic_controls.addWidget(QLabel('Compare with:'))
            b_box = QComboBox()
            for v in others:
                b_box.addItem(f"v{v['version']}", v['version_id'])
            b_box.setEnabled(bool(others))
            b_box.setToolTip('Another version of this model: Core compares the cells one for one' if others
                             else self.NO_OTHER_VERSION)
            b_box.currentIndexChanged.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(b_box)
            self._arg_widgets['base_version_id'] = b_box
        if fig == 'property_stats':                       # #187 D1: by a region keyword, and the weight
            self._add_property_stats_controls()
        if fig == 'cells':                                # #162: a new cell table starts at its first page
            self._cells_offset, self._cells_goto = 0, None
            for spin, n in zip((self.cells_go_i, self.cells_go_j, self.cells_go_k), (self._meta.get('grid') or [])[:3]):
                spin.setRange(1, max(1, int(n)))
        self._building_controls = False
        self._sync_filter_state()

    def _build_spec(self) -> dict:
        spec: dict = {'fig': self.view_combo.currentText(), 'version_id': self._version_id}
        section = isinstance(self._arg_widgets.get('through'), QComboBox)
        for name, widget in self._arg_widgets.items():
            if section and name in SECTION_CONTROLS:
                continue
            if isinstance(widget, QComboBox):
                data = widget.currentData()
                spec[name] = data if data is not None else widget.currentText()
            elif isinstance(widget, QSpinBox):
                spec[name] = widget.value()
            elif isinstance(widget, QCheckBox):
                spec[name] = widget.isChecked()
        through = self._arg_widgets.get('through')
        if isinstance(through, QComboBox):          # a section through a cell, or through a well's column
            spec.pop('well', None)
            if through.currentData() == 'cell':
                spec['column' if spec['fig'] == 'profile' else 'cell'] = [self._arg_widgets['cell_i'].value(),
                                                                          self._arg_widgets['cell_j'].value()]
            else:
                spec['well'] = self._arg_widgets['well'].currentText()
        if 'color_by' in spec and not spec['color_by']:          # "None": Core's uncoloured crossplot
            spec.pop('color_by')
        if spec.get('fig') == 'volumes' and not spec.get('base_version_id'):   # "None": no comparison
            spec.pop('base_version_id', None)
        if spec.get('fig') == 'property_stats' and not spec.get('by'):         # #187: "None", the whole version
            spec.pop('by', None)
        if spec.get('axes') == 'index':                   # #208: Core's default, which it doesn't echo
            spec.pop('axes')
        if spec['fig'] == 'cells':                        # #162: Core's page, or the page holding a cell
            spec['limit'] = self.cells_limit.value()
            if self._cells_goto:
                spec['cell'] = list(self._cells_goto)
            else:
                spec['offset'] = self._cells_offset
        if spec['fig'] in self._filter_views() and self._filter_spec():     # #157: only where Core takes one
            spec['filter'] = self._filter_spec()
        return spec

    # ------------------------------------------------------------ geo distributions (M0D.4, #141)
    WEIGHT_LABELS = {'cells': 'By cell', 'pore_volume': 'Pore volume'}

    def _add_distribution_controls(self, fig: str, keywords: list, dist: dict):
        """The choices Core lists for these views (meta.distributions), nothing else: a weight or region keyword this
        model lacks is never offered."""
        if fig == 'distributions':
            self.dynamic_controls.addWidget(QLabel('Property:'))
            kw_box = QComboBox()
            kw_box.addItems([str(k) for k in keywords])
            if 'PORO' in keywords:
                kw_box.setCurrentText('PORO')                 # Core's default
            kw_box.currentIndexChanged.connect(self._on_distribution_kw_changed)
            self.dynamic_controls.addWidget(kw_box)
            self._arg_widgets['kw'] = kw_box
            self.dynamic_controls.addWidget(QLabel('Weight:'))
            weight = QComboBox()
            for w in dist.get('weights') or ['cells']:
                weight.addItem(self.WEIGHT_LABELS.get(str(w), str(w)), str(w))
            weight.setToolTip('Weights Core offers for this model; pore volume needs cell geometry')
            weight.currentIndexChanged.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(weight)
            self._arg_widgets['weight'] = weight
            log = QCheckBox('Log')
            log.setChecked(kw_box.currentText() in (dist.get('log_keywords') or []))
            log.toggled.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(log)
            self._arg_widgets['log'] = log
        else:
            self.dynamic_controls.addWidget(QLabel('Colour by:'))
            color = QComboBox()
            color.addItem('None', '')
            for k in dist.get('color_by') or []:
                color.addItem(str(k), str(k))
            color.setEnabled(bool(dist.get('color_by')))
            color.setToolTip('Region keywords Core offers for this model' if dist.get('color_by')
                             else 'This model has no region keyword to colour by')
            color.currentIndexChanged.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(color)
            self._arg_widgets['color_by'] = color

    def _on_distribution_kw_changed(self):
        """A new property takes Core's log default for it (permeabilities on a log axis)."""
        log = self._arg_widgets.get('log')
        dist = (self._meta or {}).get('distributions') or {}
        if isinstance(log, QCheckBox) and not self._building_controls:
            log.blockSignals(True)
            log.setChecked(self._arg_widgets['kw'].currentText() in (dist.get('log_keywords') or []))
            log.blockSignals(False)
        self._on_control_changed()

    # ------------------------------------------------------------ geo volumes (M0D.5, #143)
    def _add_volume_controls(self, vol: dict):
        """The groupings Core lists for this model (meta.volumes.by) and the model's other versions to compare with,
        nothing else."""
        self.dynamic_controls.addWidget(QLabel('Group by:'))
        by = QComboBox()
        for b in vol.get('by') or []:
            by.addItem(str(b), str(b))
        by.setToolTip('Groupings Core offers for this model: layers, zones (built models) or a region keyword')
        by.currentIndexChanged.connect(self._on_control_changed)
        self.dynamic_controls.addWidget(by)
        self._arg_widgets['by'] = by
        others = [v for v in (self._meta.get('versions') or []) if v.get('version_id') != self._version_id]
        self.dynamic_controls.addWidget(QLabel('Compare with:'))
        base = QComboBox()
        base.addItem('None', 0)
        for v in others:
            base.addItem(f"v{v['version']}", v['version_id'])
        base.setEnabled(bool(others))
        base.setToolTip('Another version of this model: Core matches the groups by name' if others
                        else 'This model has no other version')
        base.currentIndexChanged.connect(self._on_control_changed)
        self.dynamic_controls.addWidget(base)
        self._arg_widgets['base_version_id'] = base

    # ------------------------------------------------------------ geo grid quality (M0D.6, #146)
    GEOMETRY_LABELS = {'DZ': 'DZ (thickness)', 'DEPTH': 'Depth (cell centre)', 'BULK_VOLUME': 'Bulk volume',
                       'ACTIVE': 'Active cells'}

    def _add_grid_quality_controls(self, gq: dict):
        """The metrics Core lists for this grid (meta.grid_quality), with Core's labels and units, nothing else."""
        self.dynamic_controls.addWidget(QLabel('Metric:'))
        box = QComboBox()
        labels = gq.get('labels') if isinstance(gq.get('labels'), dict) else {}
        units = gq.get('units') if isinstance(gq.get('units'), dict) else {}
        for m in gq.get('metrics') or []:
            text = str(labels.get(m) or m)
            box.addItem(text + (f' ({units[m]})' if units.get(m) else ''), str(m))
        if box.findData('bulk_volume') >= 0:
            box.setCurrentIndex(box.findData('bulk_volume'))          # Core's default
        box.setToolTip('Cell geometry quantities Core computes for this grid; ratios have no unit')
        box.currentIndexChanged.connect(self._on_control_changed)
        self.dynamic_controls.addWidget(box)
        self._arg_widgets['metric'] = box

    def _render_grid_quality(self, stats: dict):
        """Core's statistics for the metric, then its geometry flags; a flag listing cells can be selected to step
        through them (#140's navigator, headed as a geometry flag, never as a QC finding)."""
        fmt = self._fmt_core
        self.stats_table.setColumnCount(2)
        self.stats_table.setHeaderLabels(['Grid quality (Core)', 'Value'])
        st = stats.get('stats') if isinstance(stats.get('stats'), dict) else {}
        unit = stats.get('unit')
        ratio = str(stats.get('metric') or '').startswith('aspect')
        title = str(stats.get('label') or stats.get('metric') or self.NOT_GIVEN)
        QTreeWidgetItem(self.stats_table, [title, f'unit {unit}' if unit else
                                           ('no unit (a ratio)' if ratio else f'unit {self.NOT_GIVEN}')])
        rows = [('Active cells with a value', 'count'), ('Inactive cells', 'inactive')]
        rows.append(('Active cells with no defined ratio', 'undefined') if 'undefined' in st or ratio
                    else ('Active cells missing a value', 'missing'))
        rows += [('Min', 'min'), ('Max', 'max'), ('Mean', 'mean'), ('Std', 'std'), ('Median', 'median'),
                 ('P10', 'P10'), ('P50', 'P50'), ('P90', 'P90'), ('Percentiles', 'percentiles')]
        for label, key in rows:
            QTreeWidgetItem(self.stats_table, [f'  {label}', fmt(st.get(key))])
        flags = [f for f in stats.get('flags') or [] if isinstance(f, dict)]
        QTreeWidgetItem(self.stats_table, ['Geometry flags (Core)', 'Cells'])
        if not any(isinstance(f.get('count'), int) and f['count'] > 0 for f in flags):
            QTreeWidgetItem(self.stats_table, ['  no geometry flag', ''])
        for f in flags:
            label = str(f.get('label') or f.get('flag') or self.NOT_GIVEN)
            info = ' (information)' if f.get('information') else ''
            it = QTreeWidgetItem(self.stats_table, [f'  {label}{info}', fmt(f.get('count'))])
            it.setToolTip(0, label)
            cells = f.get('cells') if isinstance(f.get('cells'), dict) else None
            if cells and cells.get('ijk'):
                it.setData(0, Qt.UserRole, f)
                it.setToolTip(0, f'{label}\nSelect to step through its cells')
            else:
                it.setFlags(it.flags() & ~Qt.ItemIsSelectable)

    @staticmethod
    def geometry_flag_finding(flag: dict) -> dict:
        """A geometry flag in the shape #140's navigator reads (affects.cells), marked as a flag, not a finding."""
        label = str(flag.get('label') or flag.get('flag') or '')
        return {'area': 'Geometry flag', 'check': label, 'status': 'information' if flag.get('information') else '',
                'affects': {'cells': flag.get('cells')}, 'geometry_flag': str(flag.get('flag') or '')}

    def _on_stats_item_clicked(self, item, _col: int):
        flag = item.data(0, Qt.UserRole)
        if isinstance(flag, dict) and flag.get('profile_cell'):        # a profile layer row (#151)
            self._pin_profile_cell(flag['profile_cell'], flag.get('kw'))
        elif isinstance(flag, dict):
            self.select_finding(self.geometry_flag_finding(flag), redraw=False)

    # ------------------------------------------------------------ geo vertical profiles (M0D.7, #151)
    PROFILE_STATES = {'value': 'value', 'inactive': 'inactive (ACTNUM 0)', 'missing': 'active, no value',
                      'left_out': 'left out by the cell filter'}            # #171: Core's #520 state

    def _render_profile(self, stats: dict):
        """Core's per-layer rows down the column, then its counts, depth basis, QC-limit layers and transitions. A
        layer row can be selected to pin its cell (as a click on its step does)."""
        fmt = self._fmt_core
        unit = stats.get('unit')
        u = f' ({unit})' if unit else ' (unit not given by Core)'
        heads = ['Layer', f'Top{u}', f'Base{u}', f'Thickness{u}', 'State', 'Pinched', str(stats.get('kw') or 'Value')]
        self.stats_table.setColumnCount(len(heads))
        self.stats_table.setHeaderLabels(heads)
        col = stats.get('column') if isinstance(stats.get('column'), list) and len(stats['column']) == 2 else None
        grey = self.palette().color(self.palette().ColorRole.PlaceholderText)
        for r in stats.get('rows') or []:
            if not isinstance(r, dict):
                continue
            state = str(r.get('state') or '')
            value = '—' if state == 'inactive' else fmt(r.get('value')) if state == 'value' else \
                (fmt(r.get('value')) if r.get('value') is not None else 'no value') if state == 'left_out' \
                else 'no value'
            it = QTreeWidgetItem(self.stats_table, [fmt(r.get('layer')), fmt(r.get('top')), fmt(r.get('base')),
                                                    fmt(r.get('thickness')), self.PROFILE_STATES.get(state, state),
                                                    'yes' if r.get('pinched') else '', value])
            if state != 'value':
                for c in range(len(heads)):
                    it.setForeground(c, grey)
            if col and isinstance(r.get('layer'), int):
                it.setData(0, Qt.UserRole, {'profile_cell': [int(col[0]), int(col[1]), r['layer']],
                                            'kw': stats.get('kw')})
                it.setToolTip(0, 'Select to pin this cell')

        def info(text):
            it = QTreeWidgetItem(self.stats_table, [text])
            it.setFirstColumnSpanned(True)

        c = stats.get('counts') if isinstance(stats.get('counts'), dict) else {}
        info(f"Cells with a value: {fmt(c.get('active_with_value'))} · inactive: {fmt(c.get('inactive'))} · "
             f"active without a value: {fmt(c.get('missing'))} · pinched: {fmt(c.get('pinched'))}"
             + (f" · left out by the filter: {fmt(c.get('left_out'))}" if 'left_out' in c else ''))
        info(f"Depth: {stats.get('depth_basis') or self.NOT_GIVEN}")
        for lim in stats.get('outside_qc_limits') or []:
            layers = ', '.join(str(k) for k in lim.get('layers') or []) or 'none'
            info(f"Outside QC limit {lim.get('limit', '')}: layers {layers}")
        for t in stats.get('transitions') or []:
            a, b = (t.get('between') or [None, None])[:2]
            change = fmt(t.get('change')) if t.get('change') is not None else (t.get('why') or self.NOT_GIVEN)
            info(f'Layer {a} to {b} at {fmt(t.get("depth"))}: {change}')

    def _pin_profile_cell(self, cell: list, kw):
        i, j, k = cell
        anchor = {'cell': [i, j, k], **({'kw': kw} if kw else {})}
        label = f'cell {i},{j},{k}' + (f' {kw}' if kw else '')
        self._set_anchor(anchor, label)
        self._pinned = {'label': label, 'anchor': anchor, 'figure': 'profile',
                        'source': 'ARSNT review workbench (Core profile row)'}
        self._show_cell_actions(anchor)                     # IJK only: the row shows Core's value

    def open_profile_through_anchor(self):
        """Core's profile down the pinned cell's column, with the pinned keyword where the revision has it."""
        cell = (self._active_anchor or {}).get('cell')
        if self._client is None or not cell or self.view_combo.findText('profile') < 0:
            return
        kw = self._active_anchor.get('kw')
        self._building_controls = True
        self.view_combo.setCurrentText('profile')
        self._building_controls = False
        self._rebuild_view_controls()
        spec = {'fig': 'profile', 'column': [int(cell[0]), int(cell[1])], **({'kw': kw} if kw else {})}
        self._restore_controls(self._checked_selection(spec, self._meta or {}, False))
        self._fetch_and_render_view()

    VOLUME_COLUMNS = (('active_cells', 'Active cells', None), ('bulk', 'Bulk', 'bulk'), ('net', 'Net rock', 'net'),
                      ('pore', 'Pore', 'pore'))

    def _render_volumes(self, stats: dict):
        """Core's volume table (#504) as Core gives it: units in the headers, Core's totals, convention and notes."""
        fmt = self._fmt_core
        units = stats.get('units') if isinstance(stats.get('units'), dict) else {}
        heads = [f"Group by {stats.get('by') or self.NOT_GIVEN}"]
        compare = isinstance(stats.get('compare'), list)
        if compare:
            heads.append('Version')
        for key, label, unit in self.VOLUME_COLUMNS:
            heads.append(f"{label} ({units.get(unit) or 'unit ' + self.NOT_GIVEN})" if unit else label)
        if not compare:
            heads += ['Missing PORO', 'Missing NTG', 'Mean PORO (by cell)', 'Mean NTG (by cell)']
        self.stats_table.setColumnCount(len(heads))
        self.stats_table.setHeaderLabels(heads)

        def row(cells):
            return QTreeWidgetItem(self.stats_table, [str(c) for c in cells])

        def info(text):
            it = row([text])
            it.setFirstColumnSpanned(True)

        extra = ('missing_poro', 'missing_ntg', 'mean_poro_by_cell', 'mean_ntg_by_cell')
        if compare:
            names = {'this': 'this version', 'base': f"base v{self._version_label(stats)}", 'difference': 'difference'}
            absent = {'this': 'not in this version', 'base': 'not in the base version',
                      'difference': 'not in both versions'}
            for r in stats['compare']:
                only = r.get('in') if r.get('in') in ('this', 'base') else None    # Core: a group in one version
                for side in ('this', 'base', 'difference'):
                    if only and side != only:
                        vals = [absent[side]] * len(self.VOLUME_COLUMNS)
                    else:
                        vals = [fmt((r.get(k) or {}).get(side) if isinstance(r.get(k), dict) else None)
                                for k, _l, _u in self.VOLUME_COLUMNS]
                    row([r.get('group', self.NOT_GIVEN), names[side], *vals])
        else:
            for r in stats.get('rows') or []:
                row([r.get('group', self.NOT_GIVEN), *[fmt(r.get(k)) for k, _l, _u in self.VOLUME_COLUMNS],
                     *[fmt(r.get(k)) if k in r else '—' for k in extra]])
            t = stats.get('totals') if isinstance(stats.get('totals'), dict) else {}
            tot = row(['Total', *[fmt(t.get(k)) for k, _l, _u in self.VOLUME_COLUMNS],
                       *[fmt(t.get(k)) if k in t else '—' for k in extra]])
            font = tot.font(0)
            font.setBold(True)
            for c in range(len(heads)):
                tot.setFont(c, font)
        cells = stats.get('cells') if isinstance(stats.get('cells'), dict) else {}
        info(f"Inactive cells: {fmt(cells.get('inactive'))} · active cells without a geometry: "
             f"{fmt(cells.get('no_geometry'))}")
        info(f"Convention: {fmt(stats.get('convention'))}")
        for n in stats.get('notes') or []:
            info(f'Note: {n}')

    def _version_label(self, stats: dict) -> str:
        base_id = (self._current_spec or {}).get('base_version_id')
        v = next((v for v in (self._meta or {}).get('versions') or [] if v.get('version_id') == base_id), None)
        return str(v['version']) if v else str(base_id)

    def _fmt_core(self, v):
        """A value as Core sent it, formatted, never computed: a missing one says so."""
        if v is None:
            return self.NOT_GIVEN
        if isinstance(v, bool):
            return 'yes' if v else 'no'
        if isinstance(v, int):
            return f'{v:,}'
        if isinstance(v, float):
            return f'{v:,.6g}' if abs(v) < 1e6 else f'{v:,.0f}'
        return str(v)

    NOT_GIVEN = 'not given by Core'

    PICTURE_VIEWS = ('layer_map', 'section', 'profile')

    def _render_picture_filter(self, fig: str, stats):
        """Core's line on what the cell filter left in a map, section or profile (#171, agugun/arsnt#520): the
        title's text, readable without zooming; bold when no active cell passes."""
        if fig == 'diff_map':
            self._render_diff_line(stats)
            return
        f = stats.get('filter') if isinstance(stats, dict) else None
        if fig not in self.PICTURE_VIEWS or not isinstance(f, dict):
            self.picture_filter_label.setVisible(False)
            return
        text = f"Cell filter: {f.get('text') or self.NOT_GIVEN}"
        if f.get('not_filtered'):
            text += f" · Not filtered: {f['not_filtered']}"
        self.picture_filter_label.setText(text)
        self.picture_filter_label.setToolTip('')
        font = self.picture_filter_label.font()
        font.setBold(bool(f.get('empty')))
        self.picture_filter_label.setFont(font)
        self.picture_filter_label.setVisible(True)

    def _render_diff_line(self, stats):
        """Core's diff map numbers above the canvas (#179 D3, agugun/arsnt#524), with Core's rule as the tooltip;
        hidden when this Core sends none."""
        ch = stats.get('changed') if isinstance(stats, dict) else None
        if not isinstance(ch, dict):
            self.picture_filter_label.setVisible(False)
            return
        fmt = self._fmt_core
        of = ch.get('of') or 'cells'
        where = 'cells active in both versions' if of == 'cells' else 'columns with an active cell in the zone in ' \
            'both versions'
        parts = [f"Changed: {fmt(ch.get('count'))} of {fmt(ch.get('compared'))} {where}"]
        ac = stats.get('activity_changed') if isinstance(stats.get('activity_changed'), dict) else None
        if ac is not None:
            parts.append(f"active in one version only: {fmt(ac.get('count'))}")
        rg = stats.get('range') if isinstance(stats.get('range'), dict) else None
        parts.append(f"Δ min {fmt(rg.get('min'))}, mean {fmt(rg.get('mean'))}, max {fmt(rg.get('max'))}" if rg
                     else 'Δ: no cell compared')
        self.picture_filter_label.setText(' · '.join(parts))
        b = stats.get('basis') if isinstance(stats.get('basis'), dict) else {}
        self.picture_filter_label.setToolTip('\n'.join(f'{k}: {v}' for k, v in b.items()) or self.NOT_GIVEN)
        font = self.picture_filter_label.font()
        font.setBold(False)
        self.picture_filter_label.setFont(font)
        self.picture_filter_label.setVisible(True)

    def _render_stats(self, fig: str, stats):
        """Core's statistics for this view, row by row; a key Core didn't send says so, never a number of Studio's.
        With a cell filter, Core's own line on what it left comes first (#157)."""
        if not fig:                                       # a refused view, a mismatch or a table: no filter line
            self.picture_filter_label.setVisible(False)
            self.picture_faults_label.setVisible(False)
        self._render_stats_body(fig, stats)
        f = stats.get('filter') if isinstance(stats, dict) else None
        if not isinstance(f, dict) or not self.stats_table.isVisibleTo(self):
            return
        rows = [f"Cell filter: {f.get('text') or self.NOT_GIVEN}"]
        if f.get('not_filtered'):
            rows.append(f"Not filtered: {f['not_filtered']}")
        for n, text in enumerate(rows):
            item = QTreeWidgetItem([text])
            self.stats_table.insertTopLevelItem(n, item)
            item.setFirstColumnSpanned(True)
            if f.get('empty'):                            # no active cell passes: said, not hidden
                font = item.font(0)
                font.setBold(True)
                item.setFont(0, font)

    # ------------------------------------------------------------ the cell filter (M0D.8, #157)
    def _make_filter_group(self) -> QGroupBox:
        """One cell filter for the statistics views Core lists in meta.filter (D1): layers, zone, region IDs."""
        g = QGroupBox('Cell filter')
        g.setAccessibleName('Cell filter')
        row = QHBoxLayout(g)
        row.setContentsMargins(8, 2, 8, 2)
        row.setSpacing(6)
        self.filter_layers_chk = QCheckBox('Layers')
        self.filter_layers_chk.setToolTip('Only the layers from first to last (1-based, inclusive)')
        self.filter_first = QSpinBox()
        self.filter_last = QSpinBox()
        self.filter_zone_label = QLabel('Zone:')
        self.filter_zone = QComboBox()
        self.filter_region_label = QLabel('Region:')
        self.filter_region_kw = QComboBox()
        self.filter_region_ids = QListWidget()
        self.filter_region_ids.setFlow(QListView.LeftToRight)
        self.filter_region_ids.setWrapping(False)
        self.filter_region_ids.setMaximumHeight(30)
        self.filter_region_ids.setMinimumWidth(120)
        self.filter_region_ids.setToolTip("The IDs to keep: Core's IDs for this region keyword")
        self.filter_clear_btn = QPushButton('Clear filter')
        self.filter_note = QLabel('')
        self.filter_note.setObjectName('sectionHint')
        for w in (self.filter_layers_chk, self.filter_first, QLabel('to'), self.filter_last, self.filter_zone_label,
                  self.filter_zone, self.filter_region_label, self.filter_region_kw, self.filter_region_ids,
                  self.filter_clear_btn, self.filter_note):
            row.addWidget(w)
        row.addStretch()
        self.filter_layers_chk.stateChanged.connect(self._on_filter_changed)
        self.filter_first.valueChanged.connect(self._on_filter_first_changed)
        self.filter_last.valueChanged.connect(self._on_filter_changed)
        self.filter_zone.currentIndexChanged.connect(self._on_filter_changed)
        self.filter_region_kw.currentIndexChanged.connect(self._on_filter_region_changed)
        self.filter_region_ids.itemChanged.connect(self._on_filter_changed)
        self.filter_clear_btn.clicked.connect(self.clear_filter)
        self.filter_group = g
        g.setVisible(False)
        return g

    def _filter_meta(self, meta: dict | None = None) -> dict | None:
        f = ((self._meta if meta is None else meta) or {}).get('filter')
        return f if isinstance(f, dict) else None

    def _filter_views(self) -> list[str]:
        return [str(v) for v in (self._filter_meta() or {}).get('views') or []]

    def _rebuild_filter_controls(self, meta: dict):
        """The filter's choices from this Core's meta.filter (D2), nothing set; hidden without one (an older Core)."""
        fm = self._filter_meta(meta)
        self._building_filter = True
        nz = max(1, int((fm or {}).get('layers') or 1))
        self.filter_layers_chk.setChecked(False)
        for spin in (self.filter_first, self.filter_last):
            spin.setRange(1, nz)
            spin.setToolTip(f'1-based, 1..{nz}')
        self.filter_first.setValue(1)
        self.filter_last.setValue(nz)
        zones = [str(z) for z in (fm or {}).get('zones') or []]
        self.filter_zone.clear()
        self.filter_zone.addItem('any', None)
        for z in zones:
            self.filter_zone.addItem(z, z)
        regions = (fm or {}).get('region_ids') if isinstance((fm or {}).get('region_ids'), dict) else {}
        self.filter_region_kw.clear()
        self.filter_region_kw.addItem('any', None)
        for kw in regions:
            self.filter_region_kw.addItem(str(kw), str(kw))
        self.filter_region_ids.clear()
        for w in (self.filter_zone_label, self.filter_zone):
            w.setVisible(bool(zones))
        for w in (self.filter_region_label, self.filter_region_kw, self.filter_region_ids):
            w.setVisible(bool(regions))
        self._building_filter = False
        self.filter_group.setVisible(bool(fm and fm.get('views')))
        self._sync_filter_state()

    def _fill_region_ids(self, kw: str | None, checked=()):
        regions = (self._filter_meta() or {}).get('region_ids') or {}
        self.filter_region_ids.clear()
        for v in (regions.get(kw) or []) if kw else []:
            it = QListWidgetItem(f'{v:g}' if isinstance(v, float) else str(v))
            it.setData(Qt.UserRole, v)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if v in checked else Qt.Unchecked)
            self.filter_region_ids.addItem(it)

    def _checked_ids(self) -> list:
        return [self.filter_region_ids.item(n).data(Qt.UserRole) for n in range(self.filter_region_ids.count())
                if self.filter_region_ids.item(n).checkState() == Qt.Checked]

    def _filter_spec(self) -> dict:
        """The filter as Core takes it: only the fields set; {} for none. Nothing is filtered on Studio's side."""
        if not hasattr(self, 'filter_group') or self.filter_group.isHidden():   # no filter from this Core
            return {}
        f: dict = {}
        if self.filter_layers_chk.isChecked():
            f['layers'] = [self.filter_first.value(), self.filter_last.value()]
        if self.filter_zone.currentData() is not None:
            f['zone'] = self.filter_zone.currentData()
        ids = self._checked_ids()
        if self.filter_region_kw.currentData() is not None and ids:
            f['region'] = {'kw': self.filter_region_kw.currentData(), 'ids': ids}
        return f

    def _set_filter(self, f: dict):
        """Set the controls to a (checked) filter: a comment's, Core's echo, or the one carried to a revision."""
        f = f or {}
        self._building_filter = True
        ly = f.get('layers')
        self.filter_layers_chk.setChecked(bool(ly))
        if ly:
            self.filter_first.setValue(int(ly[0]))
            self.filter_last.setMinimum(int(ly[0]))
            self.filter_last.setValue(int(ly[1]))
        else:
            self.filter_first.setValue(1)
            self.filter_last.setMinimum(1)
            self.filter_last.setValue(self.filter_last.maximum())
        z = self.filter_zone.findData(f.get('zone')) if f.get('zone') is not None else 0
        self.filter_zone.setCurrentIndex(max(0, z))
        r = f.get('region') or {}
        k = self.filter_region_kw.findData(r.get('kw')) if r.get('kw') else 0
        self.filter_region_kw.setCurrentIndex(max(0, k))
        self._fill_region_ids(r.get('kw') if k > 0 else None, r.get('ids') or [])
        self._building_filter = False
        self._sync_filter_state()

    def clear_filter(self):
        self._set_filter({})
        self._on_filter_changed()

    def _checked_filter(self, f: dict, meta: dict, where: str) -> tuple[dict, list[str]]:
        """The filter as this revision's Core can take it, field by field: what it lacks is named and dropped."""
        if not f:
            return {}, []
        fm = self._filter_meta(meta)
        if fm is None:
            return {}, [f'the cell filter is not available in {where} (this Core predates agugun/arsnt#514)']
        out, notes = {}, []
        nz = int(fm.get('layers') or 0)
        ly = f.get('layers')
        if ly:
            if 1 <= int(ly[0]) <= int(ly[1]) <= nz:
                out['layers'] = [int(ly[0]), int(ly[1])]
            else:
                notes.append(f'filter layers {ly[0]}-{ly[1]} are outside {where} (1..{nz})')
        if f.get('zone') is not None:
            if f['zone'] in [str(z) for z in fm.get('zones') or []]:
                out['zone'] = f['zone']
            else:
                notes.append(f"filter zone {f['zone']} is not in {where}")
        r = f.get('region') or {}
        if r.get('kw'):
            have = (fm.get('region_ids') or {}).get(r['kw'])
            if have is None:
                notes.append(f"filter region keyword {r['kw']} is not in {where}")
            else:
                ids = [v for v in r.get('ids') or [] if v in have]
                gone = [v for v in r.get('ids') or [] if v not in have]
                if gone:
                    notes.append(f"{r['kw']} ID(s) {', '.join(str(v) for v in gone)} are not in {where}")
                if ids:
                    out['region'] = {'kw': r['kw'], 'ids': ids}
        return out, notes

    def _sync_filter_state(self):
        """Greyed where the view takes no filter (D1); the layer spins only with Layers checked."""
        if not hasattr(self, 'filter_group'):
            return
        takes = self.view_combo.currentText() in self._filter_views()
        for w in (self.filter_layers_chk, self.filter_zone, self.filter_region_kw, self.filter_region_ids,
                  self.filter_clear_btn):
            w.setEnabled(takes)
        for spin in (self.filter_first, self.filter_last):
            spin.setEnabled(takes and self.filter_layers_chk.isChecked())
        if not takes:
            note = "The filter doesn't apply to this view"
        elif self.filter_region_kw.currentData() is not None and not self._checked_ids():
            note = 'No region ID chosen: the region is not applied'
        else:
            note = ''
        self.filter_note.setText(note)

    def _on_filter_first_changed(self):
        if not self._building_filter:
            self.filter_last.setMinimum(self.filter_first.value())    # first never below last: Core refuses it
        self._on_filter_changed()

    def _on_filter_region_changed(self):
        if self._building_filter:
            return
        self._building_filter = True
        self._fill_region_ids(self.filter_region_kw.currentData())
        self._building_filter = False
        self._on_filter_changed()

    def _on_filter_changed(self, *_):
        if self._building_filter:
            return
        self._sync_filter_state()
        if self._building_controls or self._client is None:
            return
        if self.view_combo.currentText() in self._filter_views():
            if self.view_combo.currentText() == 'cells':  # #162: another set of cells, from its first page
                self._cells_offset, self._cells_goto = 0, None
            self._fetch_and_render_view()

    def _render_stats_body(self, fig: str, stats):
        self.stats_table.clear()
        if fig not in ('distributions', 'poroperm', 'volumes', 'grid_quality', 'profile'):
            self.stats_table.setVisible(False)
            return
        self.stats_table.setVisible(True)
        if fig == 'volumes':
            if not isinstance(stats, dict):
                self.stats_table.setColumnCount(2)
                self.stats_table.setHeaderLabels(['Volumes (Core)', 'Value'])
                QTreeWidgetItem(self.stats_table, ['Volumes', f'{self.NOT_GIVEN} (this Core predates #504)'])
                return
            self._render_volumes(stats)
            return
        if fig == 'profile':
            if not isinstance(stats, dict):
                self.stats_table.setColumnCount(2)
                self.stats_table.setHeaderLabels(['Profile (Core)', 'Value'])
                QTreeWidgetItem(self.stats_table, ['Profile', f'{self.NOT_GIVEN} (this Core predates #509)'])
                return
            self._render_profile(stats)
            return
        if fig == 'grid_quality':
            if not isinstance(stats, dict):
                self.stats_table.setColumnCount(2)
                self.stats_table.setHeaderLabels(['Grid quality (Core)', 'Value'])
                QTreeWidgetItem(self.stats_table, ['Grid quality', f'{self.NOT_GIVEN} (this Core predates #506)'])
                return
            self._render_grid_quality(stats)
            return
        self.stats_table.setColumnCount(2)
        self.stats_table.setHeaderLabels(['Statistic (Core)', 'Value'])
        if not isinstance(stats, dict):
            QTreeWidgetItem(self.stats_table, ['Statistics', f'{self.NOT_GIVEN} (this Core predates #500)'])
            return

        def fmt(v):
            if v is None:
                return self.NOT_GIVEN
            if isinstance(v, bool):
                return 'yes' if v else 'no'
            if isinstance(v, int):
                return f'{v:,}'
            if isinstance(v, float):
                return f'{v:.6g}'
            return str(v)

        def block(title: str, st: dict, log: bool):
            QTreeWidgetItem(self.stats_table, [title, ''])
            rows = [('Active cells with a value', 'count'), ('Inactive cells', 'inactive'),
                    ('Active cells missing a value', 'missing')]
            if log:
                rows.append(('At or below 0, not on the log axis', 'off_log_axis'))
            if st.get('weight') == 'pore_volume':
                rows.append(('Without a pore volume', 'no_weight'))
            rows += [('Min', 'min'), ('Max', 'max'), ('Mean', 'mean'), ('Std', 'std'), ('Median', 'median'),
                     ('P10', 'P10'), ('P50', 'P50'), ('P90', 'P90')]
            for label, key in rows:
                QTreeWidgetItem(self.stats_table, [f'  {label}', fmt(st.get(key))])
            QTreeWidgetItem(self.stats_table, ['  Weight', self.WEIGHT_LABELS.get(str(st.get('weight')),
                                                                              fmt(st.get('weight')))])
            QTreeWidgetItem(self.stats_table, ['  Percentiles', fmt(st.get('percentiles'))])
            for lim in st.get('outside_qc_limits') or []:
                QTreeWidgetItem(self.stats_table, [f"  Outside QC limit: {lim.get('limit', '')}", fmt(lim.get('count'))])

        if fig == 'distributions':
            st = stats.get('stats') if isinstance(stats.get('stats'), dict) else {}
            block(str(stats.get('kw') or 'Property'), st, bool(stats.get('log')))
        else:
            cells = stats.get('cells') if isinstance(stats.get('cells'), dict) else {}
            QTreeWidgetItem(self.stats_table, ['Crossplot', ''])
            for label, key in (('Cells drawn', 'drawn'), ('Which cells', 'selection'), ('Drawing cap', 'cap'),
                               ('Active cells with both values', 'paired'), ('Inactive cells', 'inactive'),
                               ('Missing PORO or PERMX', 'missing'), ('PERMX at or below 0, not drawn', 'off_log_axis')):
                QTreeWidgetItem(self.stats_table, [f'  {label}', fmt(cells.get(key))])
            per = stats.get('stats') if isinstance(stats.get('stats'), dict) else {}
            for kw, log in (('PORO', False), ('PERMX', True)):
                block(kw, per.get(kw) if isinstance(per.get(kw), dict) else {}, log)

    # ------------------------------------------------------------ geo sections (M0D.1)
    def _add_section_controls(self, grid: list, wells: list, along: bool = True):
        """A section through a cell (1-based I and J, Core's grid) or a well's column, along I or along J; without
        along, a profile's column or well (#151)."""
        nx, ny = (max(1, int(grid[0])), max(1, int(grid[1]))) if len(grid) >= 2 else (1, 1)
        self.dynamic_controls.addWidget(QLabel('Through:'))
        through = QComboBox()
        if wells:
            through.addItem('Well', 'well')
        through.addItem('Cell (I, J)' if along else 'Column (I, J)', 'cell')
        through.currentIndexChanged.connect(self._on_section_mode_changed)
        self.dynamic_controls.addWidget(through)
        self._arg_widgets['through'] = through
        for name, label, top in (('cell_i', 'I:', nx), ('cell_j', 'J:', ny)):
            self.dynamic_controls.addWidget(QLabel(label))
            spin = QSpinBox()
            spin.setRange(1, top)
            spin.setValue(top // 2 + 1)         # Core's own default column (review_views._section_ij)
            spin.setToolTip(f'1-based, 1..{top}, as in the deck')
            spin.valueChanged.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(spin)
            self._arg_widgets[name] = spin
        if along:
            self.dynamic_controls.addWidget(QLabel('Along:'))
            along_box = QComboBox()
            along_box.addItem('I (row J fixed)', 'x')
            along_box.addItem('J (column I fixed)', 'y')
            along_box.currentIndexChanged.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(along_box)
            self._arg_widgets['along'] = along_box
        if wells:
            self.dynamic_controls.addWidget(QLabel('Well:'))
            w_box = QComboBox()
            w_box.addItems([str(w) for w in wells])
            w_box.currentIndexChanged.connect(self._on_control_changed)
            self.dynamic_controls.addWidget(w_box)
            self._arg_widgets['well'] = w_box
        self._sync_section_mode()

    def _sync_section_mode(self):
        through = self._arg_widgets.get('through')
        if not isinstance(through, QComboBox):
            return
        cell = through.currentData() == 'cell'
        for name in ('cell_i', 'cell_j'):
            self._arg_widgets[name].setEnabled(cell)
        if 'well' in self._arg_widgets:
            self._arg_widgets['well'].setEnabled(not cell)

    def _on_section_mode_changed(self):
        self._sync_section_mode()
        self._on_control_changed()

    def _checked_selection(self, spec: dict, meta: dict, carried: bool,
                           lead: str = 'Previous selection not kept') -> dict:
        """The selection as this revision can show it: a property it lacks, or a cell outside its grid, is said and
        dropped (the control's default is used), never clamped to a neighbour."""
        spec, notes = dict(spec), []
        where = 'this revision' if carried else 'this view'
        keywords = [str(k) for k in meta.get('keywords') or []]
        if spec.get('fig') == 'layer_map':                 # #146: geometry quantities on layer maps only
            keywords += [str(k) for k in meta.get('geometry_keywords') or []]
        if 'kw' in spec and spec['kw'] not in keywords:
            notes.append(f"{spec.pop('kw')} is not in {where} ({', '.join(keywords) or 'no cell properties'})")
        grid = meta.get('grid') or []
        cell = spec.get('cell')
        if cell and len(grid) >= 2 and not (1 <= int(cell[0]) <= int(grid[0]) and 1 <= int(cell[1]) <= int(grid[1])):
            notes.append(f'cell ({cell[0]}, {cell[1]}) is outside the grid of {where} ({grid[0]} x {grid[1]})')
            spec.pop('cell')
        col = spec.get('column')
        if col and len(grid) >= 2 and not (1 <= int(col[0]) <= int(grid[0]) and 1 <= int(col[1]) <= int(grid[1])):
            notes.append(f'column ({col[0]}, {col[1]}) is outside the grid of {where} ({grid[0]} x {grid[1]})')
            spec.pop('column')
        cell = spec.get('cell')
        if spec.get('fig') == 'cells' and cell and len(cell) == 3 and len(grid) >= 3 and \
                not 1 <= int(cell[2]) <= int(grid[2]):     # #162: a cell table's cell has its layer too
            notes.append(f'cell ({cell[0]}, {cell[1]}, {cell[2]}) is outside the layers of {where} (1..{grid[2]})')
            spec.pop('cell')
        if spec.get('fig') == 'cells' and spec.get('offset') and len(grid) >= 3 and \
                int(spec['offset']) >= int(grid[0]) * int(grid[1]) * int(grid[2]):
            n = int(grid[0]) * int(grid[1]) * int(grid[2])
            notes.append(f"row {int(spec.pop('offset')) + 1:,} is beyond the {n:,} cells of {where}")
        if 'layer' in spec and len(grid) >= 3 and not 1 <= int(spec['layer']) <= int(grid[2]):
            notes.append(f"layer {spec.pop('layer')} is outside {where} (1..{grid[2]})")
        if spec.get('well') and spec['well'] not in [str(w) for w in meta.get('wells') or []]:
            notes.append(f"well {spec.pop('well')} is not in {where}")
        dist = meta.get('distributions') if isinstance(meta.get('distributions'), dict) else {}
        if spec.get('weight') and spec['weight'] not in (dist.get('weights') or ['cells']):
            notes.append(f"the {self.WEIGHT_LABELS.get(spec['weight'], spec['weight']).lower()} weight is not "
                         f"available in {where}")
            spec.pop('weight')
        if spec.get('color_by') and spec['color_by'] not in (dist.get('color_by') or []):
            notes.append(f"region keyword {spec.pop('color_by')} is not in {where}")
        gq = meta.get('grid_quality') if isinstance(meta.get('grid_quality'), dict) else {}
        if spec.get('fig') == 'grid_quality' and spec.get('metric') and spec['metric'] not in (gq.get('metrics') or []):
            notes.append(f"grid quality metric {spec.pop('metric')} is not available in {where}")
        vol = meta.get('volumes') if isinstance(meta.get('volumes'), dict) else {}
        if spec.get('fig') == 'volumes' and spec.get('by') and spec['by'] not in (vol.get('by') or []):
            notes.append(f"volumes by {spec.pop('by')} are not available in {where}")
        if spec.get('fig') == 'layer_map' and spec.get('axes') == 'map' and \
                'map' not in [str(a) for a in meta.get('layer_map_axes') or []]:     # #208 D1
            spec.pop('axes')
            notes.append(f'map coordinates are not available in {where}')
        if spec.get('fig') == 'property_stats' and spec.get('by') and \
                spec['by'] not in [str(k) for k in meta.get('regions') or []]:
            notes.append(f"statistics by {spec.pop('by')} are not available in {where}")
        if spec.get('fig') in ('volumes', 'revision_compare') and spec.get('base_version_id') and \
                spec['base_version_id'] not in \
                [v.get('version_id') for v in meta.get('versions') or []]:
            notes.append(f"version id {spec.pop('base_version_id')} is not a version of this model")
        if spec.get('filter'):                             # #157: field by field, never clamped
            kept, fnotes = self._checked_filter(spec['filter'], meta, where)
            notes += fnotes
            if kept:
                spec['filter'] = kept
            else:
                spec.pop('filter')
        self._notice(f'{lead}: ' + '; '.join(notes) + '. Showing the default instead.' if notes else '')
        return spec

    @staticmethod
    def _section_mismatch(asked: dict, echoed: dict) -> str | None:
        """Core's checked spec must be the section asked for: a different cell or orientation is not drawn."""
        if asked.get('fig') != 'section':
            return None
        for key in ('cell', 'along'):
            if key not in asked:
                continue
            got, want = echoed.get(key), asked[key]
            if key == 'cell':
                got, want = list(got or []), list(want)
            if got != want:
                return f'Core answered a different section ({key} {got!r}, asked {want!r}); not drawn.'
        return None

    AXES_LABELS = {'index': 'Cell indices', 'map': 'Map coordinates'}       # #208 D1
    SECTION_BY_DEPTH = 'by depth from the cell geometry'       # Core's served basis (agugun/arsnt#535)
    SECTION_BY_INDEX = 'by layer index (no cell geometry)'

    def _show_basis(self, figure: dict, stats=None):
        """Physical coordinates or grid indices, from Core's meta, its served section basis (#202 D3) and the
        figure's own axis titles; nothing inferred."""
        meta = self._meta or {}
        layout = figure.get('layout') or {}

        def title(axis):
            t = (layout.get(axis) or {}).get('title')
            return (t.get('text') if isinstance(t, dict) else t) or None
        if not layout.get('xaxis') and isinstance(layout.get('scene'), dict):    # #208: Core's top-down map
            layout = {**layout, **{k: layout['scene'].get(k) for k in ('xaxis', 'yaxis')}}
        if isinstance(stats, dict) and stats.get('axes') == 'map' and self.view_combo.currentText() == 'layer_map':
            axes = [f'{a}: {t}' for a, t in (('horizontal', title('xaxis')), ('vertical', title('yaxis'))) if t]
            unit = stats.get('length_unit')
            self.basis_label.setText(' · '.join(["Map coordinates (each cell's top face)", *axes]))
            self.basis_label.setToolTip(f"Core: axes map; length unit {unit if unit else 'not recorded by Core'}")
            return
        served = stats.get('basis') if isinstance(stats, dict) and isinstance(stats.get('basis'), str) else None
        section = self.view_combo.currentText() == 'section'
        axes = [f'{a}: {t}' for a, t in (('horizontal', title('xaxis')), ('vertical', title('yaxis'))) if t]
        self.basis_label.setToolTip('')
        if section and served == self.SECTION_BY_DEPTH:
            basis = served[0].upper() + served[1:]
            unit = stats.get('length_unit')
            self.basis_label.setToolTip(f"Core: {served}; length unit "
                                        f"{unit if unit else 'not recorded by Core'}")
            self.basis_label.setText(' · '.join([basis, *axes]))
            return
        basis = ('Physical coordinates (Core areal grid)' if meta.get('areal')
                 else 'Grid-index view (i, j: cell indices, not distances)')
        if section and (served == self.SECTION_BY_INDEX or (served is None and meta.get('db_only'))):
            axes.append('layers by index: no depths in this model')
        self.basis_label.setText(' · '.join([basis, *axes]))

    def _render_picture_faults(self, fig: str, stats):
        """#202 D4: the FAULTS Core drew on a layer map or section (agugun/arsnt#535), each with its number of
        records; nothing where Core sends no list."""
        faults = stats.get('faults') if isinstance(stats, dict) else None
        if fig not in ('layer_map', 'section') or not isinstance(faults, list):
            self.picture_faults_label.setVisible(False)
            return
        if faults:
            parts = []
            for f in faults:
                n = f.get('segments') if isinstance(f, dict) else None
                count = f"{n} record{'s' if n != 1 else ''}" if isinstance(n, int) else 'records not given by Core'
                parts.append(f"{f.get('name') if isinstance(f, dict) else f} ({count})")
            text = 'Faults drawn: ' + ', '.join(parts)
        else:
            text = 'No FAULTS on this layer' if fig == 'layer_map' else 'No FAULTS cross this section'
        self.picture_faults_label.setText(text)
        self.picture_faults_label.setVisible(True)

    def _notice(self, text: str):
        self.selection_notice.setText(text)
        self.selection_notice.setVisible(bool(text))

    def _show_cell_actions(self, anchor: dict | None, describe: dict | None = None):
        """The pinned cell as Core identified it, and the I and J sections through it."""
        cell = (anchor or {}).get('cell')
        has_section = 'section' in ((self._meta or {}).get('views') or [])
        for btn in (self.section_i_btn, self.section_j_btn):
            btn.setVisible(bool(cell) and has_section)
        self.profile_btn.setVisible(bool(cell) and 'profile' in ((self._meta or {}).get('views') or []))
        self.layer_map_btn.setVisible(bool(cell) and len(cell) == 3 and self.view_combo.currentText() != 'layer_map'
                                      and 'layer_map' in ((self._meta or {}).get('views') or []))
        if not cell:
            self.cell_info_label.setText('')
            return
        info = (describe or {}).get('cell') if isinstance(describe, dict) else None
        info = info if isinstance(info, dict) else {}     # another describe shape: Core's anchor alone is shown
        ijk = info.get('ijk') if isinstance(info.get('ijk'), list) and len(info['ijk']) == 3 else cell
        parts = [f'Core cell (I {ijk[0]}, J {ijk[1]}, K {ijk[2]})']
        if info.get('active') is False:
            parts.append('inactive (ACTNUM 0)')
        elif info.get('active') is True:
            parts.append('active')
        if info.get('passes_filter') is False:             # #171: Core says the cell is outside the filter
            parts.append('outside the cell filter')
        ai = info.get('active_in') if isinstance(info.get('active_in'), dict) else None
        if ai is not None and ai.get('this') != ai.get('base'):     # #179 D4: Core's activity in the two versions
            parts.append('active only in this version' if ai.get('this') else 'active only in the base')
        kw = anchor.get('kw')
        values = info.get('values')
        geometry = [str(k) for k in (self._meta or {}).get('geometry_keywords') or []]
        if kw and isinstance(values, dict) and kw in geometry and kw not in values:
            pass                                          # Core's cell values are properties only (#146)
        elif kw and isinstance(values, dict):
            v = values.get(kw)
            parts.append(f'{kw} {v:.6g}' if isinstance(v, (int, float)) else f'{kw}: not in this revision')
        self.cell_info_label.setText(' · '.join(parts))

    def open_section_through_anchor(self, along: str):
        """The section along I ('x') or J ('y') through the cell Core confirmed for the pinned anchor."""
        cell = (self._active_anchor or {}).get('cell')
        if self._client is None or not cell or self.view_combo.findText('section') < 0:
            return
        kw = self._active_anchor.get('kw')
        log_box = self._arg_widgets.get('log')
        log = log_box.isChecked() if isinstance(log_box, QCheckBox) else None
        self._building_controls = True
        self.view_combo.setCurrentText('section')
        self._building_controls = False
        self._rebuild_view_controls()
        spec = {'fig': 'section', 'cell': [int(cell[0]), int(cell[1])], 'along': along,
                **({'kw': kw} if kw else {}), **({'log': log} if log is not None else {})}
        self._restore_controls(self._checked_selection(spec, self._meta or {}, False))
        self._fetch_and_render_view()

    def _on_view_changed(self):
        if self._building_controls or self._client is None:
            return
        self._rebuild_view_controls()
        self._fetch_and_render_view()

    def _on_control_changed(self):
        if self._building_controls or self._client is None:
            return
        self._fetch_and_render_view()

    def _fetch_and_render_view(self, after=None):
        """Core's view for the controls as set, asked in the background (#214 D1); after() follows its answer, or
        its error, on the GUI thread, and not at all when a newer view, a reset or another client came first."""
        if self._client is None or not self.view_combo.currentText():
            if after is not None:
                after()
            return
        spec = self._build_spec()
        self._drop_core_reads('locate')                   # a click on the old picture: dropped
        if spec['fig'] == 'revision_compare' and not spec.get('base_version_id'):    # #179 D1: nothing to send
            self._drop_core_reads('view')
            self._current_spec = None
            self._core_figure = None
            self._render_table('revision_compare', None, self.NO_OTHER_VERSION)
            self._render_stats('', None)
            if after is not None:
                after()
            return
        client = self._client

        def done(res, exc):
            self._view_answered(spec, res, exc)
            if after is not None:
                after()
        self._ask_core('view', lambda: client.view(spec), done, label=f"view {spec['fig']}")

    def _view_answered(self, spec: dict, res, exc):
        if exc is not None:
            if not isinstance(exc, ReviewClientError):
                raise exc
            self.viz_stack.setCurrentWidget(self.canvas)
            self.canvas.clear(f'Core could not render view "{spec["fig"]}":\n{exc}')
            self._render_stats('', None)
            return
        echoed = res.get('spec') or spec
        mismatch = self._section_mismatch(spec, echoed)
        if mismatch:
            self._current_spec = None
            self._render_stats('', None)
            self.viz_stack.setCurrentWidget(self.canvas)
            self.canvas.clear(mismatch)
            self._notice(mismatch)
            return
        self._current_spec = echoed
        meta = self._meta or {}
        if echoed.get('fig') in self.TABLE_VIEWS and res.get('figure') is None:     # #162: Core's rows, no plot
            self._core_figure = None
            if echoed['fig'] == 'cells':
                self._cells_offset = int(echoed.get('offset') or 0)
            self._render_table(echoed['fig'], res.get('stats'))
            self.basis_label.setText('Table view: rows as Core gives them (no plot)')
            self._render_stats('', None)
            self._carry = {'kind': meta.get('kind', ''), 'model_name': meta.get('model_name', ''),
                           'spec': {k: v for k, v in echoed.items() if k not in ('version_id', 'preview_id')}}
            return
        self.viz_stack.setCurrentWidget(self.canvas)
        try:
            self._core_figure = decode_figure(res.get('figure'))
        except TypedArrayError:
            self._core_figure = None
        if isinstance(self._core_figure, dict):
            self._draw_core_figure()
        else:
            self.canvas.set_figure(res.get('figure'))          # the canvas says what it cannot read
        self._show_basis(self._core_figure or {}, res.get('stats'))
        self._render_stats(echoed.get('fig', ''), res.get('stats'))
        self._render_picture_filter(echoed.get('fig', ''), res.get('stats'))
        self._render_picture_faults(echoed.get('fig', ''), res.get('stats'))
        meta = self._meta or {}
        self._carry = {'kind': meta.get('kind', ''), 'model_name': meta.get('model_name', ''),
                       'spec': {k: v for k, v in echoed.items() if k not in ('version_id', 'preview_id')}}

    # ------------------------------------------------------------ QC & anchoring
    # ------------------------------------------------------------ geo tables (M0D.9, #162)
    TABLE_VIEWS = ('grid_summary', 'cells', 'revision_compare', 'property_stats')     # #162, #179, #187
    CELLS_DEFAULT_LIMIT, CELLS_MAX_LIMIT = 200, 1000     # Core's page size and cap (D2 on agugun/arsnt#516)
    NO_VALUE = 'no value (Core)'

    def _make_table_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.table_title = QLabel('')
        self.table_title.setWordWrap(True)
        lay.addWidget(self.table_title)
        self.table_filter_label = QLabel('')
        self.table_filter_label.setWordWrap(True)
        self.table_filter_label.setVisible(False)
        lay.addWidget(self.table_filter_label)
        self.cells_bar = QWidget()
        bar = QHBoxLayout(self.cells_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.cells_prev_btn = QPushButton('Previous')
        self.cells_prev_btn.clicked.connect(lambda: self.cells_page(-1))
        bar.addWidget(self.cells_prev_btn)
        self.cells_next_btn = QPushButton('Next')
        self.cells_next_btn.clicked.connect(lambda: self.cells_page(1))
        bar.addWidget(self.cells_next_btn)
        self.cells_rows_label = QLabel('')
        bar.addWidget(self.cells_rows_label, 1)
        bar.addWidget(QLabel('Rows per page:'))
        self.cells_limit = QSpinBox()
        self.cells_limit.setRange(1, self.CELLS_MAX_LIMIT)
        self.cells_limit.setValue(self.CELLS_DEFAULT_LIMIT)
        self.cells_limit.setToolTip("Core's page size: 1 to 1,000 rows, 200 by default")
        self.cells_limit.valueChanged.connect(self._on_cells_limit_changed)
        bar.addWidget(self.cells_limit)
        bar.addWidget(QLabel('Go to cell I, J, K:'))
        self.cells_go_i, self.cells_go_j, self.cells_go_k = QSpinBox(), QSpinBox(), QSpinBox()
        for spin in (self.cells_go_i, self.cells_go_j, self.cells_go_k):
            spin.setRange(1, 1)
            bar.addWidget(spin)
        self.cells_go_btn = QPushButton('Go')
        self.cells_go_btn.setToolTip("Core's page holding this cell, with its row selected")
        self.cells_go_btn.clicked.connect(self.go_to_cell)
        bar.addWidget(self.cells_go_btn)
        lay.addWidget(self.cells_bar)
        self.geo_table = QTableWidget(0, 0)
        self.geo_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.geo_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.geo_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.geo_table.setAlternatingRowColors(True)
        self.geo_table.cellClicked.connect(self._on_geo_table_clicked)      # the engineer's click pins the cell
        lay.addWidget(self.geo_table, 1)
        self.revision_bar = QWidget()                     # #179 D2: from a property row to its diff map
        rbar = QHBoxLayout(self.revision_bar)
        rbar.setContentsMargins(0, 0, 0, 0)
        self.diff_map_btn = QPushButton('Diff map of this property')
        self.diff_map_btn.setToolTip("Core's diff map of the selected property against the same base, at layer 1")
        self.diff_map_btn.clicked.connect(self.open_diff_map_of_row)
        rbar.addWidget(self.diff_map_btn)
        rbar.addStretch(1)
        self.revision_bar.setVisible(False)
        lay.addWidget(self.revision_bar)
        self.stats_bar = QWidget()                        # #187 D3: from a property row to its histogram
        sbar = QHBoxLayout(self.stats_bar)
        sbar.setContentsMargins(0, 0, 0, 0)
        self.histogram_btn = QPushButton('Histogram of this property')
        self.histogram_btn.setToolTip("Core's distributions view of the selected property, with the same weight and "
                                      "filter (a region row sets the filter's region to its ID)")
        self.histogram_btn.clicked.connect(self.open_histogram_of_row)
        sbar.addWidget(self.histogram_btn)
        sbar.addStretch(1)
        self.stats_bar.setVisible(False)
        lay.addWidget(self.stats_bar)
        self.table_notes = QLabel('')                     # #179: Core's activity counts and basis
        self.table_notes.setWordWrap(True)
        self.table_notes.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.table_notes.setVisible(False)
        lay.addWidget(self.table_notes)
        self.table_page = page
        self._table_rows: list[dict] = []
        self._revision_row: dict | None = None
        self._stats_row: dict | None = None
        self._cells_offset, self._cells_goto = 0, None
        return page

    def _clear_table(self):
        self.geo_table.clear()
        self.geo_table.setRowCount(0)
        self.geo_table.setColumnCount(0)
        self._table_rows = []
        self._revision_row = None
        self._stats_row = None
        self.table_title.setText('')
        self.table_filter_label.setVisible(False)
        self.table_notes.setVisible(False)
        self.revision_bar.setVisible(False)
        self.stats_bar.setVisible(False)

    NO_OTHER_VERSION = 'This model has no other version'

    def _render_table(self, fig: str, stats, why: str | None = None):
        """Core's rows as Core gives them: no value of Studio's, no sorting, a missing value left empty."""
        self.viz_stack.setCurrentWidget(self.table_page)
        self._clear_table()
        self.cells_bar.setVisible(fig == 'cells')
        name = {'grid_summary': 'Grid summary', 'cells': 'Cell properties',
                'revision_compare': 'Revision comparison', 'property_stats': 'Property statistics'}[fig]
        if not isinstance(stats, dict):
            since = {'revision_compare': 'agugun/arsnt#524', 'property_stats': 'agugun/arsnt#526'}.get(
                fig, 'agugun/arsnt#516')
            self.table_title.setText(f'{name} (Core): {why}' if why else
                                     f'{name} (Core): {self.NOT_GIVEN} (this Core predates {since})')
            self.cells_bar.setVisible(False)
            return
        if fig == 'grid_summary':
            self._render_grid_summary(stats)
        elif fig == 'revision_compare':
            self._render_revision_compare(stats)
        elif fig == 'property_stats':
            self._render_property_stats(stats)
        else:
            self._render_cells(stats)

    # ------------------------------------------------------------ property statistics (M0D.12, #187)
    STATS_HEADS = ['Count', 'Missing', 'Inactive', 'Min', 'Max', 'Mean', 'Std', 'P10', 'P50', 'P90',
                   'Outside QC limits']
    STATS_KEYS = ['count', 'missing', 'inactive', 'min', 'max', 'mean', 'std', 'P10', 'P50', 'P90']
    NO_STATISTIC = 'no active cell with a value'
    NO_QC_LIMIT = 'no existing QC check limits this property'

    def _add_property_stats_controls(self):
        """#187 D1: "By" from Core's region keywords (meta.regions), "Weight" from meta.distributions.weights."""
        self.dynamic_controls.addWidget(QLabel('By:'))
        by = QComboBox()
        by.addItem('None', '')
        for kw in self._meta.get('regions') or []:
            by.addItem(str(kw), str(kw))
        by.setToolTip('None: the whole version; a region keyword: a row per property and region ID')
        by.currentIndexChanged.connect(self._on_control_changed)
        self.dynamic_controls.addWidget(by)
        self._arg_widgets['by'] = by
        dist = self._meta.get('distributions') if isinstance(self._meta.get('distributions'), dict) else {}
        self.dynamic_controls.addWidget(QLabel('Weight:'))
        weight = QComboBox()
        for w in dist.get('weights') or ['cells']:
            weight.addItem(self.WEIGHT_LABELS.get(w, w), w)
        weight.currentIndexChanged.connect(self._on_control_changed)
        self.dynamic_controls.addWidget(weight)
        self._arg_widgets['weight'] = weight

    def _render_property_stats(self, stats: dict):
        """Core's statistics of every property (#187 D1, agugun/arsnt#526): a row per property, or per property and
        region ID, with Core's values; a statistic Core leaves out stays blank (D4). Then Core's weight, percentile
        method and basis, as Core words them."""
        by = stats.get('by')
        weight = self.WEIGHT_LABELS.get(stats.get('weight'), stats.get('weight') or self.NOT_GIVEN)
        self.table_title.setText(f"Property statistics (Core): every property{f', by {by} ID' if by else ''}, "
                                 f"{weight.lower()}")
        heads = ['Keyword', *(['Region'] if by else []), *self.STATS_HEADS]
        rows = [r for r in stats.get('rows') or [] if isinstance(r, dict)]
        self.geo_table.setColumnCount(len(heads))
        self.geo_table.setHorizontalHeaderLabels(heads)
        self.geo_table.setRowCount(len(rows))
        first = 2 if by else 1
        for n, r in enumerate(rows):
            self.geo_table.setItem(n, 0, self._table_item(str(r.get('keyword') or '')))
            if by:
                reg = r.get('region') if isinstance(r.get('region'), dict) else {}
                rid = reg.get('id')
                self.geo_table.setItem(n, 1, self._table_item('' if rid is None else self._fmt_core(rid)))
            for c, key in enumerate(self.STATS_KEYS, start=first):
                v = r.get(key)
                self.geo_table.setItem(n, c, self._table_item('', self.NO_STATISTIC) if v is None
                                       else self._table_item(self._fmt_core(v)))
            lims = r.get('outside_qc_limits')
            if isinstance(lims, list) and lims:
                text = ', '.join(self._fmt_core(x.get('count')) for x in lims if isinstance(x, dict))
                tip = '\n'.join(f"{self._fmt_core(x.get('count'))} {x.get('limit')}" for x in lims
                                 if isinstance(x, dict))
                self.geo_table.setItem(n, first + len(self.STATS_KEYS), self._table_item(text, tip))
            else:
                self.geo_table.setItem(n, first + len(self.STATS_KEYS), self._table_item('', self.NO_QC_LIMIT))
        self.geo_table.resizeColumnsToContents()
        self._table_rows = rows
        if not rows:
            self.table_title.setText(self.table_title.text() + ': no rows (no active cell)')
        f = stats.get('filter')
        if isinstance(f, dict):                           # Core's own line on what the filter left (#187 D2)
            self.table_filter_label.setText(f"Cell filter: {f.get('text') or self.NOT_GIVEN}")
            font = self.table_filter_label.font()
            font.setBold(bool(f.get('empty')))
            self.table_filter_label.setFont(font)
            self.table_filter_label.setVisible(True)
        self.table_notes.setText('\n'.join([f"Weight: {weight}",
                                             f"Percentiles: {stats.get('percentiles') or self.NOT_GIVEN}",
                                             f"Basis: {stats.get('basis') or self.NOT_GIVEN}"]))
        self.table_notes.setVisible(True)
        self.stats_bar.setVisible(True)
        self.histogram_btn.setEnabled(False)

    def open_histogram_of_row(self):
        """Core's distributions view of the selected row's property, with the same weight and filter; a region row
        sets the filter's region to its keyword and ID, keeping the layers and zone (#187 D3)."""
        r = getattr(self, '_stats_row', None) or {}
        spec = self._current_spec or {}
        if self._client is None or not r.get('keyword') or self.view_combo.findText('distributions') < 0:
            return
        f = dict(spec.get('filter') or {})
        reg = r.get('region') if isinstance(r.get('region'), dict) else None
        if reg and reg.get('kw') and reg.get('id') is not None:
            f['region'] = {'kw': reg['kw'], 'ids': [reg['id']]}
        self._building_controls = True
        self.view_combo.setCurrentText('distributions')
        self._building_controls = False
        self._rebuild_view_controls()
        want = {'fig': 'distributions', 'kw': r['keyword'], 'weight': spec.get('weight') or 'cells',
                **({'filter': f} if f else {})}
        self._restore_controls(self._checked_selection(want, self._meta or {}, False))
        self._fetch_and_render_view()

    REVISION_HEADS = ['Keyword', 'Kind', 'Compared', 'Changed', 'Unchanged', 'Value in one version only',
                      'Δ count', 'Δ min', 'Δ mean', 'Δ max']

    def _render_revision_compare(self, stats: dict):
        """Core's revision comparison (#179 D1, agugun/arsnt#524): a row per keyword, a keyword in one version only
        on one line, then Core's activity counts and basis, as Core words them."""
        def ver(v):
            return f"v{v.get('version')}" if isinstance(v, dict) and v.get('version') is not None else \
                (f"version id {v.get('version_id')}" if isinstance(v, dict) and v.get('version_id') else 'this preview')
        self.table_title.setText(f"Revision comparison (Core): {ver(stats.get('this'))} against "
                                 f"{ver(stats.get('base'))}, cell for cell")
        rows = [r for r in stats.get('rows') or [] if isinstance(r, dict)]
        fmt = self._fmt_core
        self.geo_table.setColumnCount(len(self.REVISION_HEADS))
        self.geo_table.setHorizontalHeaderLabels(self.REVISION_HEADS)
        self.geo_table.setRowCount(len(rows))
        for n, r in enumerate(rows):
            kw = str(r.get('keyword') or '')
            self.geo_table.setItem(n, 0, self._table_item(kw))
            self.geo_table.setItem(n, 1, self._table_item(str(r.get('kind') or '')))
            if r.get('presence') in ('this', 'base'):
                only = 'only in this version' if r['presence'] == 'this' else 'only in the base'
                self.geo_table.setItem(n, 2, self._table_item(only))
                self.geo_table.setSpan(n, 2, 1, len(self.REVISION_HEADS) - 2)
                continue
            d = r.get('delta') if isinstance(r.get('delta'), dict) else None
            vals = [r.get('compared'), r.get('changed'), r.get('unchanged'), r.get('missing_in_one')]
            vals += [d.get(k) for k in ('count', 'min', 'mean', 'max')] if d else [None] * 4
            for c, v in enumerate(vals, start=2):
                tip = None
                if c >= 6 and d is None:
                    tip = 'no Δ: a region keyword (IDs are categories)' if r.get('kind') == 'region' \
                        else 'no changed cell with a value in both versions'
                self.geo_table.setItem(n, c, self._table_item('' if v is None else fmt(v), tip))
        self.geo_table.resizeColumnsToContents()
        self._table_rows = rows
        a = stats.get('activity') if isinstance(stats.get('activity'), dict) else {}
        b = stats.get('basis') if isinstance(stats.get('basis'), dict) else {}
        lines = [f"Active cells: in both {fmt(a.get('active_both'))} · only in this version "
                 f"{fmt(a.get('active_only_this'))} · only in the base {fmt(a.get('active_only_base'))} · in neither "
                 f"{fmt(a.get('inactive_both'))}"]
        for key, label in (('changed', 'Changed'), ('compared_over', 'Compared over'), ('delta', 'Δ'),
                           ('unit', 'Unit')):
            lines.append(f"{label}: {b.get(key) or self.NOT_GIVEN}")
        if stats.get('grid_identity'):
            lines.append(f"Grid: {stats['grid_identity']}")
        self.table_notes.setText('\n'.join(lines))
        self.table_notes.setVisible(True)
        self.revision_bar.setVisible(True)
        self.diff_map_btn.setEnabled(False)

    def _table_item(self, text: str, tooltip: str | None = None) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        if tooltip:
            item.setToolTip(tooltip)
        return item

    def _render_grid_summary(self, stats: dict):
        self.table_title.setText('Grid summary (Core)')
        rows = [r for r in stats.get('rows') or [] if isinstance(r, dict)]
        self.geo_table.setColumnCount(4)
        self.geo_table.setHorizontalHeaderLabels(['Item', 'Value', 'Unit', 'Source'])
        self.geo_table.setRowCount(len(rows))
        for n, r in enumerate(rows):
            value = self._table_item(self._fmt_core(r.get('value')))
            if r.get('value') == 'not recorded':          # Core records none: said as Core says it
                font = value.font()
                font.setItalic(True)
                value.setFont(font)
            for col, item in enumerate((self._table_item(str(r.get('label') or r.get('key') or '')), value,
                                        self._table_item(str(r.get('unit') or '')),
                                        self._table_item(str(r.get('source') or '')))):
                self.geo_table.setItem(n, col, item)
        self.geo_table.resizeColumnsToContents()

    @staticmethod
    def _source_tooltip(s) -> str:
        """Where Core holds a keyword, from Core's `sources` record."""
        if not isinstance(s, dict):
            return 'source not recorded (Core)'
        if s.get('kind') == 'constant':
            return f"constant {s.get('value')} (Core)"
        what = {'imported': 'imported file', 'built': 'file written by the build'}.get(s.get('kind'), 'stored file')
        text = f"{what} {s.get('file', '')}" + (f" ({s['in']})" if s.get('in') else '')
        return text + ('' if s.get('sha256_matches', True) else
                       ', changed since it was registered (sha256 differs): not read') + ' (Core)'

    def _render_cells(self, stats: dict):
        units = stats.get('units') if isinstance(stats.get('units'), dict) else {}

        def head(label, key):
            return f'{label} ({units[key]})' if units.get(key) else f'{label} (unit not recorded)'
        keywords = [str(k) for k in stats.get('keywords') or []]
        heads = ['I', 'J', 'K', 'Global index', 'Active index', 'Active', head('Depth', 'depth'),
                 head('Bulk volume', 'bulk_volume'), head('Pore volume', 'pore_volume'), *keywords]
        self.geo_table.setColumnCount(len(heads))
        self.geo_table.setHorizontalHeaderLabels(heads)
        tips = {3: stats.get('global_index'), 4: stats.get('active_index')}
        sources = stats.get('sources') if isinstance(stats.get('sources'), dict) else {}
        for n, kw in enumerate(keywords):
            tips[9 + n] = self._source_tooltip(sources.get(kw))
        for col, tip in tips.items():
            if tip:
                self.geo_table.horizontalHeaderItem(col).setToolTip(str(tip))
        rows = [r for r in stats.get('rows') or [] if isinstance(r, dict)]
        self._table_rows = rows
        self.geo_table.setRowCount(len(rows))
        grey = self.palette().brush(QPalette.Disabled, QPalette.Text)
        for n, r in enumerate(rows):
            ijk = r.get('ijk') or [None, None, None]
            values = r.get('values') if isinstance(r.get('values'), dict) else {}
            cells = [*ijk, r.get('global_index'), r.get('active_index'),
                     'yes' if r.get('active') else 'no (ACTNUM 0)', r.get('depth'), r.get('bulk_volume'),
                     r.get('pore_volume'), *[values.get(kw) for kw in keywords]]
            for col, v in enumerate(cells):
                if v is None:                             # Core's null: empty, never 0
                    item = self._table_item('', self.NO_VALUE)
                else:
                    item = self._table_item(v if isinstance(v, str) else self._fmt_core(v))
                if r.get('active') is False:              # inactive: greyed, its stored values shown
                    item.setForeground(grey)
                self.geo_table.setItem(n, col, item)
        self.geo_table.resizeColumnsToContents()
        total, off = int(stats.get('total') or 0), int(stats.get('offset') or 0)
        self.table_title.setText('Cell properties (Core)' + ('' if stats.get('geometry', True) else
                                 ': no cell geometry in this revision, so no depth or volumes'))
        self.cells_rows_label.setText(f'Rows {off + 1:,}–{off + len(rows):,} of {total:,} (Core)' if rows else
                                      f'No rows (Core: {total:,} cells)')
        self.cells_prev_btn.setEnabled(off > 0)
        self.cells_next_btn.setEnabled(off + len(rows) < total)
        if stats.get('limit'):
            self._building_controls, was = True, self._building_controls
            self.cells_limit.setValue(int(stats['limit']))
            self._building_controls = was
        f = stats.get('filter')
        if isinstance(f, dict):                           # Core's own line on what the filter left (#157)
            self.table_filter_label.setText(f"Cell filter: {f.get('text') or self.NOT_GIVEN}")
            font = self.table_filter_label.font()
            font.setBold(bool(f.get('empty')))
            self.table_filter_label.setFont(font)
            self.table_filter_label.setVisible(True)
        cell = stats.get('cell')
        if cell:                                          # the cell gone to: its row selected, not pinned
            row = next((n for n, r in enumerate(rows) if list(r.get('ijk') or []) == list(cell)), None)
            if row is not None:
                self.geo_table.selectRow(row)
                self.geo_table.scrollToItem(self.geo_table.item(row, 0))

    def cells_page(self, step: int):
        if self._client is None or self.view_combo.currentText() != 'cells':
            return
        self._cells_goto = None
        self._cells_offset = max(0, self._cells_offset + step * self.cells_limit.value())
        self._fetch_and_render_view()

    def _on_cells_limit_changed(self):
        if self._building_controls or self._client is None or self.view_combo.currentText() != 'cells':
            return
        self._cells_goto = None
        self._fetch_and_render_view()

    def go_to_cell(self):
        if self._client is None or self.view_combo.currentText() != 'cells':
            return
        self._cells_goto = [self.cells_go_i.value(), self.cells_go_j.value(), self.cells_go_k.value()]
        self._notice('')
        self._fetch_and_render_view()

    def _on_geo_table_clicked(self, row: int, _col: int):
        """A cell table row pins its cell, as Core gave it (IJK, active, values). A revision comparison row of a
        property in both versions offers its diff map (#179 D2)."""
        if self.view_combo.currentText() == 'property_stats' and 0 <= row < len(self._table_rows):
            self._stats_row = self._table_rows[row]                  # #187 D3: offers its histogram
            self.histogram_btn.setEnabled('distributions' in ((self._meta or {}).get('views') or []))
            return
        if self.view_combo.currentText() == 'revision_compare' and 0 <= row < len(self._table_rows):
            self._revision_row = self._table_rows[row]
            self.diff_map_btn.setEnabled(self._revision_row.get('presence') == 'both' and
                                         'diff_map' in ((self._meta or {}).get('views') or []))
            return
        if self.view_combo.currentText() != 'cells' or not 0 <= row < len(self._table_rows):
            return
        r = self._table_rows[row]
        if not isinstance(r.get('ijk'), list) or len(r['ijk']) != 3:
            return
        i, j, k = (int(c) for c in r['ijk'])
        anchor, label = {'cell': [i, j, k]}, f'cell {i},{j},{k}'
        self._set_anchor(anchor, label)
        self._pinned = {'label': label, 'anchor': anchor, 'figure': 'cells',
                        'source': 'ARSNT review workbench (Core cell table row)'}
        self._show_cell_actions(anchor, {'cell': {'ijk': [i, j, k], 'active': r.get('active'),
                                                  'values': r.get('values')}})

    def open_diff_map_of_row(self):
        """Core's diff map of the selected revision comparison row's keyword, against the same base, at layer 1
        (#179 D2)."""
        r = getattr(self, '_revision_row', None) or {}
        base = (self._current_spec or {}).get('base_version_id')
        if self._client is None or r.get('presence') != 'both' or not base or self.view_combo.findText('diff_map') < 0:
            return
        self._building_controls = True
        self.view_combo.setCurrentText('diff_map')
        self._building_controls = False
        self._rebuild_view_controls()
        spec = {'fig': 'diff_map', 'kw': r['keyword'], 'layer': 1, 'base_version_id': base}
        self._restore_controls(self._checked_selection(spec, self._meta or {}, False))
        self._fetch_and_render_view()

    def open_layer_map_through_anchor(self):
        """Core's layer map at the pinned cell's layer, with the pinned keyword where the revision has it."""
        cell = (self._active_anchor or {}).get('cell')
        if self._client is None or not cell or len(cell) != 3 or self.view_combo.findText('layer_map') < 0:
            return
        kw = self._active_anchor.get('kw')
        self._building_controls = True
        self.view_combo.setCurrentText('layer_map')
        self._building_controls = False
        self._rebuild_view_controls()
        spec = {'fig': 'layer_map', 'layer': int(cell[2]), **({'kw': kw} if kw else {})}
        self._restore_controls(self._checked_selection(spec, self._meta or {}, False))
        anchor = self._active_anchor
        self._fetch_and_render_view(after=lambda: self._show_cell_actions(anchor))

    # ------------------------------------------------------------ findings: observed, limits, evidence (M0D.13, #194)
    FINDING_HEADS = ['Area', 'Check', 'Status', 'Observed', 'Limits', 'Detail']
    NOT_RECORDED = 'not recorded by Core'

    def _finding_number(self, v, unit) -> str:
        if v is None:
            return ''
        text = self._fmt_core(v)
        return f'{text} {unit}' if unit else text

    def _finding_observed(self, f: dict) -> tuple[str, str]:
        """#194 D1: Core's observed value with its unit, or its range; the tooltip is Core's `what`."""
        o = f.get('observed') if isinstance(f.get('observed'), dict) else None
        if o is None:
            return '', self.NOT_RECORDED
        unit = o.get('unit')
        if 'min' in o or 'max' in o:
            lo, hi = self._finding_number(o.get('min'), None), self._finding_number(o.get('max'), unit)
            text = f'{lo} – {hi}' if lo and hi else ''
        else:
            text = self._finding_number(o.get('value'), unit)
        return text, str(o.get('what') or self.NOT_RECORDED) if text else self.NOT_RECORDED

    def _finding_limits(self, f: dict) -> tuple[str, str]:
        """#194 D1, D2: each of Core's limits as "warn above 0.4"; the tooltip is Core's evidence source and basis."""
        lims = [x for x in f.get('limits') or [] if isinstance(x, dict)] if isinstance(f.get('limits'), list) else []
        if not lims:
            return '', self.NOT_RECORDED
        text = '; '.join(f"{x.get('status', '')} {x.get('when', '')} {self._finding_number(x.get('value'), x.get('unit'))}"
                         .strip() for x in lims)
        e = f.get('evidence') if isinstance(f.get('evidence'), dict) else {}
        tip = f"{e['source']}: {e.get('basis') or ''}".rstrip(': ') if e.get('source') else \
            f'evidence {self.NOT_RECORDED}'
        return text, tip

    def _render_findings(self, findings: list[dict]):
        self.findings_table.setRowCount(len(findings))
        counts = {'pass': 0, 'warn': 0, 'fail': 0}
        for r, f in enumerate(findings):
            st = str(f.get('status') or '').lower()
            if st in counts:
                counts[st] += 1
            observed, limits = self._finding_observed(f), self._finding_limits(f)
            vals = [
                (str(f.get('area') or ''), None),
                (str(f.get('check') or ''), None),
                (str(f.get('status') or ''), None),
                observed,                                 # #194: Core's fields, never derived (D3)
                limits,
                (str(f.get('detail') or f.get('message') or ''), None),
            ]
            for c, (txt, tip) in enumerate(vals):
                item = QTableWidgetItem(txt)
                item.setToolTip(tip or txt)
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
            self._pinned = {'finding': {k: f.get(k) for k in ('area', 'check', 'status', 'detail', 'observed',
                                                              'limits', 'evidence') if k in f}}      # #194 D5
            self.select_finding(f)

    # ------------------------------------------------------------ finding -> cells (M0D.3, #139)
    @staticmethod
    def _finding_key(f: dict) -> str:
        return f"{f.get('area', '')}: {f.get('check', '')}"

    @staticmethod
    def _finding_summary(f: dict) -> str:
        """What Core recorded the finding to be about; a warn or fail without the record says it is not recorded."""
        a = f.get('affects') if isinstance(f.get('affects'), dict) else {}
        parts = []
        cells = a.get('cells') if isinstance(a.get('cells'), dict) else None
        if cells and isinstance(cells.get('count'), int):
            listed = len(cells.get('ijk') or [])
            parts.append(f"{cells['count']:,} cell{'s' if cells['count'] != 1 else ''}"
                         + (f' (first {listed:,} listed)' if cells.get('truncated') else ''))
        for key, one, many in (('layers', 'layer', 'layers'), ('wells', 'well', 'wells'), ('zones', 'zone', 'zones')):
            vals = [str(v) for v in a.get(key) or []]
            if vals:
                parts.append(f"{one if len(vals) == 1 else many} {', '.join(vals)}")
        if parts:
            return 'About: ' + '; '.join(parts)
        if str(f.get('status') or '').lower() in ('warn', 'fail'):
            return 'Cells not recorded in this QC report (run QC again to record them)'
        return ''

    def _finding_targets_of(self, f: dict) -> list[dict]:
        a = f.get('affects') if isinstance(f.get('affects'), dict) else {}
        meta = self._meta or {}
        out = []
        for c in ((a.get('cells') or {}).get('ijk') or []) if isinstance(a.get('cells'), dict) else []:
            if isinstance(c, list) and len(c) == 3 and all(isinstance(v, int) for v in c):
                out.append({'cell': list(c), 'label': f'Cell I {c[0]}, J {c[1]}, K {c[2]}'})
        for k in a.get('layers') or []:
            if isinstance(k, int):
                out.append({'layer': k, 'label': f'Layer {k}'})
        wells = [str(w) for w in meta.get('wells') or []]
        for w in a.get('wells') or []:
            if str(w) in wells:                               # a well the model has a section through
                out.append({'well': str(w), 'label': f'Well {w}'})
        return out

    def select_finding(self, f: dict | None, redraw: bool = True):
        """Show what the finding is about and mark its cells; None clears it."""
        self._finding = f
        self._finding_targets = self._finding_targets_of(f) if f else []
        self.finding_target_combo.blockSignals(True)
        self.finding_target_combo.clear()
        for t in self._finding_targets:
            self.finding_target_combo.addItem(t['label'])
        self.finding_target_combo.setCurrentIndex(-1)
        self.finding_target_combo.blockSignals(False)
        self.finding_nav.setVisible(bool(self._finding_targets))
        self._update_finding_label('')
        if redraw:
            self._draw_core_figure()

    def _update_finding_label(self, note: str):
        text = self._finding_summary(self._finding) if self._finding else ''
        if self._finding and self._finding.get('geometry_flag'):
            text = f"Geometry flag (Core grid quality, not a QC finding): {self._finding.get('check')} · {text}"
        text = ' · '.join(t for t in (text, note) if t)
        self.finding_affects_label.setText(text)
        self.finding_affects_label.setVisible(bool(text))

    def _step_finding_target(self, step: int):
        n = len(self._finding_targets)
        if not n:
            return
        cur = self.finding_target_combo.currentIndex()
        idx = (0 if step > 0 else n - 1) if cur < 0 else (cur + step) % n
        self.finding_target_combo.setCurrentIndex(idx)
        self.go_to_finding_target(idx)

    def go_to_finding_target(self, idx: int):
        """Open the layer map at a listed cell's layer (pinned), a listed layer, or the section through a well."""
        if self._client is None or not 0 <= idx < len(self._finding_targets):
            return
        t = self._finding_targets[idx]
        views = (self._meta or {}).get('views') or []
        kw_box = self._arg_widgets.get('kw')
        kw = kw_box.currentText() if isinstance(kw_box, QComboBox) and kw_box.currentText() else None
        if 'well' in t:
            if 'section' not in views:
                return self._notice('This revision offers no section view.')
            fig, spec = 'section', {'fig': 'section', 'well': t['well'], **({'kw': kw} if kw else {})}
        else:
            if 'layer_map' not in views:
                return self._notice('This revision offers no layer map.')
            layer = t['cell'][2] if 'cell' in t else t['layer']
            fig, spec = 'layer_map', {'fig': 'layer_map', 'layer': layer, **({'kw': kw} if kw else {})}
        self._building_controls = True
        self.view_combo.setCurrentText(fig)
        self._building_controls = False
        self._rebuild_view_controls()
        self._restore_controls(self._checked_selection(spec, self._meta or {}, False, "Finding's place not shown"))
        well_box = self._arg_widgets.get('well')
        if 'well' in t and isinstance(well_box, QComboBox):       # a section's well is not restored by mode alone
            self._building_controls = True
            well_box.setCurrentIndex(max(0, well_box.findText(t['well'])))
            self._building_controls = False
        finding = self._finding

        def pin():                                          # #214: once the view asked for is shown
            if self._finding is not finding:
                return
            if 'cell' in t:
                i, j, k = t['cell']
                anchor = {'cell': [i, j, k], **({'kw': kw} if kw else {})}
                label = f'cell {i},{j},{k}' + (f' {kw}' if kw else '')
                self._set_anchor(anchor, label)
                self._pinned = {'label': label, 'anchor': anchor, 'figure': fig,
                                'source': (f"ARSNT geometry flag {(self._finding or {}).get('check')} (Core)"
                                           if (self._finding or {}).get('geometry_flag') else
                                           f'ARSNT QC finding {self._finding_key(self._finding or {})} (Core)')}
                self._show_cell_actions(anchor)                     # IJK only: the record carries no values
        self._fetch_and_render_view(after=pin)

    def _overlay_points(self, fig: dict, spec: dict) -> tuple[list, list, str]:
        """Positions of the finding's listed cells on Core's own figure: its heatmap's cell-centre coordinates.
        Nothing is placed where the figure gives no position per cell."""
        cells = [t['cell'] for t in self._finding_targets if 'cell' in t]
        if not cells or not fig or not spec:
            return [], [], ''
        grid = (self._meta or {}).get('grid') or []
        if len(grid) < 3:
            return [], [], ''
        nx, ny, nz = (int(v) for v in grid[:3])
        name = spec.get('fig')
        if name == 'layer_map' and spec.get('axes') == 'map':     # #208 D6: Core's mesh has no position per cell
            return [], [], 'cells are marked on layer maps on cell indices'
        role = {'layer_map': 'layer', 'section': 'section'}.get(name)
        trace = next((t for t in fig.get('data') or [] if (t.get('meta') or {}).get('role') == role), None) \
            if role else None
        if trace is None:
            return [], [], 'cells are marked on layer maps and by-layer sections'
        tx, ty = list(trace.get('x') or []), list(trace.get('y') or [])
        if name == 'layer_map':
            if len(tx) != nx or len(ty) != ny:
                return [], [], "Core's map gives no position per cell; cells not marked"
            pts = [(tx[i - 1], ty[j - 1]) for i, j, k in cells if k == spec.get('layer')]
            where = f"layer {spec.get('layer')}"
        else:
            if ty != list(range(1, nz + 1)) or not spec.get('cell'):
                return [], [], 'cells are marked on by-layer sections through a cell'
            ci, cj = spec['cell']
            if spec.get('along') == 'x':
                if len(tx) != nx:
                    return [], [], "Core's section gives no position per cell; cells not marked"
                pts = [(tx[i - 1], k) for i, j, k in cells if j == cj]
                where = f'row J {cj}'
            else:
                if len(tx) != ny:
                    return [], [], "Core's section gives no position per cell; cells not marked"
                pts = [(tx[j - 1], k) for i, j, k in cells if i == ci]
                where = f'column I {ci}'
        shown = len(pts)
        note = f'{shown} of the listed cells on {where}' if shown else f'none of the listed cells on {where}'
        return [p[0] for p in pts], [p[1] for p in pts], note

    def _draw_core_figure(self):
        """Core's figure, with the selected finding's cells marked over it (Studio's overlay: no role, so a click
        there still reaches Core's own trace)."""
        if self._core_figure is None:
            return
        xs, ys, note = self._overlay_points(self._core_figure, self._current_spec or {})
        fig = self._core_figure
        if xs:
            fig = {**fig, 'data': list(fig.get('data') or []) + [{
                'type': 'scatter', 'mode': 'markers', 'x': xs, 'y': ys, 'showlegend': False, 'hoverinfo': 'skip',
                'name': 'finding cells', 'marker': {'size': 14, 'color': '#ff1744'},
                'meta': {'studio_overlay': 'finding_cells'}}]}
        self.canvas.set_figure(fig)
        if self._finding is not None:
            self._update_finding_label(note)

    def _on_canvas_clicked(self, role: str, point: dict):
        if self._client is None or not self._current_spec:
            return
        if role == 'faults':                       # #202 D2: Core gives a fault no anchor; its own hover text
            self._notice(f"Fault: {point.get('text') or 'no description from Core'} (nothing pinned)")
            return
        if {'session', 'view'} & set(self._core_pending):    # #214 D3: the picture shown is about to change
            return
        client, spec = self._client, dict(self._current_spec)
        self._ask_core('locate', lambda: client.locate(spec, role, point),
                       lambda res, exc: self._located(spec, role, res, exc), label='the point clicked')

    def _located(self, spec: dict, role: str, res, exc):
        if spec != self._current_spec:
            return                                          # another picture since the click
        if exc is not None:
            if not isinstance(exc, ReviewClientError):
                raise exc
            if role == 'cells':                        # Core refused a crossplot point (#502): say why, pin nothing
                self._notice(f'Core did not locate that point: {exc}')
            return
        if 'comment' in res and 'anchor' not in res:          # a comment pin Core drew (M0D.2)
            if not self.select_comment(res['comment']):
                self._notice(f"Comment #{res['comment']} is not listed for this model.")
            return
        if role == 'volumes' and not res.get('anchor'):       # a region bar: Core has no region anchor (#504)
            self._notice('Core gives no anchor for a region bar: nothing pinned.')
            return
        if 'anchor' in res:
            describe = res.get('describe')
            label = res.get('label') or (describe if isinstance(describe, str) else '') or str(res['anchor'])
            self._set_anchor(res['anchor'], label)
            self._pinned = {'label': label, 'anchor': res['anchor'], 'figure': self.view_combo.currentText(),
                            'source': 'ARSNT review workbench (Core locate)'}
            if describe and describe != label:
                self._pinned['values'] = describe        # Core's values for the point, kept with its label (#59)
            self._show_cell_actions(res['anchor'], describe if isinstance(describe, dict) else None)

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
        self._show_cell_actions(None)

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
        self._findings_error = dec.get('findings_error') or ''
        try:
            found = parse_findings(dec.get('findings') or []) if status == 'qc_ready' else []
        except ValueError as exc:
            found, self._findings_error = [], str(exc)
        self.justify_form.show_findings(found)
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
        lines = [f'⚠ {self._findings_error}'] if self._findings_error else []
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
        self.justify_form.set_editable(ready)
        confirm_ok = ready and (self.confirm_input.text().strip() == (dec.get('confirm_text') or ''))
        has_blockers = bool(dec.get('blockers'))
        has_reason = bool(self.decision_comment.text().strip())
        self.approve_btn.setEnabled(confirm_ok and not has_blockers and (board is None or board.approve)
                                    and not self._findings_error and self.justify_form.complete())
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
                justifications=self.justify_form.justifications() if action == 'approve' else None,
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
            other = self._comment_revision_note(c)
            vals = [str(c.get('id', '')) + (f" (v{c.get('version')})" if other else ''), str(c.get('severity', '')),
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
        self._describe_comment_view(c)
        self._update_buttons()

    # ------------------------------------------------------------ comment <-> view (M0D.2, #135)
    _NO_PLACE = ('finding', 'text')

    def _comment_by_id(self, comment_id) -> dict | None:
        return next((c for c in self._comments if str(c.get('id')) == str(comment_id)), None)

    def _comment_revision_note(self, c: dict) -> str | None:
        """None when the comment was made on the revision shown, else what to say about it."""
        vid = c.get('version_id')
        if vid is None or self._version_id is None or int(vid) == int(self._version_id):
            return None
        shown = (self._meta or {}).get('version', '?')
        return f"Made on v{c.get('version', '?')}; this is v{shown}"

    def _comment_view_spec(self, c: dict | None) -> tuple[dict | None, str]:
        """The stored view to open, or None with the reason there is none."""
        if not c:
            return None, ''
        view, anchor = c.get('view'), c.get('anchor') or {}
        if not isinstance(view, dict) or not view.get('fig'):
            if any(k in anchor for k in self._NO_PLACE):
                return None, 'About a QC finding or free text: no view to open.'
            return None, 'No view was stored with this comment.'
        if view['fig'] not in ((self._meta or {}).get('views') or []):
            return None, f"Made on the {view['fig']} view, which this revision does not offer."
        return view, ''

    def _describe_comment_view(self, c: dict | None):
        view, why = self._comment_view_spec(c)
        note = self._comment_revision_note(c) if c else None
        text = why or (f"Made on {view['fig']} · {c.get('label') or 'general'}" if view else '')
        if note and c:
            text = f'{note}. ' + (text or '')
        self.comment_view_label.setText(text.strip())
        connected = self._client is not None
        self.show_comment_btn.setVisible(c is not None)
        self.show_comment_btn.setEnabled(connected and view is not None)
        self.open_comment_rev_btn.setVisible(bool(note))
        self.open_comment_rev_btn.setText(f"Open v{c.get('version', '?')}" if note else 'Open its revision')
        self.open_comment_rev_btn.setEnabled(connected and bool(note) and self._active)

    def select_comment(self, comment_id) -> bool:
        for r, c in enumerate(self._comments):
            if str(c.get('id')) == str(comment_id):
                self.comments_table.selectRow(r)
                self.comments_table.scrollToItem(self.comments_table.item(r, 0))
                return True
        return False

    def show_comment_on_view(self, c: dict | None):
        """The view the comment was made on, as Core stored it, on the revision shown; its anchor pinned.
        What this revision lacks is said, never clamped; nothing is inferred from the comment."""
        view, why = self._comment_view_spec(c)
        if self._client is None or view is None:
            if why:
                self._notice(why)
            return
        note = self._comment_revision_note(c)
        spec = {k: v for k, v in view.items() if k not in ('version_id', 'preview_id')}
        self._building_controls = True
        self.view_combo.setCurrentText(spec['fig'])
        self._building_controls = False
        self._rebuild_view_controls()
        lead = f"Comment #{c.get('id')}'s view not fully shown" + (f' ({note})' if note else '')
        self._restore_controls(self._checked_selection(spec, self._meta or {}, bool(note), lead))
        kept_notice = self.selection_notice.text()

        def then():                                         # #214: once the comment's view is shown
            if not self.selection_notice.text() and kept_notice:
                self._notice(kept_notice)
            if note and not kept_notice:
                self._notice(f"{note}: comment #{c.get('id')} is shown on this revision's data.")
            anchor = dict(c.get('anchor') or {})
            if not anchor or any(k in anchor for k in self._NO_PLACE):
                self.clear_anchor()
                return
            grid = (self._meta or {}).get('grid') or []
            cell = anchor.get('cell')
            if cell and len(grid) >= 3 and not all(1 <= int(cell[n]) <= int(grid[n]) for n in range(3)):
                self.clear_anchor()
                self._notice(f"Comment #{c.get('id')}'s cell ({', '.join(map(str, cell))}) is outside the grid of "
                             f"this revision ({' x '.join(map(str, grid[:3]))}); not pinned.")
                return
            label = c.get('label') or str(anchor)
            self._set_anchor(anchor, label)
            self._pinned = {'label': label, 'anchor': anchor, 'figure': spec['fig'], 'comment': c.get('id'),
                            'source': f"ARSNT review comment #{c.get('id')} (Core)"}
            self._show_cell_actions(anchor)                         # IJK only: the comment carries no values
        self._fetch_and_render_view(after=then)

    def open_comment_revision(self):
        """Load the revision the selected comment was made on, through the normal load path, then show it."""
        c = self._selected_comment()
        meta = self._meta or {}
        if c is None or not self._comment_revision_note(c) or not self._active:
            return
        kind, vid = meta.get('kind', ''), int(c['version_id'])
        if not self.select_model_version(kind, vid):
            self._notice(f"v{c.get('version', '?')} is not in Studio's model list; refresh the study first.")
            return
        self._pending_cell = None
        self._pending_comment = (kind, vid, c.get('id'))
        self._emit_open_selected()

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
        self.stored_well_btn.setEnabled(self._active and has_model and row['kind'] == 'well'
                                        and not (self._stored_visible and self.stored_well.loading))
        self.stored_fluid_btn.setVisible(not has_model or row['kind'] not in ('res', 'well'))
        self.stored_rock_btn.setVisible(has_model and row['kind'] == 'res')
        self.stored_well_btn.setVisible(has_model and row['kind'] == 'well')
        self.resinsight_btn.setEnabled(self._active and self._resinsight_target() is not None)
        self.ask_ai_btn.setEnabled(self._active and connected)
        if self._stored_visible:
            self.refresh_btn.setEnabled(self._active and self._active_stored().target is not None and
                                        not self._active_stored().loading)
            self.reset_zoom_btn.setEnabled(self._active_stored().target is not None and not self._active_stored().loading)
        else:
            self.refresh_btn.setEnabled(connected)
            self.reset_zoom_btn.setEnabled(connected and self.viz_stack.currentWidget() is self.canvas)
        contextual = self._stored_visible and self._active_stored() in (self.stored_fluid, self.stored_init)
        self.stored_decision_bar.setVisible(contextual)
        self.stored_approve_btn.setText('Accept initial state…' if contextual and
                                       self._active_stored() is self.stored_init else 'Approve…')
        loaded = self.stored_decision_identity() is not None
        for button, reject in ((self.stored_approve_btn, False), (self.stored_reject_btn, True)):
            why = (self.stored_review_guard(reject) if loaded and self.stored_review_guard is not None
                   else 'Load current engineering evidence for a waiting human decision.')
            button.setEnabled(loaded and not why)
            button.setToolTip(why or 'Open the exact-target human decision dialog; nothing is recorded yet.')
        self.stop_btn.setEnabled(self._stored_visible or connected or self.server.is_running)
        self.post_comment_btn.setEnabled(connected and bool(self.comment_input.text().strip()))
        self.comment_input.setEnabled(connected)
        self.severity_combo.setEnabled(connected)
        has_comment = self._selected_comment() is not None
        self.reply_input.setEnabled(connected and has_comment)
        self.reply_btn.setEnabled(connected and has_comment and bool(self.reply_input.text().strip()))
