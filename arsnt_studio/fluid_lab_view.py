"""Native captured-experiment plots and exact linked source evidence (#113)."""
from __future__ import annotations

import json
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit,
    QSplitter, QTabWidget, QTableView, QVBoxLayout, QWidget,
)

from . import fluid_lab_data as ld
from .plot_canvas import NativePlotCanvas


def label(text=''):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(True)
    return w


class EvidenceRows(QAbstractTableModel):
    PAIR_HEADERS = ('Lab reference', 'Pressure (bar abs)', 'Lab value', 'Pair state', 'Reason',
                    'Model candidates', 'Signed residual', 'Residual (%)', 'Relative reason')
    MODEL_HEADERS = ('Model reference', 'Pressure (bar abs)', 'Model value', 'Pressure issue', 'Value issue',
                     'Matched lab rows')

    def __init__(self, pairs, parent=None):
        super().__init__(parent)
        self.pairs = pairs
        self.rows = []
        self.indices = {}
        self.matches = {}

    def replace(self, series):
        self.beginResetModel()
        self.rows = series['pairs' if self.pairs else 'model_observations'] if series else []
        self.indices = {(row['lab'] if self.pairs else row)['pointer']: i for i, row in enumerate(self.rows)}
        self.matches = {}
        if series and not self.pairs:
            for p in series['pairs']:
                if p['state'] == 'matched':
                    self.matches.setdefault(p['model_candidates'][0]['pointer'], []).append(p['lab']['pointer'])
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.PAIR_HEADERS if self.pairs else self.MODEL_HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return (self.PAIR_HEADERS if self.pairs else self.MODEL_HEADERS)[section]
        if role == Qt.DisplayRole and orientation == Qt.Vertical:
            return str(section+1)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        row = self.rows[index.row()]
        if self.pairs:
            o = row['lab']
            values = (o['pointer'], ld.raw(o['pressure']), ld.raw(o['value']), row['state'], row['reason'],
                      ', '.join(f"{m['pointer']}: {ld.raw(m['pressure'])} bar, {ld.raw(m['value'])}"
                                for m in row['model_candidates']) or '—',
                      ld.display(row['residual']), ld.display(row['residual_pct']),
                      ld.display(row['relative_reason']))
        else:
            values = (row['pointer'], ld.raw(row['pressure']), ld.raw(row['value']),
                      ld.display(row['pressure_issue']), ld.display(row['value_issue']),
                      ', '.join(self.matches.get(row['pointer'], [])) or '—')
        return values[index.column()]


def table(model):
    w = QTableView()
    w.setModel(model)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    w.setAlternatingRowColors(True)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    w.horizontalHeader().setDefaultSectionSize(140)
    w.horizontalHeader().setStretchLastSection(True)
    widths = (124, 125, 96, 85, 160, 205, 108, 108, 155) if model.pairs else (180, 125, 105, 125, 125, 190)
    for i, width in enumerate(widths):
        w.setColumnWidth(i, width)
    return w


class LabMatchView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.series = {}
        self._figure = None
        self._selected = None
        self._updating = False
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        self.context = label()
        self.context.setStyleSheet('font-weight: 600;')
        root.addWidget(self.context)
        self.warning = label('Captured experiment evidence only; registry bytes do not establish freshness, '
                             'current-model binding, fit acceptance or engineering readiness.')
        root.addWidget(self.warning)
        filters = QHBoxLayout()
        self.property_combo = QComboBox()
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(ld.MODES)
        for text, w in (('Experiment property', self.property_combo), ('Plot', self.mode_combo)):
            filters.addWidget(label(text))
            filters.addWidget(w, 1)
        root.addLayout(filters)
        self.basis = label()
        root.addWidget(self.basis)
        self.coverage = label()
        root.addWidget(self.coverage)
        self.statistics = label()
        root.addWidget(self.statistics)
        # A fixed in-plot legend can conceal an extremal observation; use
        # native status labels outside the plot instead.
        legend = QHBoxLayout()
        self.legend_entries = []
        for symbol, color, text in (('●', '#007DB8', 'Lab (paired)'),
                                    ('●', '#D97706', 'Lab (excluded)'),
                                    ('◆', '#009E73', 'EOS observations'),
                                    ('●', '#007DB8', 'Matched pairs'),
                                    ('┄', '#8993A1', 'Identity / zero reference'),
                                    ('◆', '#E33C8D', 'Selected evidence')):
            key, name = label(symbol), label(text)
            key.setStyleSheet(f'color: {color}; font-weight: 700;')
            key.setWordWrap(False)
            name.setWordWrap(False)
            legend.addWidget(key)
            legend.addWidget(name)
            self.legend_entries.append((key, name))
        legend.addStretch(1)
        root.addLayout(legend)
        split = QSplitter(Qt.Vertical)
        self.canvas = NativePlotCanvas(self)
        self.canvas.point_clicked.connect(self._point_clicked)
        split.addWidget(self.canvas)
        panel = QWidget()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 0, 0)
        self.note = label()
        pl.addWidget(self.note)
        evidence = QSplitter(Qt.Horizontal)
        self.tables = QTabWidget()
        self.pairs = EvidenceRows(True, self)
        self.models = EvidenceRows(False, self)
        self.pair_table = table(self.pairs)
        self.model_table = table(self.models)
        self.tables.addTab(self.pair_table, 'Laboratory rows / pairs')
        self.tables.addTab(self.model_table, 'All EOS observations')
        evidence.addWidget(self.tables)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText('Select a row or point to inspect exact Core evidence.')
        evidence.addWidget(self.detail)
        evidence.setSizes([720, 350])
        pl.addWidget(evidence, 1)
        split.addWidget(panel)
        split.setSizes([380, 270])
        root.addWidget(split, 1)
        self.property_combo.currentIndexChanged.connect(self._property_changed)
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self.pair_table.selectionModel().selectionChanged.connect(lambda *_: self._row_selected('lab'))
        self.model_table.selectionModel().selectionChanged.connect(lambda *_: self._row_selected('model'))
        self.clear()

    def clear(self, reason='No laboratory evidence loaded.'):
        self._updating = True
        self.series = {}
        self._figure = self._selected = None
        self.property_combo.clear()
        self.property_combo.setEnabled(False)
        self.mode_combo.setCurrentIndex(0)
        self.mode_combo.setEnabled(False)
        self.pairs.replace(None)
        self.models.replace(None)
        self.detail.clear()
        self.tables.setCurrentIndex(0)
        self.context.setText(reason)
        self.warning.setText("Captured experiment evidence only; not engineering acceptance.")
        self.context.setToolTip('')
        for w in (self.coverage, self.statistics, self.basis, self.note):
            w.clear()
        self.canvas.clear(reason)
        for key, name in self.legend_entries:
            key.hide()
            name.hide()
        self._updating = False

    def set_dataset(self, evidence, version_id, stored_units):
        self.clear()
        try:
            self.series = ld.validate(evidence, version_id)
        except ValueError as exc:
            self.clear(str(exc) + ' Stored PVT remains available.')
            return 'Invalid laboratory evidence (stored PVT retained).'
        sel = evidence['artifact_selection']
        if sel['state'] != 'verified':
            message = f"Captured laboratory artifact: {sel['state']} — {sel['reason']}"
            self.clear(message)
            return message
        digest = evidence['payload_sha256']
        sample = evidence['sample']['value'] if evidence['sample'] is not None else 'not recorded'
        self.context.setText(f'Revision ID {version_id} · captured sample: {sample} · registry bytes verified '
                             f'({digest[:12]}…)')
        self.context.setToolTip(f"Payload SHA-256: {digest}\nRegistry report ID: {sel['report_file_id']}\n"
                                f"Payload ID: {sel['payload_file_id']} · {sel['reason']}")
        self.warning.setText(f'Captured METRIC experiments; stored PVT: {stored_units}. Registry verification '
                             'does not establish freshness, current-model binding, fit acceptance or readiness.')
        self._updating = True
        for rid, prop in ld.PROPERTIES.items():
            self.property_combo.addItem(prop[0], rid)
        self.property_combo.setEnabled(True)
        self.mode_combo.setEnabled(True)
        self._updating = False
        self._property_changed()
        return f"Captured laboratory artifact: verified — {sel['reason']} · open Laboratory matching"

    def _property_changed(self, *_):
        if self._updating or not self.series:
            return
        self._updating = True
        self._selected = None
        self.detail.clear()
        s = self.series[self.property_combo.currentData()]
        self.pairs.replace(s)
        self.models.replace(s)
        self.tables.setCurrentIndex(0)
        rule, st = s['rule'], s['statistics']
        self.basis.setText(f"{rule['basis']} · {rule['unit']} · actual absolute bar. "
                           'Core paired pressures at 3 decimals; plots retain actual pressure.')
        self.coverage.setText(f"Pair coverage: {s['state'].replace('_', ' ')} · "
                              f"{st['matched_count']}/{st['lab_count']} absolute · "
                              f"{st['relative_count']}/{st['matched_count']} relative ({st['relative_excluded_count']} undefined) · "
                              f"{st['excluded_count']} excluded lab rows · {s['model_count']} EOS observations")
        def metric(key):
            v = st[key]
            return '—' if v is None else format(v, '.6g')
        unit = rule['unit']
        self.statistics.setText(f"Core descriptive fit: AARE {metric('aare_pct')} % · "
                                f"RMSE {metric('rmse')} · Max |error| {metric('max_absolute_error')} · "
                                f"Mean signed {metric('mean_signed_error')} ({unit}). "
                                'Complete means pair coverage, not fit quality.')
        self._updating = False
        self._draw()

    def _mode_changed(self, *_):
        if not self._updating:
            self._draw()

    def _row_selected(self, section):
        if self._updating:
            return
        w, m = (self.pair_table, self.pairs) if section == 'lab' else (self.model_table, self.models)
        selection = w.selectionModel().selectedRows()
        if not selection:
            return
        other = self.model_table if section == 'lab' else self.pair_table
        self._updating = True
        other.clearSelection()
        self._updating = False
        row = m.rows[selection[0].row()]
        ref = (row['lab'] if section == 'lab' else row)['pointer']
        self._selected = (section, ref)
        unit = self.series[self.property_combo.currentData()]['rule']['unit']
        def describe(o):
            fields = [f"Source: {o['pointer']}",
                      f"Pressure: {ld.raw(o['pressure'])} bar absolute",
                      f"Value: {ld.raw(o['value'])} {unit}"]
            for key in ('pressure_issue', 'value_issue'):
                if o[key]:
                    fields.append(f"{key.replace('_', ' ').capitalize()}: {o[key].replace('_', ' ')}")
            return '\n'.join(fields)

        if section == 'lab':
            lines = ["LABORATORY OBSERVATION", describe(row['lab']),
                     f"Pair state: {row['state']} — {row['reason'].replace('_', ' ')}",
                     f"Signed residual: {ld.display(row['residual'])} {unit}",
                     f"Percentage residual: {ld.display(row['residual_pct'])} %",
                     f"Relative reason: {ld.display(row['relative_reason'])}",
                     f"\nEOS CANDIDATES ({len(row['model_candidates'])})"]
            lines.extend(describe(o) + '\n' for o in row['model_candidates'])
        else:
            lines = ["EOS OBSERVATION", describe(row),
                     'Matched lab rows: ' + (', '.join(m.matches.get(ref, [])) or 'none')]
        self.detail.setPlainText('\n'.join(lines) + '\n\nRAW CORE EVIDENCE\n'
                                 + json.dumps(row, indent=2, ensure_ascii=False))
        self._draw(preserve=True)

    def _point_clicked(self, role, point):
        if self._figure is None or role != 'fluid_lab_point':
            return
        ci, pi = point.get('curveNumber'), point.get('pointNumber')
        traces = self._figure['data']
        if type(ci) is not int or type(pi) is not int or not 0 <= ci < len(traces):
            return
        refs = traces[ci].get('customdata', [])
        if not 0 <= pi < len(refs):
            return
        section, pointer = refs[pi]
        w, m = (self.pair_table, self.pairs) if section == 'lab' else (self.model_table, self.models)
        index = m.indices.get(pointer)
        if index is not None:
            self.tables.setCurrentWidget(w)
            w.selectRow(index)
            w.scrollTo(m.index(index, 0))

    def _draw(self, preserve=False):
        if not self.series:
            return
        s = self.series[self.property_combo.currentData()]
        mode = self.mode_combo.currentText()
        ranges = self.canvas.view_ranges() if preserve else None
        figure = ld.make_figure(s, mode, self._selected)
        self._figure = figure
        shown = {t['name'] for t in figure['data']} if figure else set()
        for key, name in self.legend_entries:
            visible = (name.text() in shown or (name.text() == 'Identity / zero reference'
                       and bool(shown & {'Identity: y = x', 'Zero residual'})))
            key.setVisible(visible)
            name.setVisible(visible)
        if figure:
            for trace in figure['data']:
                trace['showlegend'] = False
        note = ('Markers only: actual captured lab and EOS observations; excluded valid lab rows shown in amber.'
                if mode == ld.MODES[0] else 'Only Core-matched pairs; undefined percentage residuals omitted. '
                'Dashed line is a visual reference, not a measurement.')
        if self._selected:
            highlighted = figure and any(t['name'] == 'Selected evidence' for t in figure['data'])
            note += (' Pink: selected evidence.' if highlighted else ' Selected row has no point in this plot.')
        self.note.setText(note + ' Click a marker or source row; wheel zoom / right-drag pan.')
        if figure is None:
            self.canvas.clear('No valid observations for this plot. Inspect source evidence.')
            return
        for coordinate in ('x', 'y'):
            values = [float(v) for t in figure['data'] for v in t[coordinate]]
            lo, hi = self.canvas._compute_bounds(values, None, False)
            if not (math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi-lo) and hi > lo):
                self._figure = None
                self.canvas.clear('Values exceed native plot axis bounds; inspect source evidence.')
                return
        self.canvas.set_figure(figure)
        if ranges:
            self.canvas.restore_ranges(ranges)
