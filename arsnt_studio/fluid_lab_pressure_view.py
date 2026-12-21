"""Native captured pressure inventory, separate from stored PVT units."""
import json
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QPlainTextEdit,
                                QSplitter, QTableView, QVBoxLayout, QWidget)
from . import fluid_lab_data as ld, fluid_lab_pressure as lp
from .plot_canvas import NativePlotCanvas
from .fluid_lab_view import label


class PressureRows(QAbstractTableModel):
    def __init__(self, summary, parent):
        super().__init__(parent)
        self.summary = summary
        self.rows = []
        self.headers = (('Population', 'Rows', 'Finite pressure', 'Omitted pressure', 'Min', 'Max', 'Unit')
                        if summary else ('Population', 'Source pointer', 'Pressure (bar abs)', 'Property value',
                                         'Pair / source state', 'Reason', 'Pressure issue', 'Value issue'))

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        r = self.rows[index.row()]
        return ld.display((r if self.summary else lp.source_values(r))[index.column()])


def table(model, widths):
    w = QTableView()
    w.setModel(model)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    w.setAlternatingRowColors(True)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    w.horizontalHeader().setStretchLastSection(True)
    for i, width in enumerate(widths):
        w.setColumnWidth(i, width)
    return w


class LabPressureView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._updating = False
        self._figure = None
        self.series = {}
        root = QVBoxLayout(self)
        self.context = label()
        root.addWidget(self.context)
        line = QHBoxLayout()
        line.addWidget(label('Experiment property'))
        self.property_combo = QComboBox()
        line.addWidget(self.property_combo, 1)
        self.basis = label()
        line.addWidget(self.basis, 1)
        root.addLayout(line)
        root.addWidget(label('Actual pressure markers only (blue: paired lab, amber: excluded lab, green: EOS, '
                             'pink: selected source). Finite pressure is shown even if the property value is invalid. '
                             'No PVTNUM mapping, range comparison or continuous coverage is inferred.'))
        self.summary = PressureRows(True, self)
        self.summary_table = table(self.summary, (160, 70, 120, 125, 95, 95, 110))
        self.summary_table.setMaximumHeight(122)
        root.addWidget(self.summary_table)
        split = QSplitter(Qt.Vertical)
        self.canvas = NativePlotCanvas(self)
        split.addWidget(self.canvas)
        evidence = QSplitter(Qt.Horizontal)
        self.sources = PressureRows(False, self)
        self.source_table = table(self.sources, (145, 125, 130, 110, 125, 185, 130, 130))
        evidence.addWidget(self.source_table)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText('Select a point or source observation.')
        evidence.addWidget(self.detail)
        evidence.setSizes([760, 320])
        split.addWidget(evidence)
        split.setSizes([300, 230])
        root.addWidget(split, 1)
        self.property_combo.currentIndexChanged.connect(self._property_changed)
        self.source_table.selectionModel().selectionChanged.connect(self._selected)
        self.canvas.point_clicked.connect(self._point_clicked)
        self.clear()

    def clear(self, message='No captured pressure evidence loaded.'):
        self._updating = True
        self.series = {}
        self._figure = None
        self.context.setText(message)
        self.context.setToolTip('')
        self.basis.clear()
        self.property_combo.clear()
        self.property_combo.setEnabled(False)
        self.summary.replace([])
        self.sources.replace([])
        self.detail.clear()
        self.canvas.clear(message)
        self._updating = False

    def set_dataset(self, evidence, series, stored_units, message):
        # Series already validated by LabMatchView for the selected revision.
        self.clear(message)
        if not series or evidence['artifact_selection']['state'] != 'verified':
            return
        self.series = series
        sample = evidence['sample']['value'] if evidence['sample'] is not None else 'not recorded'
        digest = evidence['payload_sha256']
        self.context.setText(f"Revision ID {evidence['version_id']} · sample: {sample} · registry bytes verified "
                             f"({digest[:12]}…) · captured METRIC vs stored {stored_units}. Not freshness or acceptance.")
        self.context.setToolTip(f"SHA-256: {digest} · payload registry ID: {evidence['artifact_selection']['payload_file_id']}")
        self._updating = True
        for rid, prop in ld.PROPERTIES.items():
            self.property_combo.addItem(prop[0], rid)
        self.property_combo.setEnabled(True)
        self._updating = False
        self._property_changed()

    def _property_changed(self, *_):
        if self._updating or not self.series:
            return
        self._updating = True
        s = self.series[self.property_combo.currentData()]
        rows = lp.inventory(s)
        self.basis.setText(f"{s['rule']['unit']} · property-specific counts; DL rows may recur across properties.")
        self.summary.replace(lp.summary(rows))
        self.sources.replace(rows)
        self.detail.clear()
        self._updating = False
        self._draw()

    def _selected(self, *_):
        if self._updating:
            return
        selected = self.source_table.selectionModel().selectedRows()
        self.detail.setPlainText(json.dumps(self.sources.rows[selected[0].row()]['evidence'],
                                           indent=2, ensure_ascii=False) if selected else '')
        self._draw(preserve=True)

    def _draw(self, preserve=False):
        selected = self.source_table.selectionModel().selectedRows()
        ranges = self.canvas.view_ranges() if preserve else None
        self._figure = lp.figure(self.sources.rows, selected[0].row() if selected else None)
        if not self._figure:
            self.canvas.clear('No finite captured pressures; inspect source rows.')
            return
        xs = [float(x) for t in self._figure['data'] for x in t['x']]
        lo, hi = self.canvas._compute_bounds(xs, None, False)
        if not (math.isfinite(lo) and math.isfinite(hi) and math.isfinite(hi-lo) and hi > lo):
            self._figure = None
            self.canvas.clear('Pressure axis not representable; inspect source rows.')
            return
        self.canvas.set_figure(self._figure)
        if ranges:
            self.canvas.restore_ranges(ranges)

    def _point_clicked(self, role, point):
        if role != 'lab_pressure_point' or not self._figure:
            return
        ci, pi = point.get('curveNumber'), point.get('pointNumber')
        traces = self._figure['data']
        if type(ci) is not int or type(pi) is not int or not 0 <= ci < len(traces):
            return
        refs = traces[ci]['customdata']
        if 0 <= pi < len(refs):
            self.source_table.selectRow(refs[pi])
            self.source_table.scrollTo(self.sources.index(refs[pi], 0))
