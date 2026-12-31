"""The "By Zone / Layer" tab of the initialization view (#304): Core's fluids in place and region numbers per stored
zone and per layer (`arsnt deck init-zones`, agugun/arsnt#757). Read when the tab is opened; an answer of another view
than the page shows is never drawn.
"""
from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import init_zones_data as zdata
from .backend import Connection, CoreCancel
from .init_state_view import REPLACED
from .plot_canvas import NativePlotCanvas
from .sim_state_view import ReadState, _stop_all

NONE_LOADED = 'No zones or layers loaded.'


def _text(v) -> str:
    return '—' if v is None else f'{v:.6g}' if isinstance(v, float) else str(v)


class NativeInitZonesView(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.target: tuple[Connection, int] | None = None
        self.data: dict | None = None
        self.view_sha256: str | None = None            # of the view the page shows
        self._generation = 0
        self._cancels: dict[int, CoreCancel] = {}
        self.destroyed.connect(partial(_stop_all, self._cancels))
        # the height the page's other tabs need, as the Initial State tab does (#298)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        bar = QHBoxLayout()
        self.by_combo, self.quantity_combo = QComboBox(), QComboBox()
        self.quantity_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for text, combo, slot in (('By', self.by_combo, self._show), ('Quantity', self.quantity_combo, self._draw)):
            bar.addWidget(QLabel(text))
            bar.addWidget(combo)
            combo.currentIndexChanged.connect(slot)
        self.note_label = QLabel(NONE_LOADED)
        self.note_label.setWordWrap(True)
        bar.addWidget(self.note_label, 1)
        self.export_fluids_btn = QPushButton('Export Fluids CSV…')
        self.export_regions_btn = QPushButton('Export Regions CSV…')
        for btn, table, what in ((self.export_fluids_btn, zdata.fluid_table, 'fluids'),
                                 (self.export_regions_btn, zdata.region_table, 'regions')):
            btn.setToolTip(f"Core's {what} by zone, where there are any, and by layer, as CSV")
            btn.clicked.connect(partial(self._export_dialog, table, what))
            bar.addWidget(btn)
        root.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        self.canvas = NativePlotCanvas()
        split.addWidget(self.canvas)
        self.tables = QTabWidget()
        self.fluid_tree, self.region_tree = QTreeWidget(), QTreeWidget()
        for tree, title in ((self.fluid_tree, 'Fluids in Place'), (self.region_tree, 'Regions')):
            tree.setRootIsDecorated(False)
            tree.setAlternatingRowColors(True)
            tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
            self.tables.addTab(tree, title)
        split.addWidget(self.tables)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        split.setSizes([1000, 1000])                   # halves
        root.addWidget(split, 1)
        self.clear(NONE_LOADED)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), 0)    # as above: QTabWidget asks for this whatever the policy

    # ---- what the page calls
    def set_theme(self, theme: str) -> None:
        self.canvas.set_theme(theme)

    def stop_reads(self) -> None:
        _stop_all(self._cancels)

    def invalidate(self, message: str = '') -> None:
        self._generation += 1
        self.stop_reads()
        self.target = None
        self.clear(message or NONE_LOADED)

    def load(self, connection: Connection, deck_id: int, view_sha256: str | None = None) -> None:
        self.invalidate('Reading from ARSNT Core…')
        self.target, self.view_sha256 = (connection, deck_id), view_sha256
        job = ReadState(self._generation, connection, deck_id, read='read_init_zones')
        self._cancels[self._generation] = job.cancel
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    @property
    def busy(self) -> bool:
        return bool(self._cancels)

    def _finished(self, generation: int, answer, error: str) -> None:
        self._cancels.pop(generation, None)
        if generation != self._generation or self.target is None:
            return                                     # another deck, or the page moved on
        if isinstance(answer, dict):
            self.clear(answer['not_declared'])
        elif error:
            self.clear(f'Could not read the zones and layers: {error}')
        elif self.view_sha256 is not None and answer[0]['view_sha256'] != self.view_sha256:
            self.clear(REPLACED)
        else:
            self.set_data(answer[0])
        self.changed.emit()

    # ---- the picture and the tables
    def clear(self, message: str) -> None:
        self.data = None
        for w in (self.by_combo, self.quantity_combo):
            w.blockSignals(True)
            w.clear()
            w.blockSignals(False)
        self.fluid_tree.clear()
        self.region_tree.clear()
        self.note_label.setText(message)
        self.canvas.clear(message)
        self._enable(False)

    def _enable(self, on: bool) -> None:
        for w in (self.by_combo, self.quantity_combo, self.export_fluids_btn, self.export_regions_btn):
            w.setEnabled(on)

    def set_data(self, data: dict) -> None:
        self.clear('')
        self.data = data
        for combo, items in ((self.by_combo, [(text, by) for by, text in zdata.GROUPS.items()
                                              if data[by]['status'] == 'available']),
                             (self.quantity_combo, [(text, q) for q, text in zdata.quantities(data)])):
            combo.blockSignals(True)
            for text, value in items:
                combo.addItem(text, value)
            combo.blockSignals(False)
        self._enable(True)
        self._show()

    def _show(self, *_args) -> None:
        by = self.by_combo.currentData()
        if self.data is None or by is None:
            return
        self.note_label.setText(zdata.note(self.data, by))
        self.note_label.setToolTip(self.note_label.text())
        for tree, table in ((self.fluid_tree, zdata.fluid_table), (self.region_tree, zdata.region_table)):
            headers, rows = table(self.data, by)
            tree.clear()
            tree.setColumnCount(len(headers))
            tree.setHeaderLabels(headers)
            tree.addTopLevelItems([QTreeWidgetItem([_text(v) for v in r]) for r in rows])
        self._draw()

    def _draw(self, *_args) -> None:
        by, quantity = self.by_combo.currentData(), self.quantity_combo.currentData()
        if self.data is None or by is None or quantity is None:
            return
        fig = zdata.group_figure(self.data, by, quantity)
        if fig is not None:
            self.canvas.set_figure(fig)
        else:
            self.canvas.clear(f'No {by} to draw.')

    # ---- CSV
    def export_csv(self, path: str | Path, table) -> Path:
        if self.data is None:
            raise ValueError('No zones or layers loaded for CSV export.')
        dest = Path(path)
        dest.write_text(zdata.export_csv(self.data, table), encoding='utf-8')
        return dest

    def _export_dialog(self, table, what: str, *_args) -> None:
        if self.data is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, f'Export {what} by zone and layer as CSV',
                                              f"deck_{self.data['deck']['id']}_{what}_by_zone_layer.csv",
                                              'CSV files (*.csv)')
        if not path:
            return
        try:
            self.export_csv(path, table)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, f'Could not export {what} by zone and layer', str(exc))
