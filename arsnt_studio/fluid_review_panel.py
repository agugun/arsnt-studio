"""Presentation-only native fluid engineering review (#237).

A controller supplies validated Core summary data and prepares selected evidence
off-thread. The panel has no Core, database, policy or approval authority.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel,
    QPlainTextEdit, QPushButton, QSplitter, QTableView, QTabWidget, QVBoxLayout, QWidget,
)


from .fluid_review_curve import CurveEvidenceView


SCOPE_LABELS = {
    'fluid.stored_presence_numeric.preview': 'Table completeness & values',
    'fluid.stored_curves.preview': 'PVT curves',
    'fluid.stored_region_depth.preview': 'Regions & depth',
    'fluid.stored_pvtg_structure.preview': 'PVTG structure',
    'fluid.stored_plausibility.preview': 'Physical plausibility',
    'fluid.captured_lab_fit_diagnostic.preview': 'Laboratory diagnostics',
}
OUTCOME_LABELS = {
    'pass': 'Pass', 'fail': 'Fail', 'material_warning': 'Material warning',
    'advisory': 'Advisory', 'not_evaluated': 'Not evaluated', 'not_applicable': 'Not applicable',
}


def _label(text=''):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


@dataclass(frozen=True)
class EvidenceRequest:
    generation: int
    version_id: int
    review_id: str
    revision_sha256: str
    inventory_sha256: str
    scope: str
    rule_id: str
    finding_sha256: str
    evidence_refs: tuple[tuple[str, str, str], ...]  # source, SHA-256, JSON Pointer


@dataclass(frozen=True)
class WarningDraft:
    """Local confirmed intent, not a Core acknowledgment or decision."""
    evidence: EvidenceRequest
    justification: str
    confirmed: bool = field(default=True, init=False)


class FindingRows(QAbstractTableModel):
    HEADERS = ('Scope', 'Finding', 'Category', 'Severity', 'Outcome', 'Reason', 'Justification')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.draft_keys = set()

    def replace(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def set_draft_keys(self, keys):
        self.draft_keys = set(keys)
        if self.rows:
            column = len(self.HEADERS) - 1
            self.dataChanged.emit(self.index(0, column), self.index(len(self.rows) - 1, column),
                                  [Qt.DisplayRole, Qt.ToolTipRole])

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal and 0 <= section < len(self.HEADERS):
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows) or not 0 <= index.column() < len(self.HEADERS):
            return None
        scope, finding = self.rows[index.row()]
        assessment, rule = finding['assessment'], finding['rule']
        values = (SCOPE_LABELS.get(scope, scope), rule['description'], assessment['category'].replace('_', ' ').capitalize(),
                  assessment['severity'].capitalize(),
                  OUTCOME_LABELS.get(assessment['outcome'], assessment['outcome']),
                  assessment['reason'].replace('_', ' '),
                  'Draft saved' if (scope, assessment['finding_sha256']) in self.draft_keys else '')
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return values[index.column()]
        return None


class FluidReviewPanel(QWidget):
    """Inspect one validated summary; evidence replies are selection-bound."""
    evidence_requested = Signal(object)  # EvidenceRequest; controller owns worker
    readiness_changed = Signal()  # saved intents, edit state or refusal may have changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self._summary = None
        self._all = []
        self._generation = 0
        self._pending = None
        self._verified_request = None
        self._drafts = {}
        self._drafts_refused = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.context = _label('No consolidated fluid review loaded.')
        self.context.setStyleSheet('font-weight: 700;')
        root.addWidget(self.context)
        self.status = _label('Engineering acceptance not evaluated.')
        root.addWidget(self.status)
        self.scope_status = _label()
        root.addWidget(self.scope_status)

        controls = QHBoxLayout()
        controls.addWidget(QLabel('Scope:'))
        self.scope_filter = QComboBox()
        self.scope_filter.addItem('All scopes', None)
        controls.addWidget(self.scope_filter, 1)
        controls.addWidget(QLabel('Findings:'))
        self.outcome_filter = QComboBox()
        for label, key in (('All findings', 'all'), ('Needs attention', 'blocker'),
                           ('Mandatory failures', 'mandatory_fail'), ('Material warnings', 'material_warning'),
                           ('Not evaluated', 'not_evaluated'), ('Advisory', 'advisory'), ('Pass', 'pass'),
                           ('Not applicable', 'not_applicable')):
            self.outcome_filter.addItem(label, key)
        controls.addWidget(self.outcome_filter, 1)
        root.addLayout(controls)

        self.count = _label()
        root.addWidget(self.count)
        self.draft_count = _label()
        root.addWidget(self.draft_count)
        self.model = FindingRows(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((175, 305, 130, 100, 130, 200, 120)):
            self.table.setColumnWidth(column, width)

        details = QWidget()
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        self.selection = _label('Select a finding to inspect its evidence.')
        detail_layout.addWidget(self.selection)
        self.inspect = QPushButton('Inspect evidence')
        self.inspect.setEnabled(False)
        self.inspect.clicked.connect(self._request)
        detail_layout.addWidget(self.inspect, 0, Qt.AlignLeft)
        self.evidence = QPlainTextEdit()
        self.evidence.setReadOnly(True)
        self.evidence.setPlaceholderText('Evidence details appear here.')
        self.evidence_tabs = QTabWidget()
        self.evidence_tabs.addTab(self.evidence, 'Raw evidence')
        self.curve_view = CurveEvidenceView(self)
        self.evidence_tabs.addTab(self.curve_view, 'Curve evidence')
        self.evidence_tabs.setTabEnabled(1, False)
        self.warning_tab = QWidget()
        warning_layout = QVBoxLayout(self.warning_tab)
        self.draft_note = _label()
        warning_layout.addWidget(self.draft_note)
        self.justification = QPlainTextEdit()
        self.justification.setPlaceholderText('Enter the engineering reason for accepting this warning…')
        warning_layout.addWidget(self.justification, 1)
        draft_actions = QHBoxLayout()
        self.save_draft = QPushButton('Save draft justification')
        self.remove_draft = QPushButton('Remove draft')
        draft_actions.addWidget(self.save_draft)
        draft_actions.addWidget(self.remove_draft)
        draft_actions.addStretch(1)
        warning_layout.addLayout(draft_actions)
        self.evidence_tabs.addTab(self.warning_tab, 'Warning justification')
        self.justification.textChanged.connect(self._draft_buttons)
        self.save_draft.clicked.connect(self._save_draft)
        self.remove_draft.clicked.connect(self._remove_draft)
        detail_layout.addWidget(self.evidence_tabs, 1)
        splitter = QSplitter(Qt.Vertical)
        splitter.addWidget(self.table)
        splitter.addWidget(details)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        self.scope_filter.currentIndexChanged.connect(self._filter)
        self.outcome_filter.currentIndexChanged.connect(self._filter)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.clear()

    def _invalidate_evidence(self):
        self._generation += 1
        self._pending = None
        self._verified_request = None
        self.evidence.clear()
        self.curve_view.replace(None)
        self.evidence_tabs.setCurrentIndex(0)
        self.evidence_tabs.setTabEnabled(1, False)
        self.inspect.setEnabled(False)

    def clear(self, message='No consolidated fluid review loaded.'):
        """Invalidate every pending result when the model/workspace changes."""
        self._summary = None
        self._all = []
        self._drafts.clear()
        self._drafts_refused = False
        self._invalidate_evidence()
        self.model.replace([])
        self.scope_filter.blockSignals(True)
        self.scope_filter.clear()
        self.scope_filter.addItem('All scopes', None)
        self.scope_filter.blockSignals(False)
        self.outcome_filter.setCurrentIndex(0)
        self.context.setText(message)
        self.status.setText('Engineering acceptance not evaluated.')
        self.scope_status.clear()
        self.scope_status.hide()
        self.count.clear()
        self.selection.setText('Select a finding to inspect its evidence.')
        self._sync_draft()

    def set_summary(self, summary):
        """Controller must supply a validated draft-only version-1 summary."""
        self.clear()
        inventory = summary['inventory']
        if inventory['engineering_acceptance'] != 'not_evaluated':
            raise ValueError('Expected draft-only fluid review summary.')
        self._summary = summary
        self.context.setText(f"Fluid revision #{inventory['version_id']} · Review {inventory['review_id']}")
        scopes = inventory['scopes']
        recorded = sum(s['capture_state'] == 'recorded' for s in scopes)
        self.status.setText(f'{recorded} of {len(scopes)} scopes recorded · Engineering acceptance not evaluated.')
        exceptional = [s for s in scopes if s['capture_state'] != 'recorded']
        self.scope_status.setText(' · '.join(
            f"{SCOPE_LABELS.get(s['scope'], s['scope'])}: {s['capture_state'].replace('_', ' ')}"
            for s in exceptional))
        self.scope_status.setVisible(bool(exceptional))
        self.scope_filter.blockSignals(True)
        for scope in scopes:
            self.scope_filter.addItem(SCOPE_LABELS.get(scope['scope'], scope['scope']), scope['scope'])
            self._all.extend((scope['scope'], f) for f in scope['findings'])
        self.scope_filter.blockSignals(False)
        # Start with reported blockers, if any, while retaining an All findings
        # choice and explicit diagnostic/warning counts. No rule re-evaluation.
        if any(f['assessment']['blocker'] for _, f in self._all):
            self.outcome_filter.setCurrentIndex(self.outcome_filter.findData('blocker'))
        else:
            self._filter()
        # A finding with a Core-reported blocker is the useful initial context;
        # selection is not an engineering choice or an evidence fetch.
        if self.model.rows:
            initial = next((i for i, (_, f) in enumerate(self.model.rows) if f['assessment']['blocker']), 0)
            self.table.selectRow(initial)

    def _filter(self, *_):
        self._invalidate_evidence()
        self.table.clearSelection()
        self.table.setCurrentIndex(QModelIndex())
        scope, outcome = self.scope_filter.currentData(), self.outcome_filter.currentData()
        def matches(item):
            name, finding = item
            a = finding['assessment']
            if scope is not None and name != scope:
                return False
            if outcome == 'all':
                return True
            if outcome == 'blocker':
                return bool(a['blocker'])
            if outcome == 'mandatory_fail':
                return a['severity'] == 'mandatory' and a['outcome'] == 'fail'
            return a['outcome'] == outcome
        rows = [row for row in self._all if matches(row)]
        self.model.replace(rows)
        assessments = [f['assessment'] for _, f in self._all]
        mandatory = sum(a['severity'] == 'mandatory' and a['outcome'] == 'fail' for a in assessments)
        warnings = sum(a['outcome'] == 'material_warning' for a in assessments)
        unavailable = sum(a['outcome'] == 'not_evaluated' for a in assessments)
        self.count.setText(f'{len(rows)} of {len(self._all)} findings shown · '
                           f'{mandatory} mandatory failure{"s" if mandatory != 1 else ""} · {warnings} material warning{"s" if warnings != 1 else ""} · '
                           f'{unavailable} not evaluated' if self._summary else '')
        self.selection.setText('Select a finding to inspect its evidence.' if rows else 'No matching findings.')
        self._sync_draft()

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        if len(rows) == 1 and 0 <= rows[0].row() < len(self.model.rows):
            return self.model.rows[rows[0].row()]
        return None

    def _selection_changed(self, *_):
        self._invalidate_evidence()
        selected = self._selected()
        if selected is None:
            self.selection.setText('Select a finding to inspect its evidence.')
            self._sync_draft()
            return
        scope, finding = selected
        a = finding['assessment']
        self.selection.setText(f"{SCOPE_LABELS.get(scope, scope)} · {finding['rule']['description']}\n"
                               f"{a['severity'].capitalize()} · {OUTCOME_LABELS.get(a['outcome'], a['outcome'])}\n"
                               f"Reason: {a['reason'] or '—'} · Blocker: {a['blocker'] or '—'}\n"
                               f"Finding: {a['finding_sha256'] or 'Unavailable'}")
        refs = finding['evidence']
        self.evidence.setPlainText('\n'.join(f"{r['source']} · {r['anchor']}\nSHA-256: {r['sha256']}" for r in refs)
                                   or 'No evidence reference recorded for this finding.')
        self.inspect.setEnabled(bool(self._summary and refs and a['finding_sha256']))
        self._sync_draft()

    def _request(self):
        selected = self._selected()
        if not self._summary or selected is None or not self.inspect.isEnabled():
            return
        scope, finding = selected
        inventory = self._summary['inventory']
        self._generation += 1
        request = EvidenceRequest(
            self._generation, inventory['version_id'], inventory['review_id'], inventory['revision_sha256'],
            self._summary['inventory_sha256'], scope, finding['rule']['rule_id'],
            finding['assessment']['finding_sha256'],
            tuple((r['source'], r['sha256'], r['anchor']) for r in finding['evidence']),
        )
        self._pending = request
        self._verified_request = None
        self._sync_draft()
        self.curve_view.replace(None)
        self.evidence_tabs.setCurrentIndex(0)
        self.evidence_tabs.setTabEnabled(1, False)
        self.inspect.setEnabled(False)
        self.evidence.setPlainText('Loading selected evidence…')
        self.evidence_requested.emit(request)

    def set_evidence_result(self, request: EvidenceRequest, *, text='', error='', curve=None):
        """Accept only the pending exact request; controller prepares text off-thread."""
        if self._pending != request:
            return False
        self._pending = None
        self.inspect.setEnabled(True)
        if error:
            # A current refusal may mean the displayed inventory is stale.
            # Do not retain or prepare any intents until the next fresh review.
            self._drafts.clear()
            self._drafts_refused = True
            self._verified_request = None
        else:
            self._verified_request = request
        self._sync_draft()
        self.evidence.setPlainText(f'Evidence unavailable: {error}' if error else text)
        if not error and curve is not None:
            self.curve_view.replace(curve)
            self.evidence_tabs.setTabEnabled(1, True)
            self.evidence_tabs.setCurrentIndex(1)
        elif not error and request.scope == 'fluid.stored_curves.preview':
            self.evidence.setPlainText('Curve plot unavailable for this evidence; raw evidence follows.\n\n' + text)
        return True

    def _draft_key(self):
        """Only present Core-reported material warning intent affordances."""
        if not self._summary or self._drafts_refused:
            return None
        selected = self._selected()
        if not selected:
            return None
        scopes = self._summary['inventory']['scopes']
        if [s['scope'] for s in scopes] != list(SCOPE_LABELS) or any(s['capture_state'] != 'recorded' for s in scopes):
            return None
        scope, finding = selected
        a = finding['assessment']
        if (a['outcome'] == 'material_warning' and a['blocker'] == 'material_warning_unacknowledged'
                and a['severity'] == 'material' and a.get('acknowledged') is False
                and finding['evidence'] and a['finding_sha256']):
            return scope, a['finding_sha256']
        return None

    def _draft_verified(self, key):
        req = self._verified_request
        if key is None or req is None or not self._summary:
            return False
        inv = self._summary['inventory']
        scope, finding = self._selected()
        return (key == (req.scope, req.finding_sha256) and
                (req.version_id, req.review_id, req.revision_sha256, req.inventory_sha256) ==
                (inv['version_id'], inv['review_id'], inv['revision_sha256'], self._summary['inventory_sha256']) and
                req.rule_id == finding['rule']['rule_id'] and req.evidence_refs ==
                tuple((r['source'], r['sha256'], r['anchor']) for r in finding['evidence']))

    def warning_drafts(self):
        """Return immutable saved intents; only an explicit readiness check sends them."""
        return tuple(self._drafts[k] for k in sorted(self._drafts))

    def preflight_available(self):
        """Do not check stale evidence or silently omit an unsaved justification edit."""
        if self._summary is None or self._drafts_refused:
            return False
        key = self._draft_key()
        if not self._draft_verified(key):
            return True
        saved = self._drafts.get(key)
        return self.justification.toPlainText() == (saved.justification if saved else '')

    def _draft_buttons(self):
        key = self._draft_key()
        verified = self._draft_verified(key)
        text = self.justification.toPlainText()
        saved = self._drafts.get(key)
        self.save_draft.setEnabled(verified and bool(text.strip()) and
                                   (saved is None or text != saved.justification))
        self.remove_draft.setEnabled(saved is not None)
        prefix = ('Unsaved changes; save before checking readiness. ' if verified and
                  text != (saved.justification if saved else '')
                  else 'Draft saved for this exact finding. ' if saved else '')
        self.draft_note.setText(prefix +
            ('Save confirms only a local draft intent; the warning remains unresolved. '
             'Unsaved text is discarded when changing findings.' if verified else
             'Inspect the exact evidence before entering or editing a justification.'))
        self.readiness_changed.emit()

    def _sync_draft(self):
        key = self._draft_key()
        self.model.set_draft_keys(self._drafts)
        self.draft_count.setVisible(bool(self._summary))
        count = len(self._drafts)
        self.draft_count.setText('Draft justifications discarded after evidence refusal. Refresh review.'
                                 if self._drafts_refused else
                                 f'{count} draft warning justification{"s" if count != 1 else ""} · '
                                 'Not acknowledged. Refresh discards drafts.')
        self.evidence_tabs.setTabEnabled(2, key is not None)
        saved = self._drafts.get(key)
        self.justification.blockSignals(True)
        self.justification.setPlainText(saved.justification if saved else '')
        self.justification.blockSignals(False)
        self.justification.setEnabled(self._draft_verified(key))
        self._draft_buttons()

    def _save_draft(self):
        key = self._draft_key()
        text = self.justification.toPlainText()
        if not self._draft_verified(key) or not text.strip():
            return
        self._drafts[key] = WarningDraft(self._verified_request, text)
        self._sync_draft()

    def _remove_draft(self):
        key = self._draft_key()
        if key is not None and key in self._drafts:
            del self._drafts[key]
            self._sync_draft()
