"""Native, presentation-only view of exact Core curve evidence."""
from dataclasses import dataclass
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import QLabel, QTableView, QVBoxLayout, QWidget, QHeaderView, QAbstractItemView

from .plot_canvas import NativePlotCanvas

SCOPE = 'fluid.stored_curves.preview'
# Explicit axis semantics from the Core v1 curve catalog. Never infer from
# units, point shape or a generic rule name.
AXES = {
    'fluid.curve.pvdg.fvf_decreasing': ('Pressure', 'Gas FVF (Bg)', 'pvdg', 'bg'),
    'fluid.curve.pvdg.viscosity_increasing': ('Pressure', 'Gas viscosity', 'pvdg', 'mu_g'),
    'fluid.curve.pvdo.fvf_decreasing': ('Pressure', 'Oil FVF (Bo)', 'pvdo', 'bo'),
    'fluid.curve.pvdo.viscosity_increasing': ('Pressure', 'Oil viscosity', 'pvdo', 'mu_o'),
    'fluid.curve.pvto.undersaturated_bo': ('Pressure', 'Oil FVF (Bo)', 'pvto', 'bo'),
    'fluid.curve.pvto.undersaturated_mu': ('Pressure', 'Oil viscosity', 'pvto', 'mu_o'),
    'fluid.curve.pvto.saturated_pressure': ('Solution GOR (Rs)', 'Saturation pressure', 'pvto', 'pressure'),
    'fluid.curve.pvto.saturated_bo': ('Solution GOR (Rs)', 'Oil FVF (Bo)', 'pvto', 'bo'),
}
MAX_POINTS = 2000


@dataclass(frozen=True)
class CurveEvidence:
    figure: dict
    headers: tuple
    rows: tuple
    note: str


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def prepare_curve(request, anchored):
    """Project only the exact selected curve anchor, or return no plot.

    Scope identity and content hashes have already been verified by the adapter.
    This shape check is for presentation, not engineering validation.
    """
    if request.scope != SCOPE or len(anchored) != 1:
        return None
    try:
        outcome = anchored[0]
        rule_id = outcome['rule_id']
        if rule_id not in AXES or not (request.rule_id == rule_id or request.rule_id.startswith(rule_id + '.instance.')):
            return None
        x_name, y_name, table, column = AXES[rule_id]
        evidence, scope = outcome['evidence'], outcome['scope']
        if (scope['table'] != table or scope['column'] != column
                or scope['pvtnum'] != evidence['region'] or scope.get('branch_rs') != evidence['branch_rs']):
            return None
        x_unit, y_unit = evidence['axis_unit'], evidence['value_unit']
        if any(not isinstance(u, str) or not u.strip() for u in (x_unit, y_unit)):
            return None
        points, pairs = evidence['points'], evidence['violating_pairs']
        if (not isinstance(points, list) or not 0 < len(points) <= MAX_POINTS
                or not isinstance(pairs, list) or len(pairs) > MAX_POINTS
                or evidence['invalid_inputs']):
            return None

        def key(p):
            if not (_finite(p['axis']) and _finite(p['value'])) or p['row']['table'] != table:
                raise ValueError('Unavailable curve point')
            ref = p['row']['key']
            if not isinstance(ref, list) or not ref:
                raise ValueError('Unavailable row reference')
            row = tuple((k['column'], k['kind'], k['value']) for k in ref)
            if any(not all(isinstance(v, str) for v in field) for field in row):
                raise ValueError('Invalid row reference')
            return p['axis'], p['value'], row

        keys = [key(p) for p in points]
        indices = {k: i for i, k in enumerate(keys)}
        if len(indices) != len(keys):
            return None
        highlighted = set()
        pair_indices = []
        for pair in pairs:
            if not isinstance(pair, list) or len(pair) != 2:
                return None
            a, b = (indices[key(p)] for p in pair)
            highlighted.update((a, b))
            pair_indices.append((a, b))
        xs, ys = [k[0] for k in keys], [k[1] for k in keys]
        # Refuse axes that can't be safely rendered without altering values.
        if any(not math.isfinite(max(v) - min(v)) or max(abs(n) for n in v) > 1e150 for v in (xs, ys)):
            return None
        x_label, y_label = f'{x_name} ({x_unit})', f'{y_name} ({y_unit})'
        rows = tuple((x, y, 'Reported pair' if i in highlighted else '—',
                      ', '.join(f'{col}={value}' for col, _, value in ref))
                     for i, (x, y, ref) in enumerate(keys))
        traces = [{'type': 'scatter', 'mode': 'lines+markers', 'name': 'Captured points',
                   'x': xs, 'y': ys, 'customdata': list(range(len(keys))), 'meta': {'role': 'review_curve'},
                   'line': {'color': '#1f77b4'}, 'marker': {'size': 7, 'color': '#1f77b4'}}]
        # Separate traces per exact reported pair. No invented connecting pairs.
        if pair_indices:
            pair_x, pair_y, pair_rows = [], [], []
            for a, b in pair_indices:
                pair_x.extend((xs[a], xs[b], None))
                pair_y.extend((ys[a], ys[b], None))
                pair_rows.extend((a, b, None))
            traces.append({'type': 'scatter', 'mode': 'lines+markers', 'name': 'Core-reported violating pair',
                           'x': pair_x, 'y': pair_y, 'customdata': pair_rows, 'meta': {'role': 'review_curve'},
                           'line': {'color': '#d62728', 'width': 3}, 'marker': {'size': 9, 'color': '#d62728'}})
        branch = scope.get('branch_rs')
        context = f"{table.upper()} · PVTNUM {scope['pvtnum']}"
        if branch is not None:
            context += f' · Rs branch {branch}'
        note = (f'{context} · {len(points)} captured points (blue) · '
                f'{len(pairs)} Core-reported violating pairs (red)')
        figure = {'data': traces, 'layout': {'xaxis': {'title': x_label}, 'yaxis': {'title': y_label},
                                              'showlegend': False}}
        return CurveEvidence(figure, (x_label, y_label, 'Core pair', 'Exact source row'), rows, note)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return None


class CurveRows(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.evidence = None

    def replace(self, evidence):
        self.beginResetModel()
        self.evidence = evidence
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self.evidence.rows) if self.evidence and not parent.isValid() else 0

    def columnCount(self, parent=QModelIndex()):
        return len(self.evidence.headers) if self.evidence and not parent.isValid() else 0

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if self.evidence and orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.evidence.headers[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if self.evidence and index.isValid() and role in (Qt.DisplayRole, Qt.ToolTipRole):
            return str(self.evidence.rows[index.row()][index.column()])
        return None


class CurveEvidenceView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.note = QLabel()
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.canvas = NativePlotCanvas(self)
        self.canvas.setMinimumHeight(180)
        layout.addWidget(self.canvas, 2)
        self.model = CurveRows(self)
        self.table = QTableView(self)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        self.canvas.point_clicked.connect(self._select_point)
        self.replace(None)

    def replace(self, evidence):
        self.model.replace(evidence)
        self.note.setText(evidence.note if evidence else 'No supported finite curve plot for this finding; see raw evidence.')
        if evidence:
            self.canvas.set_figure(evidence.figure)
            for col in range(3):
                self.table.resizeColumnToContents(col)
        else:
            self.canvas.clear('Curve plot unavailable.')

    def _select_point(self, role, point):
        evidence = self.model.evidence
        if role != 'review_curve' or not evidence:
            return
        ci, pi = point.get('curveNumber'), point.get('pointNumber')
        if type(ci) is not int or type(pi) is not int or not 0 <= ci < len(evidence.figure['data']):
            return
        rows = evidence.figure['data'][ci]['customdata']
        if 0 <= pi < len(rows) and type(rows[pi]) is int:
            self.table.selectRow(rows[pi])
            self.table.scrollTo(self.model.index(rows[pi], 0))
