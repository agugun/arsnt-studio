"""Native SATNUM table provenance and explicit Core parameter/omission evidence."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QSplitter, QVBoxLayout, QWidget

from . import fluid_data as fd, rock_origin_data as origin
from .fluid_view import SourceRows, _label, _table
from .rock_regional_view import EvidenceRows, selected_index


class RockSourceRows(SourceRows):
    """Preserve all stored columns, annotate source provenance separately."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.provenance = None

    def replace(self, source, rows, provenance=None):
        self.provenance = provenance
        super().replace(source, rows)

    def annotated(self):
        return bool(self.source and self.source['table'] in origin.SAT_TABLES)

    def columnCount(self, parent=None):
        from PySide6.QtCore import QModelIndex
        parent = QModelIndex() if parent is None else parent
        return super().columnCount(parent) + (1 if self.annotated() and not parent.isValid() else 0)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if self.annotated() and orientation == Qt.Horizontal and section == len(self.columns):
            return 'Source / Pc provenance' if role == Qt.DisplayRole else None
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.DisplayRole):
        if index.isValid() and self.annotated() and index.column() == len(self.columns):
            if role not in (Qt.DisplayRole, Qt.ToolTipRole):
                return None
            if not 0 <= index.row() < len(self.rows):
                return None
            row = self.rows[index.row()]
            item = origin.item_for_row(self.provenance, row)
            return origin.source_basis(item, row)
        return super().data(index, role)


class RockOriginView(QWidget):
    inspect_ref = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        self.status = _label()
        root.addWidget(self.status)
        controls = QHBoxLayout()
        controls.addWidget(_label('SATNUM'))
        self.region = QComboBox()
        controls.addWidget(self.region, 1)
        self.keywords = QComboBox()
        controls.addWidget(self.keywords, 1)
        self.inspect_keyword = QPushButton('Inspect stored curve rows')
        controls.addWidget(self.inspect_keyword)
        root.addLayout(controls)
        self.context, self.reason = _label(), _label()
        root.addWidget(self.context)
        root.addWidget(self.reason)
        self.parameter_model = EvidenceRows(self)
        self.parameters = _table(self.parameter_model)
        self.omission_model = EvidenceRows(self)
        self.omissions = _table(self.omission_model)
        self.parameter_label = _label('Corey parameters')
        self.omission_label = _label('Pc not given')
        split = QSplitter(Qt.Vertical)
        self.panels = []
        for label, table in ((self.parameter_label, self.parameters), (self.omission_label, self.omissions)):
            widget = QWidget()
            layout = QVBoxLayout(widget)
            layout.addWidget(label)
            layout.addWidget(table, 1)
            split.addWidget(widget)
            self.panels.append(widget)
        split.setSizes([320, 220])
        root.addWidget(split, 1)
        self.inspect_omission = QPushButton('Inspect selected stored Pc row')
        root.insertWidget(4, self.inspect_omission)
        self.region.currentIndexChanged.connect(self._region_changed)
        self.inspect_keyword.clicked.connect(self._inspect_keyword)
        self.omissions.selectionModel().selectionChanged.connect(self._selected)
        self.inspect_omission.clicked.connect(self._inspect)
        self.clear()

    def clear(self):
        self.projection = None
        self._omission_refs = []
        self._regions = []
        self.status.setText('No SCAL table provenance loaded.')
        self.context.clear()
        self.reason.clear()
        self.region.clear()
        self.keywords.clear()
        self.parameter_label.setText('Corey parameters')
        self.omission_label.setText('Pc not given')
        self.parameter_model.replace([], [])
        self.omission_model.replace([], [])
        for panel in self.panels:
            panel.hide()
        self.inspect_omission.hide()
        for widget in (self.region, self.keywords, self.inspect_keyword, self.inspect_omission):
            widget.setEnabled(False)

    def set_projection(self, p):
        self.clear()
        self.projection = p
        if not p['supplied']:
            self.status.setText('Table origin not supplied by this Core; stored source rows remain available.')
        elif not p['regions']:
            self.status.setText('No stored saturation-table regions.')
        else:
            self.status.setText('Core-recorded table origin for selected SATNUM · Evidence only, no fit or regeneration check.')
        if p['malformed'] or p['orphan']:
            self.status.setText(self.status.text()+' Invalid population or unidentified entries refused.')
        self.region.blockSignals(True)
        self._regions = list(p['regions'])
        for ident in self._regions:
            self.region.addItem(fd.key_text(ident))
        self.region.blockSignals(False)
        self.region.setEnabled(bool(p['regions']))
        self._region_changed()

    def _region_changed(self, *_):
        self._omission_refs = []
        self.parameter_model.replace(['Parameter', 'Value', 'Core state', 'Default'], [])
        self.omission_model.replace(['Keyword', 'Saturation', 'Pc evidence'], [])
        self.context.clear()
        self.reason.clear()
        self.keywords.clear()
        self.inspect_keyword.setEnabled(False)
        self.inspect_omission.setEnabled(False)
        i = self.region.currentIndex()
        item = self.projection['regions'][self._regions[i]] if self.projection and 0 <= i < len(self._regions) else None
        if not item:
            self.keywords.setEnabled(False)
            return
        state, entry = item['state'], item['entry']
        self.panels[0].setVisible(state == 'corey')
        self.panels[1].setVisible(state == 'measured_tables')
        self.inspect_omission.setVisible(state == 'measured_tables')
        title = origin.ORIGINS.get(state, state.capitalize())
        labels = []
        if entry:
            for k in ('name', 'source'):
                v = entry[k]
                labels.append(k.capitalize() + ': ' + (v['value'] if v and v['state']=='given' else 'Not recorded'))
        self.context.setText(title + (' · ' + ' · '.join(labels) if labels else ''))
        self.reason.setText(item['reason'])
        first = {}
        for row in item['rows']:
            first.setdefault(row['ref']['table'], row['ref'])
        for table, ref in first.items():
            self.keywords.addItem(table.upper(), ref)
        self.keywords.setEnabled(bool(first))
        self.inspect_keyword.setEnabled(bool(first))
        if state == 'corey':
            self.parameter_label.setText('Corey parameters — Core-recorded values; dimensionless')
            self.parameter_model.replace(['Parameter', 'Value', 'Core state', 'Default'],
                [(p['parameter'], p['value']['value'], p['state'], p['default']['value']) for p in entry['corey']])
            self.reason.setText(item['reason'] + ' — not laboratory measurements.')
        elif state == 'measured_tables':
            self.parameter_label.setText('Corey parameters — not applicable to tabulated SCAL')
            self.omission_label.setText('Pc not given — stored zero placeholders; unmatched spec rows have no stored-row link.')
            rows = []
            for ref in entry['pc_not_given']:
                rows.append((ref['table'].upper(), ref['key'][-1]['value'], 'Blank Pc stored as zero'))
                self._omission_refs.append(ref)
            for entry_ in entry['pc_not_given_unmatched']:
                t = entry_['table']
                rows.append((t.upper(), origin.coordinate_text(entry_[origin.PC_KEYS[t][0]]), 'Unmatched spec row'))
                self._omission_refs.append(None)
            self.omission_model.replace(['Keyword', 'Saturation (fraction)', 'Pc evidence'], rows)
            if not rows:
                self.omission_label.setText(self.omission_label.text()+' None reported.')
        else:
            self.parameter_label.setText('Corey parameters — unavailable')
            self.reason.setText(item['reason'] + ' — stored values are not assumed measured.')
        for table, widths in ((self.parameters, (140, 150, 140, 150)), (self.omissions, (120, 170, 310))):
            for i, width in enumerate(widths):
                table.setColumnWidth(i, width)

    def _inspect_keyword(self):
        ref = self.keywords.currentData()
        if ref is not None:
            self.inspect_ref.emit(ref)

    def _selected(self, *_):
        i = selected_index(self.omissions)
        self.inspect_omission.setEnabled(i is not None and i < len(self._omission_refs)
                                         and self._omission_refs[i] is not None)

    def _inspect(self):
        i = selected_index(self.omissions)
        if i is not None and i < len(self._omission_refs) and self._omission_refs[i] is not None:
            self.inspect_ref.emit(self._omission_refs[i])
