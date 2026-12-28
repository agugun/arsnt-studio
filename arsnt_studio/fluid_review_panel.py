"""Presentation-only native fluid engineering review (#237).

A controller supplies validated Core summary data and prepares selected evidence
off-thread. The panel has no Core, database, policy or approval authority.
"""
from __future__ import annotations

from dataclasses import dataclass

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


class FindingRows(QAbstractTableModel):
    HEADERS = ('Scope', 'Finding', 'Category', 'Severity', 'Outcome', 'Reason')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def replace(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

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
                  assessment['reason'].replace('_', ' '))
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return values[index.column()]
        return None


class FluidReviewPanel(QWidget):
    """Inspect one validated summary; evidence replies are selection-bound."""
    evidence_requested = Signal(object)  # EvidenceRequest; controller owns worker

    def __init__(self, parent=None):
        super().__init__(parent)
        self._summary = None
        self._all = []
        self._generation = 0
        self._pending = None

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
        self.model = FindingRows(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((175, 305, 130, 100, 130, 200)):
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
        self.evidence.clear()
        self.curve_view.replace(None)
        self.evidence_tabs.setCurrentIndex(0)
        self.evidence_tabs.setTabEnabled(1, False)
        self.inspect.setEnabled(False)

    def clear(self, message='No consolidated fluid review loaded.'):
        """Invalidate every pending result when the model/workspace changes."""
        self._summary = None
        self._all = []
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
        self.evidence.setPlainText(f'Evidence unavailable: {error}' if error else text)
        if not error and curve is not None:
            self.curve_view.replace(curve)
            self.evidence_tabs.setTabEnabled(1, True)
            self.evidence_tabs.setCurrentIndex(1)
        elif not error and request.scope == 'fluid.stored_curves.preview':
            self.evidence.setPlainText('Curve plot unavailable for this evidence; raw evidence follows.\n\n' + text)
        return True
