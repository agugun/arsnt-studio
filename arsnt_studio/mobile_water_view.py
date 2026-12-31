"""The "Mobile Water" tab of the initialization view (#306): Core's count of the cells above the OWC whose water can
flow, per equilibration region (`arsnt deck init-mobile-water`, agugun/arsnt#766). Nothing is judged.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
                               QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import mobile_water_data as mdata
from .init_core_tab import InitCoreTab
from .init_zones_view import _text
from .plot_canvas import NativePlotCanvas


class NativeMobileWaterView(InitCoreTab):
    READ = 'read_mobile_water'
    NONE_LOADED = 'No mobile water loaded.'
    WHAT = 'mobile water'

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        bar = QHBoxLayout()
        bar.addWidget(QLabel('Equilibration region (EQLNUM):'))
        self.region_combo = QComboBox()
        self.region_combo.currentIndexChanged.connect(self._draw)
        bar.addWidget(self.region_combo)
        self.note_label = QLabel(self.NONE_LOADED)
        self.note_label.setWordWrap(True)
        bar.addWidget(self.note_label, 1)
        self.export_btn = QPushButton('Export Mobile Water CSV…')
        self.export_btn.setToolTip("Core's rows per region and per depth bin as CSV")
        self.export_btn.clicked.connect(self._export_dialog)
        bar.addWidget(self.export_btn)
        root.addLayout(bar)
        split = QSplitter(Qt.Horizontal)
        self.canvas = NativePlotCanvas()
        split.addWidget(self.canvas)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        split.addWidget(self.tree)
        split.setSizes([1000, 1000])                   # halves
        root.addWidget(split, 1)
        self.clear(self.NONE_LOADED)

    def set_theme(self, theme: str) -> None:
        self.canvas.set_theme(theme)

    def clear(self, message: str) -> None:
        self.data = None
        self.region_combo.blockSignals(True)
        self.region_combo.clear()
        self.region_combo.blockSignals(False)
        self.tree.clear()
        self.note_label.setText(message)
        self.canvas.clear(message)
        self.region_combo.setEnabled(False)
        self.export_btn.setEnabled(False)

    def set_data(self, data: dict) -> None:
        self.clear('')
        self.data = data
        self.region_combo.blockSignals(True)
        for r in data['regions']:
            self.region_combo.addItem(str(r['eqlnum']), r['eqlnum'])
        self.region_combo.blockSignals(False)
        headers, rows = mdata.table(data)
        self.tree.setColumnCount(len(headers))
        self.tree.setHeaderLabels(headers)
        self.tree.addTopLevelItems([QTreeWidgetItem([_text(v) for v in r]) for r in rows])
        self.region_combo.setEnabled(True)
        self.export_btn.setEnabled(bool(rows))
        self._draw()

    def _draw(self, *_args) -> None:
        if self.data is None:
            return
        eqlnum = self.region_combo.currentData()
        note, fig = mdata.note(self.data, eqlnum), mdata.depth_figure(self.data, eqlnum)
        self.note_label.setText(note)
        self.note_label.setToolTip(note)
        if fig is not None:
            self.canvas.set_figure(fig)
        else:
            r = mdata.region(self.data, eqlnum)
            self.canvas.clear(note if r is None or r['status'] != 'available' else
                              f'EQLNUM {eqlnum}: ' + ('no cell above the OWC.' if not r['above']['cells'] else
                                                      'no depth bins to draw.'))

    def export_csv(self, path: str | Path) -> Path:
        if self.data is None:
            raise ValueError('No mobile water loaded for CSV export.')
        dest = Path(path)
        dest.write_text(mdata.export_csv(self.data), encoding='utf-8')
        return dest

    def _export_dialog(self, *_args) -> None:
        if self.data is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export mobile water as CSV',
                                              f"deck_{self.data['deck']['id']}_mobile_water.csv", 'CSV files (*.csv)')
        if not path:
            return
        try:
            self.export_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export mobile water', str(exc))
