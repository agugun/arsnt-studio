"""Read-only native stored-fluid workspace. No review/approval writer."""
from __future__ import annotations

import json
import math

from . import fluid_special as fs
from .fluid_readiness_view import ReadinessView
from .fluid_review_workspace import FluidReviewWorkspace

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit,
    QPushButton, QSplitter, QTabWidget, QTableView, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader
from . import fluid_data as fd
from .plot_canvas import NativePlotCanvas
from .fluid_lab_view import LabMatchView


def _label(text=''):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


class SourceRows(QAbstractTableModel):
    """Virtualized native table: no per-cell widget allocations for large PVT tables."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = None
        self.rows = []
        self.columns = []
        self.indices = {}
        self.evidence = {}
        self.special = False

    def replace(self, source, rows):
        self.beginResetModel()
        self.source, self.rows = source, rows
        self.columns = list(source['columns']) if source else []
        self.special = bool(source and source['table'] in fs.PLOTS)
        self.evidence = {}
        self.indices = {fd.row_key(r['ref']): i for i, r in enumerate(rows)}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns) + (len(fs.HEADERS) if self.special else 0)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal and 0 <= section < len(self.columns):
            return fd.axis_title(self.source, self.columns[section]['name'])
        if orientation == Qt.Horizontal and self.special and len(self.columns) <= section < self.columnCount():
            return fs.HEADERS[section-len(self.columns)]
        if orientation == Qt.Vertical:
            return str(section + 1)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows) or index.column() >= self.columnCount():
            return None
        row = self.rows[index.row()]
        if index.column() >= len(self.columns):
            evidence = self.evidence.get(fd.row_key(row['ref']))
            if not evidence:
                return '—' if role == Qt.DisplayRole else None
            if role == Qt.DisplayRole:
                return evidence['values'][index.column()-len(self.columns)]
            if role == Qt.ToolTipRole:
                return json.dumps(evidence['payload'],indent=2,ensure_ascii=False) if evidence['payload'] else evidence['values'][-1]
            return None
        cell = row['values'][self.columns[index.column()]['name']]
        if role == Qt.DisplayRole:
            return fd.cell_text(cell)
        if role == Qt.ToolTipRole:
            return f"{cell['kind']}: {cell['value']}\nExact row: {json.dumps(row['ref'], ensure_ascii=False)}"
        return None


    def set_evidence(self, evidence):
        self.evidence = evidence
        if self.special and self.rows:
            self.dataChanged.emit(self.index(0,len(self.columns)),
                                  self.index(len(self.rows)-1,self.columnCount()-1),
                                  [Qt.DisplayRole, Qt.ToolTipRole])


class Outcomes(QAbstractTableModel):
    HEADERS = ('Table', 'Rule', 'Result', 'Applicability', 'Reason')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        o = self.rows[index.row()]
        values = (o['scope']['table'].upper(), o['rule_id'], o['result'].replace('_', ' '),
                  o['applicability'].replace('_', ' '), o.get('reason') or '')
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return str(values[index.column()])
        return None


def _table(model):
    table = QTableView()
    table.setModel(model)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    table.horizontalHeader().setDefaultSectionSize(135)
    table.horizontalHeader().setStretchLastSection(True)
    return table


class _Signals(QObject):
    finished = Signal(int, object, str)


class _Read(QRunnable):
    def __init__(self, generation, connection, version_id):
        super().__init__()
        self.generation, self.connection, self.version_id = generation, connection, version_id
        self.signals = _Signals()

    def run(self):
        try:
            # Own reader, not the StudyReader used by the main-thread board.
            result = StudyReader(self.connection).read_fluid_qc_data(self.version_id)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, result, '')


class FluidStoredView(QWidget):
    """Exact selected revision; stale worker replies are ignored on invalidate."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._generation = 0
        self._target = None
        self._loading = False
        self._dataset = None
        self._source = None
        self._figure = None
        self._updating = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.context = _label('No stored fluid revision loaded.')
        self.context.setStyleSheet('font-weight: 700;')
        root.addWidget(self.context)
        self.message = _label('The stored view shows diagnostic evidence, not engineering acceptance.')
        root.addWidget(self.message)
        self.rollup = _label()
        root.addWidget(self.rollup)
        self.lab = _label()
        root.addWidget(self.lab)
        self.gaps = _label()
        root.addWidget(self.gaps)
        self.view_tabs = QTabWidget()
        root.addWidget(self.view_tabs, 1)
        stored = QWidget()
        stored_layout = QVBoxLayout(stored)
        stored_layout.setContentsMargins(4, 4, 4, 4)
        self.view_tabs.addTab(stored, 'Stored PVT')
        self.lab_view = LabMatchView(self)
        self.view_tabs.addTab(self.lab_view, 'Laboratory matching')
        self.review_view = FluidReviewWorkspace(self)
        self.view_tabs.addTab(self.review_view, 'Review findings')
        self.view_tabs.currentChanged.connect(self._review_visibility)
        filters = QHBoxLayout()
        self.table_combo = QComboBox()
        self.region_combo = QComboBox()
        self.branch_combo = QComboBox()
        self.property_combo = QComboBox()
        for name, combo in [('Table', self.table_combo), ('Region', self.region_combo),
                            ('Branch', self.branch_combo), ('Plot', self.property_combo)]:
            filters.addWidget(_label(name))
            combo.setMinimumContentsLength(8)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            filters.addWidget(combo, 1)
        stored_layout.addLayout(filters)
        self.table_combo.currentIndexChanged.connect(self._select_table)
        self.region_combo.currentIndexChanged.connect(self._select_region)
        self.branch_combo.currentIndexChanged.connect(self._filter)
        self.property_combo.currentIndexChanged.connect(self._draw)
        split = QSplitter(Qt.Vertical)
        self.canvas = NativePlotCanvas(self)
        self.canvas.point_clicked.connect(self._point_clicked)
        self.canvas.hover_changed.connect(self._hover)
        split.addWidget(self.canvas)
        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        self.plot_note = _label()
        bottom_layout.addWidget(self.plot_note)
        self.hover = _label('Wheel zoom · right-drag pan · click a point to inspect its source row')
        bottom_layout.addWidget(self.hover)
        self.tabs = QTabWidget()
        self.rows_model = SourceRows(self)
        self.source_table = _table(self.rows_model)
        self.source_table.selectionModel().selectionChanged.connect(self._draw)
        self.source_table.doubleClicked.connect(self._inspect_special_evidence)
        self.tabs.addTab(self.source_table, 'Source rows')
        findings = QWidget()
        fl = QVBoxLayout(findings)
        fl.setContentsMargins(0, 0, 0, 0)
        self.outcomes_model = Outcomes(self)
        self.outcomes = _table(self.outcomes_model)
        self.outcomes.selectionModel().selectionChanged.connect(self._outcome_selected)
        fl.addWidget(self.outcomes, 2)
        anchor_row = QHBoxLayout()
        self.finding_refs = QComboBox()
        self.finding_refs.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.finding_refs.setMinimumContentsLength(12)
        self.inspect_ref = QPushButton('Inspect referenced row')
        self.inspect_ref.clicked.connect(self._inspect_finding_ref)
        anchor_row.addWidget(self.finding_refs, 1)
        anchor_row.addWidget(self.inspect_ref)
        fl.addLayout(anchor_row)
        self.outcome_detail = QPlainTextEdit()
        self.outcome_detail.setReadOnly(True)
        self.outcome_detail.setPlaceholderText('Select a diagnostic to inspect its Core evidence.')
        fl.addWidget(self.outcome_detail, 1)
        self.tabs.addTab(findings, 'Core diagnostics')
        self.readiness_view = ReadinessView(self)
        self.tabs.addTab(self.readiness_view, 'Readiness evidence')
        self.readiness_view.inspect_ref.connect(self._open_source_ref)
        self.readiness_view.inspect_outcome.connect(self._open_readiness_outcome)
        self.tabs.currentChanged.connect(self._readiness_visibility)
        self._stored_filter_widgets = [filters.itemAt(i).widget() for i in range(filters.count())]
        bottom_layout.addWidget(self.tabs, 1)
        split.addWidget(bottom)
        split.setSizes([380, 260])
        stored_layout.addWidget(split, 1)
        self._clear_data()

    @property
    def target(self):
        return self._target

    @property
    def loading(self):
        return self._loading

    def set_theme(self, theme):
        self.readiness_view.canvas.set_theme(theme)
        self.readiness_view.lab_pressure.canvas.set_theme(theme)
        self.canvas.set_theme(theme)
        self.lab_view.canvas.set_theme(theme)
        self.review_view.panel.curve_view.canvas.set_theme(theme)

    def reset_zoom(self):
        if self.view_tabs.currentWidget() is self.lab_view:
            canvas = self.lab_view.canvas
        elif self.view_tabs.currentWidget() is self.review_view:
            canvas = self.review_view.panel.curve_view.canvas
        elif self.tabs.currentWidget() is self.readiness_view:
            r = self.readiness_view
            canvas = r.lab_pressure.canvas if r.pages.currentWidget() is r.lab_pressure else r.canvas
        else:
            canvas = self.canvas
        canvas.reset_view()

    def _review_visibility(self, *_):
        active = self.view_tabs.currentWidget() is self.review_view
        for widget in (self.message, self.rollup, self.lab, self.gaps):
            widget.setVisible(not active)
        if active:
            self.review_view.activate()

    def _readiness_visibility(self, *_):
        active = self.tabs.currentWidget() is self.readiness_view
        for widget in [self.canvas, self.hover, self.plot_note] + self._stored_filter_widgets:
            widget.setVisible(not active)
        self.readiness_view.canvas.set_theme(self.canvas._theme)
        self.readiness_view.lab_pressure.canvas.set_theme(self.canvas._theme)

    def _clear_data(self):
        self._updating = True
        self._dataset = self._source = self._figure = None
        for combo in (self.table_combo, self.region_combo, self.branch_combo, self.property_combo):
            combo.clear()
            combo.setEnabled(False)
        self.rows_model.replace(None, [])
        self.readiness_view.clear()
        self.tabs.setCurrentIndex(0)
        self.outcomes_model.replace([])
        self.outcome_detail.clear()
        self.finding_refs.clear()
        self.finding_refs.setEnabled(False)
        self.inspect_ref.setEnabled(False)
        self.canvas.clear('No stored plot loaded.')
        self.lab_view.clear()
        self.review_view.clear()
        self.view_tabs.setCurrentIndex(0)
        self.rollup.clear()
        self.lab.clear()
        self.gaps.clear()
        self.plot_note.clear()
        self._updating = False

    def invalidate(self, message='No stored fluid revision loaded.'):
        self._generation += 1
        self._target = None
        self._loading = False
        self._clear_data()
        self.context.setText(message)
        self.message.setText('Read-only diagnostic evidence; engineering eligibility not evaluated.')
        self.changed.emit()

    def load(self, connection: Connection, version_id: int):
        self.invalidate()
        self._target = (connection, version_id)
        self._loading = True
        self.context.setText(f'Fluid revision ID {version_id} — loading stored data…')
        self.message.setText('Reading the selected revision in Core; no model calculation or report generation.')
        job = _Read(self._generation, connection, version_id)
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)
        self.changed.emit()

    def decision_identity(self):
        """Identity of a successfully loaded waiting fluid revision, not a decision or QC result."""
        if self._target is None or self._loading or self._dataset is None:
            return None
        rev = self._dataset['revision']
        if rev['id'] != self._target[1] or rev['status'] != 'qc_ready':
            return None
        return (*self._target, self._dataset['stored_source_fingerprint']['sha256'])

    def refresh(self):
        if self._target is not None and not self._loading:
            self.load(*self._target)

    def _finished(self, generation, result, error):
        if generation != self._generation or self._target is None:
            return
        connection, version_id = self._target
        self._loading = False
        try:
            if Connection.load(connection.config) != connection:
                raise ValueError('Workspace storage paths changed. Reopen the configuration.')
            if error:
                raise ValueError(error)
            if result['revision']['id'] != version_id:
                raise ValueError('Core returned another fluid revision.')
            self._show(result)
            self.review_view.set_target(connection, version_id)
            self._review_visibility()
        except Exception as exc:
            self._clear_data()
            self.context.setText(f'Fluid revision ID {version_id} — data unavailable')
            self.message.setText(str(exc))
        self.changed.emit()

    def _show(self, data):
        self._dataset = data
        rev = data['revision']
        digest = data['stored_source_fingerprint']['sha256']
        self.context.setText(f"{rev['model_name']} v{rev['version']} · revision ID {rev['id']} · "
                             f"{rev['unit_system']} · recorded status: {rev['status']}")
        self.context.setToolTip(f'Stored source SHA-256 (scoped, not acceptance): {digest}')
        self.message.setText(f'Read-only snapshot · source SHA-256 {digest[:12]}… · '
                             'Engineering eligibility not evaluated. Refresh for a new snapshot.')
        self.message.setToolTip(digest)
        count = data['counts']
        by, app = count['by_result'], count['by_applicability']
        self.rollup.setText(f"Stored PVT predicate outcomes: {by['pass']} pass · {by['fail']} fail · "
                            f"{by['not_evaluated']} not evaluated | applicability: "
                            f"{app['not_applicable']} N/A · {app['unknown']} unknown")
        self.lab.setText(self.lab_view.set_dataset(data['laboratory_matching'], rev['id'], rev['unit_system']))
        gaps = data['scope_gaps']
        self.gaps.setText('Incomplete mapped rule coverage (hover here for scope limitations).')
        self.gaps.setToolTip('\n'.join(str(g).replace('_', ' ') for g in gaps))
        self.outcomes_model.replace(data['outcomes'])
        self.readiness_view.set_dataset(data, self.lab_view.series, self.lab.text())
        self._updating = True
        self.table_combo.clear()
        first = 0
        for i, table in enumerate(data['tables']):
            self.table_combo.addItem(f"{table['table'].upper()} ({table['row_count']})", table['table'])
            if table['row_count'] and not data['tables'][first]['row_count']:
                first = i
        self.table_combo.setCurrentIndex(first)
        self.table_combo.setEnabled(True)
        self._updating = False
        self._select_table()

    def _select_table(self, *_):
        if self._updating:
            return
        name = self.table_combo.currentData()
        self._source = next((t for t in self._dataset['tables'] if t['table'] == name), None) if self._dataset else None
        if not self._source:
            return
        source = self._source
        self._updating = True
        self.region_combo.clear()
        if source['table'] in ('pvtw','density') and source['rows']:
            self.region_combo.addItem('All PVTNUMs', None)
        for region in fd.options(source['rows'], fd.region_column(source)):
            self.region_combo.addItem(f"{fd.region_column(source).upper()} {fd.key_text(region)}", region)
        self.region_combo.setEnabled(self.region_combo.count() > 0)
        self.property_combo.clear()
        special = source['table'] in fs.PLOTS
        for spec in (fs.PLOTS if special else fd.PLOTS).get(source['table'], ()):
            self.property_combo.addItem((fs.title if special else fd.plot_title)(source, spec), spec)
        self.property_combo.setEnabled(self.property_combo.count() > 0)
        self._updating = False
        self._select_region()

    def _select_region(self, *_):
        if self._updating or self._source is None:
            return
        self._updating = True
        source = self._source
        region = self.region_combo.currentData()
        branch_col = fd.BRANCH.get(source['table'])
        self.branch_combo.clear()
        self.branch_combo.addItem('All branches', None)
        if branch_col and region is not None:
            for branch in fd.options(fd.filtered_rows(source, tuple(region)), branch_col):
                self.branch_combo.addItem(f'{fd.axis_title(source, branch_col)} = {fd.key_text(branch)}', branch)
        self.branch_combo.setEnabled(self.branch_combo.count() > 1)
        self._updating = False
        self._filter()

    def _filter(self, *_):
        if self._updating or self._source is None:
            return
        self._updating = True
        source = self._source
        region = self.region_combo.currentData()
        branch = self.branch_combo.currentData()
        # Qt's QVariant conversion can represent sequence user data as lists.
        rows = fd.filtered_rows(source, tuple(region) if region is not None else None,
                                tuple(branch) if branch is not None else None)
        self.rows_model.replace(source, rows)
        self._updating = False
        self._draw(reset=True)

    def _selected_key(self):
        indices = self.source_table.selectionModel().selectedRows()
        return fd.row_key(self.rows_model.rows[indices[0].row()]['ref']) if indices else None

    def _draw(self, *_, reset=False):
        if self._updating or self._source is None:
            return
        spec = self.property_combo.currentData()
        rows = self.rows_model.rows
        if spec is None:
            self._figure = None
            self.canvas.clear('Table-only in this slice. Specialized engineering plots follow.')
            self.plot_note.setText(f'{len(rows)} of {self._source["row_count"]} stored rows.')
            return
        # Retain zoom for a row highlight only, not when another axis is selected.
        key = (self._source['table'], self.region_combo.currentIndex(), self.branch_combo.currentIndex(),
               self.property_combo.currentIndex())
        ranges = self.canvas.view_ranges() if not reset and key == getattr(self, '_plot_key', None) else []
        self._plot_key = key
        if self._source['table'] in fs.PLOTS:
            figure, omitted, evidence, note = fs.project(
                self._source, rows, tuple(spec), self._dataset['outcomes'],
                self._dataset['revision']['unit_system'], self._dataset['tables'], self._selected_key())
            self.rows_model.set_evidence(evidence)
            self.plot_note.setText(f'{len(rows)} stored rows · {omitted} unplottable · {note}'
                                   ' Double-click a Core evidence cell for exact diagnostic references.')
        else:
            figure, omitted = fd.make_figure(self._source, rows, tuple(spec), self._selected_key())
            self.plot_note.setText(f'{len(rows)} of {self._source["row_count"]} stored rows · '
                                   f'{omitted} invalid/unavailable plot points omitted (retained in table).'
                                   + (' · Orange diamonds: stored saturated points.' if self._source['table'] == 'pvto' else '')
                                   + (' · PVTG curves: fixed pressure, varying Rv; saturated view is points only.'
                                      if self._source['table'] == 'pvtg' else ''))
        self._figure = figure
        if figure is None:
            self.canvas.clear('No finite plottable points in the selected region/branch/property.')
            return
        # The shared native canvas uses floating-point linear axes. Keep
        # extremely large finite values in the table if padded bounds would
        # overflow; do not silently crop, clamp, or replace engineering values.
        for coordinate in ('x', 'y'):
            values = [float(v) for t in figure['data'] for v in t[coordinate] if v is not None]
            lo, hi = self.canvas._compute_bounds(values, figure["layout"].get(coordinate+"axis", {}).get("range"), False)
            if not (math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi-lo) and hi > lo):
                self._figure = None
                self.canvas.clear('Selected values exceed the representable native plot axis; inspect source rows.')
                return
        self.canvas.set_figure(figure)
        if ranges:
            self.canvas.restore_ranges(ranges)

    def _point_clicked(self, role, point):
        if role != 'stored_fluid_row' or self._figure is None:
            return
        ci, pi = point.get('curveNumber'), point.get('pointNumber')
        traces = self._figure['data']
        # Canvas also reports background clicks with no pointNumber. Ignore those.
        if type(ci) is not int or type(pi) is not int or not 0 <= ci < len(traces):
            return
        refs = traces[ci]['customdata']
        if not 0 <= pi < len(refs) or refs[pi] is None:
            return
        idx = self.rows_model.indices.get(fd.row_key(refs[pi]))
        if idx is not None:
            self.tabs.setCurrentWidget(self.source_table)
            self.source_table.selectRow(idx)
            self.source_table.scrollTo(self.rows_model.index(idx, 0))

    def _inspect_special_evidence(self, index):
        """Open the recorded Core diagnostic (including exact limiting references)."""
        if not self.rows_model.special or index.column() < len(self.rows_model.columns):
            return
        row = self.rows_model.rows[index.row()]
        entry = self.rows_model.evidence.get(fd.row_key(row['ref']))
        if not entry:
            return
        outcome = entry['payload']
        if isinstance(outcome, list):
            outcome = next((o for o in outcome if isinstance(o, dict)), None)
        if outcome is None:
            return
        hit = next((i for i,o in enumerate(self.outcomes_model.rows) if o is outcome), None)
        if hit is not None:
            self.tabs.setCurrentWidget(self.outcomes.parentWidget())
            self.outcomes.selectRow(hit)
            self.outcomes.scrollTo(self.outcomes_model.index(hit,0))

    def _hover(self, text):
        self.hover.setText(text or 'Wheel zoom · right-drag pan · click a point to inspect its source row')

    def _outcome_selected(self, *_):
        indices = self.outcomes.selectionModel().selectedRows()
        self.finding_refs.clear()
        self.inspect_ref.setEnabled(False)
        self.finding_refs.setEnabled(False)
        if not indices:
            self.outcome_detail.clear()
            return
        outcome = self.outcomes_model.rows[indices[0].row()]
        self.outcome_detail.setPlainText(json.dumps(outcome, indent=2, ensure_ascii=False))
        for ref in fd.evidence_refs(outcome):
            table, key = fd.row_key(ref)
            label = table.upper() + ' · ' + ', '.join(f'{col}={fd.key_text((kind, value))}'
                                                     for col, kind, value in key if col != 'version_id')
            self.finding_refs.addItem(label, ref)
        if self.finding_refs.count():
            self.finding_refs.setEnabled(True)
            self.inspect_ref.setEnabled(True)
        else:
            self.finding_refs.addItem('No direct source-row reference')

    def _inspect_finding_ref(self):
        self._open_source_ref(self.finding_refs.currentData())

    def _open_readiness_outcome(self, outcome):
        hit = next((i for i,o in enumerate(self.outcomes_model.rows) if o is outcome),None)
        if hit is not None:
            self.tabs.setCurrentWidget(self.outcomes.parentWidget())
            self.outcomes.selectRow(hit)
            self.outcomes.scrollTo(self.outcomes_model.index(hit,0))

    def _open_source_ref(self, ref):
        if ref is None or self._dataset is None:
            return
        table, key = fd.row_key(ref)
        # Core provides the full composite identity. Never infer it from
        # the finding scope, coordinates, nearest pressure, or rule name.
        source = next((t for t in self._dataset['tables'] if t['table'] == table), None)
        if source is None or not any(fd.row_key(row['ref']) == (table, key) for row in source['rows']):
            self.plot_note.setText('Referenced row is unavailable in this snapshot.')
            return
        idx = self.table_combo.findData(table)
        if idx < 0:
            return
        self.table_combo.setCurrentIndex(idx)
        parts = {col:(kind,value) for col, kind, value in key}
        def select(combo, pair):
            for i in range(combo.count()):
                item = combo.itemData(i)
                if item is not None and tuple(item) == pair:
                    combo.setCurrentIndex(i)
                    return
        select(self.region_combo, parts[fd.region_column(source)])
        if table in fd.BRANCH:
            select(self.branch_combo, parts[fd.BRANCH[table]])
        row_idx = self.rows_model.indices.get((table,key))
        if row_idx is not None:
            self.tabs.setCurrentWidget(self.source_table)
            self.source_table.selectRow(row_idx)
            self.source_table.scrollTo(self.rows_model.index(row_idx,0))
