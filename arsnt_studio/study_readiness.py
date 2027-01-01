"""A study's readiness by engineering component (#284, M0A), as Core gives it (agugun/arsnt#660).

Core decides each component's status (Geological, Fluid, Rock, Well and the Reservoir case) from the states it
keeps; Studio shows it and adds no rule of its own (D1). The next action is Core's text,
to copy, and *Show evidence* opens a page that already holds the evidence (D3-D4). "In use" is the version, deck and
run the study has adopted, as Core reports it (#288, agugun/arsnt#680); an older Core doesn't report it.
"""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader, declared as option_declared
from . import adoption
from .theme import make_icon

COMMAND = 'study readiness'
SCHEMA = {'name': 'arsnt.study_readiness', 'version': 1}
STATUSES = ('not_started', 'in_progress', 'ready_for_review', 'accepted', 'needs_attention')
COMPONENTS = ('geo', 'fluid', 'res', 'well')
REQUIRED_FIELDS = {'schema', 'study', 'statuses', 'components', 'reservoir', 'engineering_acceptance'}
NOT_PROVIDED = 'not provided by this Core version'
NOT_REPORTED = 'not reported'
BASELINE_TIP = 'The study keeps using this until the new one is adopted (arsnt study adopt).'
ICONS = {s: f'status_{s}' for s in STATUSES}       # D5: an icon per status beside its label, no row colour


def status_icon(status: str) -> QIcon:
    """The status's icon, with a white variant for a selected row (the default blue vanishes on the highlight)."""
    icon = make_icon(ICONS[status])
    icon.addPixmap(make_icon(ICONS[status], '#FFFFFF').pixmap(QSize(16, 16)), QIcon.Selected)
    return icon


def _require(ok: bool, what: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported study readiness: {what}')


def declared(contract: dict | None) -> bool:
    """Whether Core declares `study readiness` with JSON output (D6: an older Core doesn't)."""
    command = ((contract or {}).get('commands') or {}).get(COMMAND)
    return isinstance(command, dict) and '--json' in (command.get('args') or '')


def _version(v, what: str) -> None:
    if v is None:
        return
    _require(isinstance(v, dict) and type(v.get('version_id')) is int and isinstance(v.get('status'), str),
             f'{what} must be null or a version with version_id and status')


def _row(c, what: str) -> None:
    _require(isinstance(c, dict), f'{what} must be an object')
    _require(c.get('status') in STATUSES, f'{what} has an unknown status')
    _require(isinstance(c.get('label'), str) and isinstance(c.get('reason'), str)
             and isinstance(c.get('name'), str), f'{what} needs label, reason and name')
    _require(c.get('next_action') is None or isinstance(c['next_action'], str),
             f'{what} next_action must be text or null')
    _require(isinstance(c.get('detail'), dict), f'{what} detail must be an object')


def _adopted(c: dict, what: str, key: str) -> None:
    """`adopted` is optional (#288 D3: an older Core has none); when given it is null or names what is in use."""
    if 'adopted' not in c or c['adopted'] is None:
        return
    a = c['adopted']
    _require(isinstance(a, dict) and type(a.get(key)) is int and isinstance(a.get('current', True), bool),
             f'{what} adopted must be null or an object with an integer {key}')
    _require(a.get('run_id') is None or type(a['run_id']) is int, f'{what} adopted run_id must be an integer')


def parse(stdout: str, code: int, study: str, stderr: str = '') -> dict:
    """Validate and return Core's `arsnt.study_readiness` v1 payload."""
    if code != 0:
        raise ValueError(f'Core refused study readiness (exit {code}): '
                         f'{stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        data = json.loads(stdout)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported study readiness: malformed JSON ({exc})') from None
    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing fields: {", ".join(missing)}')
    _require(data.get('schema') == SCHEMA, 'unsupported schema or version')
    _require(data.get('study') == study, f'study mismatch (expected {study})')
    comps = data.get('components')
    _require(isinstance(comps, list) and [c.get('component') if isinstance(c, dict) else None for c in comps]
             == list(COMPONENTS), 'components must be geo, fluid, res and well, in that order')
    for c in comps:
        _row(c, f"component {c['component']}")
        _version(c.get('latest'), f"{c['component']} latest")
        _version(c.get('latest_approved'), f"{c['component']} latest_approved")
        _adopted(c, f"{c['component']}", 'version_id')
    res = data.get('reservoir')
    _row(res, 'reservoir')
    _adopted(res, 'reservoir', 'deck_id')
    deck = res.get('deck')
    _require(deck is None or (isinstance(deck, dict) and type(deck.get('id')) is int),
             'reservoir deck must be null or an object with an integer id')
    counts = data.get('statuses')
    _require(isinstance(counts, list) and all(isinstance(s, dict) and s.get('status') in STATUSES
                                              and type(s.get('count')) is int for s in counts),
             'statuses must be a list of status counts')
    ea = data.get('engineering_acceptance')
    _require(isinstance(ea, dict) and isinstance(ea.get('state'), str), 'engineering_acceptance must be an object')
    return data


def rows(data: dict) -> list[dict]:
    """The five rows, components then the Reservoir case."""
    return [*data['components'], data['reservoir']]


def version_text(v) -> str:
    return '—' if v is None else f"v{v.get('version')} ({v['status']}, ID {v['version_id']})"


def latest_text(row: dict) -> tuple[str, str]:
    """(latest, latest approved) as shown; for the Reservoir case, the deck and its initialization."""
    if row.get('component') == 'reservoir':
        deck = row.get('deck')
        if deck is None:
            return '—', '—'
        init = (row.get('detail') or {}).get('initialization')
        return f"deck {deck['id']} ({deck['status']})", f'initialization: {init}' if init else '—'
    return version_text(row.get('latest')), version_text(row.get('latest_approved'))


def in_use_text(row: dict) -> tuple[str, str]:
    """(text, tooltip) of what the study uses (#288): a component's adopted version, the Reservoir case's deck and
    run; '(baseline)' while it is kept for a replacement still to be adopted."""
    if 'adopted' not in row:
        return NOT_REPORTED, 'This Core version does not report which version the study uses.'
    a = row['adopted']
    if a is None:
        return '—', 'Nothing adopted yet: approving the first version (or accepting the deck) adopts it.'
    if row.get('component') == 'reservoir':
        text = f"deck {a['deck_id']}" + (f", run {a['run_id']}" if a.get('run_id') is not None else '')
    else:
        text = f"v{a.get('version')} (ID {a['version_id']})"
    if a.get('current') is False:
        return f'{text} (baseline)', BASELINE_TIP
    return text, 'What the study uses.'


def counts_text(data: dict) -> str:
    return ' · '.join(f"{s.get('label') or s['status']}: {s['count']}" for s in data['statuses'])


def evidence_target(row: dict) -> tuple | None:
    """Where the evidence already is (D4): ('init', deck_id) for the Reservoir case, (kind, version_id) for a
    component's latest version; None when there is nothing yet."""
    if row.get('component') == 'reservoir':
        deck = row.get('deck')
        return ('init', deck['id']) if deck else None
    v = row.get('latest')
    return (row['component'], v['version_id']) if v else None


class _Signals(QObject):
    finished = Signal(int, object, str)
    guarded_adoption = Signal(int, bool)


class ReadStudyReadiness(QRunnable):
    """Core's read, on a worker with its own reader."""

    def __init__(self, generation: int, connection: Connection, study: str):
        super().__init__()
        self.generation, self.connection, self.study = generation, connection, study
        self.signals = _Signals()

    def run(self):
        try:
            reader = StudyReader(self.connection)
            data = reader.read_study_readiness(self.study)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.guarded_adoption.emit(self.generation, all(
                option_declared(reader.contract, 'study adopt', option) for option in adoption.OPTIONS))
            self.signals.finished.emit(self.generation, data, '')


COLUMNS = ['Component', 'Status', 'Reason', 'Latest', 'Latest approved', 'In use', 'Next action']
IN_USE = COLUMNS.index('In use')


class StudyReadinessPage(QWidget):
    """The Readiness page: one row per component, Core's status, reason and next action (#284)."""

    evidence_requested = Signal(object)          # evidence_target(row)
    adoption_requested = Signal()
    joint_review_requested = Signal()            # opens the same human review dialog as Reviews

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._data: dict | None = None
        self._loading = False
        self._guarded_adoption = False
        self._adoption_active = False
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(6)
        self.state_label = QLabel('Select a study to see its readiness.')
        self.state_label.setWordWrap(True)
        box.addWidget(self.state_label)
        self.counts_label = QLabel('')
        box.addWidget(self.counts_label)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setColumnCount(len(COLUMNS))
        self.tree.setHeaderLabels(COLUMNS)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(True)
        self.tree.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.tree.itemDoubleClicked.connect(lambda *_: self.show_evidence())
        box.addWidget(self.tree, 1)
        bar = QHBoxLayout()
        self.copy_btn = QPushButton('Copy command')
        self.copy_btn.setToolTip("Copy Core's next action for the selected component, to run in a terminal")
        self.copy_btn.clicked.connect(self.copy_command)
        self.evidence_btn = QPushButton('Show evidence')
        self.evidence_btn.setToolTip('Open the page that holds the selected component\'s evidence')
        self.evidence_btn.clicked.connect(self.show_evidence)
        bar.addWidget(self.copy_btn)
        bar.addWidget(self.evidence_btn)
        self.joint_review_btn = QPushButton('Approve together…')
        self.joint_review_btn.setEnabled(False)
        self.joint_review_btn.setToolTip('Choose waiting model revisions for one human, all-or-none Core approval')
        self.joint_review_btn.clicked.connect(self.joint_review_requested.emit)
        bar.addWidget(self.joint_review_btn)
        self.adopt_btn = QPushButton('Update study baseline…')
        self.adopt_btn.setToolTip('Explicitly replace the adopted revision using guarded Core adoption')
        self.adopt_btn.clicked.connect(self.adoption_requested.emit)
        bar.addWidget(self.adopt_btn)
        bar.addStretch(1)
        box.addLayout(bar)
        self.note_label = QLabel('')
        self.note_label.setWordWrap(True)
        self.note_label.setObjectName('sectionHint')
        box.addWidget(self.note_label)
        self._update_buttons()

    def clear(self, message: str = 'Select a study to see its readiness.') -> None:
        self._data = None
        self._loading = False
        self._guarded_adoption = False
        self.tree.clear()
        self.counts_label.setText('')
        self.note_label.setText('')
        self.state_label.setText(message)
        self._update_buttons()

    def set_loading(self, study: str) -> None:
        self._loading = True
        self._guarded_adoption = False
        self._update_buttons()
        self.state_label.setText(f'{study}: reading readiness from Core…')

    def set_error(self, message: str) -> None:
        self.clear(f'Readiness unavailable: {message}')

    def set_not_provided(self) -> None:
        self.clear(f'Study readiness: {NOT_PROVIDED}. The Workflow page shows the study\'s tasks.')

    def set_data(self, data: dict) -> None:
        self._data = data
        self._loading = False
        self.tree.clear()
        for row in rows(data):
            latest, approved = latest_text(row)
            in_use, tip = in_use_text(row)
            item = QTreeWidgetItem(self.tree, [row['name'], row['label'], row['reason'], latest, approved, in_use,
                                               row.get('next_action') or '—'])
            item.setToolTip(IN_USE, tip)
            item.setIcon(1, status_icon(row['status']))
            item.setData(0, Qt.UserRole, row)
        self.state_label.setText(data.get('spoken_summary') or f"Study {data['study']}")
        self.counts_label.setText(counts_text(data))
        self.note_label.setText(data['engineering_acceptance'].get('message') or '')
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self._update_buttons()

    def selected_row(self) -> dict | None:
        item = self.tree.currentItem()
        return item.data(0, Qt.UserRole) if item is not None else None

    def select_component(self, component: str) -> bool:
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item.data(0, Qt.UserRole).get('component') == component:
                self.tree.setCurrentItem(item)
                return True
        return False

    def _update_buttons(self) -> None:
        row = self.selected_row()
        self.copy_btn.setEnabled(bool(row and row.get('next_action')))
        self.evidence_btn.setEnabled(bool(row and evidence_target(row)))
        self.adopt_btn.setEnabled(bool(self.adoption_observation()))
        self.adopt_btn.setToolTip('Explicitly replace the adopted revision using guarded Core adoption'
                                  if self._guarded_adoption else
                                  'Guarded adoption requires a compatible Core and refreshed Readiness.')

    def set_adoption_capability(self, supported: bool) -> None:
        self._guarded_adoption = supported
        self._update_buttons()

    def set_adoption_active(self, active: bool) -> None:
        self._adoption_active = active
        self._update_buttons()

    def adoption_observation(self):
        row = self.selected_row()
        if (self._adoption_active and self._guarded_adoption and not self._loading
                and self._data is not None and adoption.candidate(row)):
            return self._data, row
        return None

    def copy_command(self) -> None:
        row = self.selected_row()
        if row and row.get('next_action'):
            QApplication.clipboard().setText(row['next_action'])

    def show_evidence(self) -> None:
        row = self.selected_row()
        target = evidence_target(row) if row else None
        if target is not None:
            self.evidence_requested.emit(target)
