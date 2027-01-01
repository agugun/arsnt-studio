"""Native read-only Initialization & FIP QA/QC view for Core's declared init dataset v1 (#173)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader
from .fluid_view import _Signals
from . import init_data as idata
from .init_state_view import NativeInitStateView
from .init_zones_view import NativeInitZonesView
from .mobile_water_view import NativeMobileWaterView
from .plot_canvas import NativePlotCanvas


def _fmt(val) -> str:
    if val is None or val == '':
        return '—'
    if isinstance(val, bool):
        return 'yes' if val else 'no'
    if isinstance(val, float):
        return f'{val:.6g}'
    return str(val)


def _make_tree(headers: list[str]) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setRootIsDecorated(False)
    tree.setAlternatingRowColors(True)
    tree.setColumnCount(len(headers))
    tree.setHeaderLabels(headers)
    tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
    tree.header().setStretchLastSection(True)
    return tree


class ReadInit(QRunnable):
    def __init__(self, generation: int, connection: Connection, deck_id: int):
        super().__init__()
        self.generation, self.connection, self.deck_id = generation, connection, deck_id
        self.signals = _Signals()

    def run(self):
        try:
            data = StudyReader(self.connection).read_init_qc_data(self.deck_id)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, data, '')


class NativeInitQCView(QWidget):
    """Read-only native Qt view for Core's ``arsnt.init_qc_dataset`` v1 payload."""

    changed = Signal()
    open_geo_cell = Signal(int, list, str)  # geo version id, [I, J, K], source label (#291)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._generation = 0
        self.target: tuple[Connection, int] | None = None
        self.loading = False
        self._dataset: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.header_label = QLabel('No initialization / FIP QA/QC dataset loaded.')
        self.header_label.setWordWrap(True)
        root.addWidget(self.header_label)

        self.summary_label = QLabel('')
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)

        self.notice_label = QLabel('')
        self.notice_label.setWordWrap(True)
        root.addWidget(self.notice_label)

        # #277 D5: a view that no longer describes the deck (agugun/arsnt#622) says so above everything it shows.
        self.currency_label = QLabel('')
        self.currency_label.setWordWrap(True)
        self.currency_label.setStyleSheet(
            'QLabel { background: #FDECEA; color: #8B1A1A; border: 1px solid #E0A0A0; padding: 6px; }')
        self.currency_label.setVisible(False)
        root.addWidget(self.currency_label)

        ctrl = QHBoxLayout()
        self.export_fip_btn = QPushButton('Export FIP CSV…')
        self.export_fip_btn.setToolTip('Export stored field and regional Fluids-in-Place as CSV')
        self.export_fip_btn.clicked.connect(self._export_fip_dialog)
        self.export_fip_btn.setEnabled(False)
        ctrl.addWidget(self.export_fip_btn)

        self.export_components_btn = QPushButton('Export Components CSV…')
        self.export_components_btn.setToolTip('Export linked deck component revisions as CSV')
        self.export_components_btn.clicked.connect(self._export_components_dialog)
        self.export_components_btn.setEnabled(False)
        ctrl.addWidget(self.export_components_btn)

        self.export_fip_closure_btn = QPushButton('Export FIP Closure CSV…')
        self.export_fip_closure_btn.setToolTip('Export regional-vs-field FIP closure reconciliation as CSV')
        self.export_fip_closure_btn.clicked.connect(self._export_fip_closure_dialog)
        self.export_fip_closure_btn.setEnabled(False)
        ctrl.addWidget(self.export_fip_closure_btn)

        self.export_deck_checks_btn = QPushButton('Export Checks CSV…')
        self.export_deck_checks_btn.setToolTip('Export Core deck/initialization consistency checks as CSV')
        self.export_deck_checks_btn.clicked.connect(self._export_deck_checks_dialog)
        self.export_deck_checks_btn.setEnabled(False)
        ctrl.addWidget(self.export_deck_checks_btn)

        self.export_independent_fip_btn = self._export_button(
            'Export Cells vs Flow CSV…', 'Export Core\'s fluid in place from the cells beside Flow\'s as CSV',
            self._export_independent_fip_dialog, ctrl)
        self.export_depth_profiles_btn = self._export_button(
            'Export Depth Bins CSV…', 'Export Core\'s depth bins as CSV: pressures, saturations, Rs, Rv, densities',
            self._export_depth_profiles_dialog, ctrl)
        self.export_region_references_btn = self._export_button(
            'Export Region References CSV…', 'Export Core\'s region number and table references as CSV',
            self._export_region_references_dialog, ctrl)
        self.export_coverage_btn = self._export_button(
            'Export Coverage CSV…', 'Export Core\'s table coverage of the initial state as CSV',
            self._export_coverage_dialog, ctrl)
        self.export_connections_btn = self._export_button(
            'Export Connections CSV…', 'Export Core\'s well connections against the initialized grid as CSV',
            self._export_connections_dialog, ctrl)
        ctrl.addStretch(1)
        root.addLayout(ctrl)

        splitter = QSplitter(Qt.Vertical)
        root.addWidget(splitter, 1)

        # Upper: Plot tabs
        self.plot_tabs = QTabWidget()
        self.fip_canvas = NativePlotCanvas()
        self.region_canvas = NativePlotCanvas()
        self.independent_fip_canvas = NativePlotCanvas()
        self.depth_canvas = NativePlotCanvas()
        self.pv_depth_canvas = NativePlotCanvas()
        self.ratio_canvas = NativePlotCanvas()
        self.saturation_canvas = NativePlotCanvas()
        self.density_canvas = NativePlotCanvas()
        self.difference_canvas = NativePlotCanvas()
        self.coverage_canvas = NativePlotCanvas()
        self._all_canvases = (self.fip_canvas, self.region_canvas, self.independent_fip_canvas, self.depth_canvas,
                              self.pv_depth_canvas, self.ratio_canvas, self.saturation_canvas,
                              self.density_canvas, self.difference_canvas,
                              self.coverage_canvas)
        self.plot_tabs.addTab(self.fip_canvas, 'Field Fluids-in-Place')
        self.plot_tabs.addTab(self.region_canvas, 'Regional Fluids-in-Place')

        fip_page = QWidget()                            # #277 D2
        fip_box = QVBoxLayout(fip_page)
        fip_box.setContentsMargins(0, 0, 0, 0)
        self.independent_fip_basis = QLabel('')
        self.independent_fip_basis.setWordWrap(True)
        fip_box.addWidget(self.independent_fip_basis)
        fip_box.addWidget(self.independent_fip_canvas, 1)
        self.plot_tabs.addTab(fip_page, 'Fluid in Place: Cells vs Flow')

        depth_page = QWidget()                          # #277 D3: one EQLNUM region at a time
        depth_box = QVBoxLayout(depth_page)
        depth_box.setContentsMargins(0, 0, 0, 0)
        pick = QHBoxLayout()
        pick.addWidget(QLabel('Equilibration region (EQLNUM):'))
        self.depth_region_combo = QComboBox()
        self.depth_region_combo.currentIndexChanged.connect(self._draw_depth_profile)
        pick.addWidget(self.depth_region_combo)
        self.depth_note = QLabel('')
        self.depth_note.setWordWrap(True)
        pick.addWidget(self.depth_note, 1)
        depth_box.addLayout(pick)
        depth_box.addWidget(self.depth_canvas, 1)
        self.plot_tabs.addTab(depth_page, 'Depth Profiles')

        pv_page = QWidget()                             # #292: bin pore volume & cell count by depth
        pv_box = QVBoxLayout(pv_page)
        pv_box.setContentsMargins(0, 0, 0, 0)
        pv_pick = QHBoxLayout()
        pv_pick.addWidget(QLabel('Equilibration region (EQLNUM):'))
        self.pv_region_combo = QComboBox()
        self.pv_region_combo.currentIndexChanged.connect(self._draw_pv_depth_profile)
        pv_pick.addWidget(self.pv_region_combo)
        self.pv_depth_note = QLabel('')
        self.pv_depth_note.setWordWrap(True)
        pv_pick.addWidget(self.pv_depth_note, 1)
        pv_box.addLayout(pv_pick)
        pv_box.addWidget(self.pv_depth_canvas, 1)
        self.plot_tabs.addTab(pv_page, 'Pore Volume by Depth')

        ratio_page = QWidget()                          # #296: Rs and Rv by depth
        ratio_box = QVBoxLayout(ratio_page)
        ratio_box.setContentsMargins(0, 0, 0, 0)
        ratio_pick = QHBoxLayout()
        ratio_pick.addWidget(QLabel('Equilibration region (EQLNUM):'))
        self.ratio_region_combo = QComboBox()
        self.ratio_region_combo.currentIndexChanged.connect(self._draw_ratios)
        ratio_pick.addWidget(self.ratio_region_combo)
        self.ratio_note = QLabel('')
        self.ratio_note.setWordWrap(True)
        ratio_pick.addWidget(self.ratio_note, 1)
        ratio_box.addLayout(ratio_pick)
        ratio_box.addWidget(self.ratio_canvas, 1)
        self.plot_tabs.addTab(ratio_page, 'Rs and Rv by Depth')

        self.density_region_combo, self.density_note = self._depth_tab(        # #300
            'Densities', self.density_canvas, self._draw_densities)
        self.difference_region_combo, self.difference_note = self._depth_tab(
            'Hydrostatic Difference', self.difference_canvas, self._draw_difference)

        sat_page = QWidget()                            # #296: Core's saturation histograms
        sat_box = QVBoxLayout(sat_page)
        sat_box.setContentsMargins(0, 0, 0, 0)
        sat_pick = QHBoxLayout()
        sat_pick.addWidget(QLabel('Equilibration region (EQLNUM):'))
        self.saturation_region_combo = QComboBox()
        self.saturation_region_combo.currentIndexChanged.connect(self._draw_saturations)
        sat_pick.addWidget(self.saturation_region_combo)
        sat_pick.addWidget(QLabel('By:'))
        self.saturation_weight_combo = QComboBox()
        self.saturation_weight_combo.addItem('Cell count', 'cells')
        self.saturation_weight_combo.addItem('Pore volume', 'pore_volume')
        self.saturation_weight_combo.currentIndexChanged.connect(self._draw_saturations)
        sat_pick.addWidget(self.saturation_weight_combo)
        self.saturation_note = QLabel('')
        self.saturation_note.setWordWrap(True)
        sat_pick.addWidget(self.saturation_note, 1)
        self.export_saturations_btn = self._export_button(
            'Export Histograms CSV…', 'Export Core\'s initial saturation histograms as CSV',
            self._export_saturations_dialog, sat_pick)
        sat_box.addLayout(sat_pick)
        sat_box.addWidget(self.saturation_canvas, 1)
        self.plot_tabs.addTab(sat_page, 'Saturation Histograms')

        # one EQLNUM selection for every tab that has one (#296)
        self._region_combos = (self.depth_region_combo, self.pv_region_combo, self.ratio_region_combo,
                               self.saturation_region_combo, self.density_region_combo,
                               self.difference_region_combo)
        for combo in self._region_combos:
            combo.currentIndexChanged.connect(lambda _i, c=combo: self._share_region(c))

        self.initial_state = NativeInitStateView(self)  # #298: read from Core when its tab is opened
        self.initial_state.open_geo_cell.connect(self.open_geo_cell)
        self.plot_tabs.addTab(self.initial_state, 'Initial State')
        self.init_zones = NativeInitZonesView(self)     # #304: likewise
        self.plot_tabs.addTab(self.init_zones, 'By Zone / Layer')
        self.mobile_water = NativeMobileWaterView(self)  # #306: likewise
        self.plot_tabs.addTab(self.mobile_water, 'Mobile Water')
        self.core_tabs = (self.initial_state, self.init_zones, self.mobile_water)
        self.plot_tabs.currentChanged.connect(self._follow_initial_state)

        cov_page = QWidget()                            # #281 D2: the range chart, one table and column at a time
        cov_box = QVBoxLayout(cov_page)
        cov_box.setContentsMargins(0, 0, 0, 0)
        cov_pick = QHBoxLayout()
        cov_pick.addWidget(QLabel('Table and column:'))
        self.coverage_combo = QComboBox()
        self.coverage_combo.currentIndexChanged.connect(self._draw_coverage)
        cov_pick.addWidget(self.coverage_combo)
        cov_pick.addStretch(1)
        cov_box.addLayout(cov_pick)
        self.coverage_notes = QLabel('')
        self.coverage_notes.setWordWrap(True)
        cov_box.addWidget(self.coverage_notes)
        cov_box.addWidget(self.coverage_canvas, 1)
        self.plot_tabs.addTab(cov_page, 'Table Coverage')
        splitter.addWidget(self.plot_tabs)

        # Lower: Components, FIP table, FIP Closure, Deck Checks, Init Checks, Acceptance Gate
        self.table_tabs = QTabWidget()
        self.components_table = _make_tree(['Kind', 'Model', 'Version', 'Version ID', 'Status', 'Unit System'])
        self.fip_table = _make_tree(['Scope / Region', 'Quantity', 'Value', 'Unit'])
        self.fip_closure_table = _make_tree([
            'Phase', 'Field Key', 'Field Total', 'Region Sum', 'Abs Delta', 'Rel Delta', 'Unit', 'Closed',
        ])
        self.deck_checks_table = _make_tree(['Area', 'Check', 'Status', 'Detail'])
        self.checks_table = _make_tree(['Check', 'Status', 'Detail'])
        self.gate_table = _make_tree(['Field', 'Value'])
        self.independent_fip_table = _make_tree([
            'Scope', 'Component', 'Flow Vector', 'Unit', 'Core (cells)', 'Flow', 'Abs Delta', 'Rel Delta', 'Status',
            'Reason',
        ])
        self.depth_bins_table = _make_tree(['EQLNUM', 'Top', 'Bottom', 'Cells', 'Pore Volume'])
        self.region_refs_table = _make_tree(['Array', 'Value', 'Cells', 'Pore Volume', 'Status', 'Missing', 'Note'])
        self.unused_tables_table = _make_tree(['Array', 'Table', 'Value'])
        refs_page = QWidget()
        refs_box = QVBoxLayout(refs_page)
        refs_box.setContentsMargins(0, 0, 0, 0)
        refs_box.addWidget(self.region_refs_table, 3)
        refs_box.addWidget(QLabel('Stored tables no active cell uses (listed, not judged):'))
        refs_box.addWidget(self.unused_tables_table, 1)

        self.coverage_table = _make_tree([
            'Array', 'Table', 'Column', 'Value', 'Table Min', 'Table Max', 'Cells Min', 'Cells Max', 'Cells',
            'Pore Volume', 'Below Cells', 'Below PV', 'Above Cells', 'Above PV', 'Non-finite', 'Status', 'Reason',
        ])
        conn_page = QWidget()                           # #281 D3
        conn_box = QVBoxLayout(conn_page)
        conn_box.setContentsMargins(0, 0, 0, 0)
        self.connection_flags_label = QLabel('')
        self.connection_flags_label.setWordWrap(True)
        conn_box.addWidget(self.connection_flags_label)
        self.wells_table = _make_tree(['Well', 'Defined Step', 'Defined Date', 'Connections Step', 'Connections Date',
                                       'COMPDAT Step', 'Connections', 'Note'])
        conn_box.addWidget(self.wells_table, 1)
        conn_actions = QHBoxLayout()
        self.only_flagged_check = QCheckBox('Only connections with a flag')
        self.only_flagged_check.toggled.connect(self._fill_connections)
        conn_actions.addWidget(self.only_flagged_check)
        conn_actions.addStretch()
        self.open_connection_geo_btn = QPushButton('Open in Geo Viewer')
        self.open_connection_geo_btn.setEnabled(False)
        self.open_connection_geo_btn.setToolTip('Select a well connection or repeated cell to open in the Geo spatial viewer')
        self.open_connection_geo_btn.clicked.connect(self._open_selected_connection_in_geo)
        conn_actions.addWidget(self.open_connection_geo_btn)
        conn_box.addLayout(conn_actions)
        self.connections_table = _make_tree([
            'Well', 'I', 'J', 'K', 'State', 'In Schedule', 'Active', 'CF', 'Connection Depth', 'Cell Depth', 'EQLNUM',
            'Below OWC By', 'Above GOC By', 'SWAT', 'SGAS', 'Flags',
        ])
        self.connections_table.itemSelectionChanged.connect(
            lambda: self._on_connection_table_selected(self.connections_table)
        )
        self.connections_table.itemDoubleClicked.connect(self._open_item_in_geo)
        conn_box.addWidget(self.connections_table, 3)
        conn_box.addWidget(QLabel(
            'Cells two COMPDAT records connect (each record\'s typed factor, 0 meaning computed):'))
        self.repeated_cells_table = _make_tree(['Well', 'I', 'J', 'K', 'Records'])
        self.repeated_cells_table.itemSelectionChanged.connect(
            lambda: self._on_connection_table_selected(self.repeated_cells_table)
        )
        self.repeated_cells_table.itemDoubleClicked.connect(self._open_item_in_geo)
        conn_box.addWidget(self.repeated_cells_table, 1)
        self._active_conn_table: QTreeWidget = self.connections_table
        conn_box.addWidget(QLabel('COMPDAT records Core did not expand:'))
        self.unexpanded_table = _make_tree(['Well', 'Step', 'Reason'])
        conn_box.addWidget(self.unexpanded_table, 1)

        self.table_tabs.addTab(self.components_table, 'Components')
        self.table_tabs.addTab(self.fip_table, 'Fluids-in-Place')
        self.table_tabs.addTab(self.fip_closure_table, 'FIP Closure')
        self.table_tabs.addTab(self.deck_checks_table, 'Deck Checks')
        self.table_tabs.addTab(self.checks_table, 'Init Checks')
        self.table_tabs.addTab(self.independent_fip_table, 'FIP: Cells vs Flow')
        self.table_tabs.addTab(self.depth_bins_table, 'Depth Profile Bins')
        self.table_tabs.addTab(refs_page, 'Region References')
        self.table_tabs.addTab(self.coverage_table, 'Table Coverage')
        self.table_tabs.addTab(conn_page, 'Well Connections')
        self.table_tabs.addTab(self.gate_table, 'Acceptance Gate')
        splitter.addWidget(self.table_tabs)

    def _depth_tab(self, title: str, canvas: NativePlotCanvas, draw) -> tuple[QComboBox, QLabel]:
        """A tab of one plot by depth: the region to show, a note, and the plot."""
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        pick = QHBoxLayout()
        pick.addWidget(QLabel('Equilibration region (EQLNUM):'))
        combo = QComboBox()
        combo.currentIndexChanged.connect(draw)
        pick.addWidget(combo)
        note = QLabel('')
        note.setWordWrap(True)
        pick.addWidget(note, 1)
        box.addLayout(pick)
        box.addWidget(canvas, 1)
        self.plot_tabs.addTab(page, title)
        return combo, note

    @staticmethod
    def _export_button(text: str, tip: str, slot, layout: QHBoxLayout) -> QPushButton:
        btn = QPushButton(text)
        btn.setToolTip(tip)
        btn.clicked.connect(slot)
        btn.setEnabled(False)
        layout.addWidget(btn)
        return btn

    def set_theme(self, theme: str) -> None:
        for canvas in self._all_canvases:
            canvas.set_theme(theme)
        for tab in self.core_tabs:
            tab.set_theme(theme)

    def reset_zoom(self) -> None:
        current = self.plot_tabs.currentWidget()
        if not isinstance(current, NativePlotCanvas):
            current = current.findChild(NativePlotCanvas) if current is not None else None
        if isinstance(current, NativePlotCanvas):
            current.reset_view()

    def invalidate(self, message: str = 'No stored initialization / FIP deck loaded.') -> None:
        self._generation += 1
        self.target = None
        self.loading = False
        self.clear(message)
        self.changed.emit()

    def load(self, connection: Connection, deck_id: int) -> None:
        self.invalidate()
        self.target = (connection, deck_id)
        self.loading = True
        self.header_label.setText(f'Deck #{deck_id} — loading stored initialization & FIP QA/QC…')
        self.notice_label.setText('Read-only inspection; human acceptance required.')
        job = ReadInit(self._generation, connection, deck_id)
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)
        self.changed.emit()

    def decision_identity(self):
        """The exact current initialization view displayed by this read-only inspector."""
        if self.target is None or self.loading or self._dataset is None:
            return None
        iv = self._dataset.get('init_view') or {}
        gate = self._dataset.get('acceptance_gate') or {}
        digest = iv.get('view_sha256')
        if (self._dataset['deck']['id'] != self.target[1] or iv.get('status') != 'available'
                or iv.get('current') is not True or not digest or gate.get('view_sha256') != digest
                or gate.get('view_current') is not True):
            return None
        return (*self.target, digest)

    def refresh(self) -> None:
        if self.target and not self.loading:
            self.load(*self.target)

    def _finished(self, generation: int, data: dict | None, error: str) -> None:
        if generation != self._generation or self.target is None:
            return
        connection, deck_id = self.target
        self.loading = False
        try:
            if Connection.load(connection.config) != connection:
                raise ValueError('Workspace storage paths changed. Reopen the configuration.')
            if error:
                raise ValueError(error)
            if not isinstance(data, dict) or (data.get('deck') or {}).get('id') != deck_id:
                raise ValueError('Core returned another deck.')
            self.set_dataset(data)
        except Exception as exc:
            self.clear(f'Could not load stored initialization QA/QC: {exc}')
            self.notice_label.setText('Read-only inspection; human acceptance required.')
        self.changed.emit()

    def _update_export_controls(self) -> None:
        has_ds = self._dataset is not None
        iv_ok = has_ds and (self._dataset.get('init_view') or {}).get('status') == 'available'
        has_fip = iv_ok and bool((self._dataset.get('init_view') or {}).get('in_place')
                                 or (self._dataset.get('init_view') or {}).get('regions'))
        has_comps = has_ds and bool(self._dataset.get('components'))
        fip_rec = self._dataset.get('fip_reconciliation') if has_ds else None
        has_closure = (
            isinstance(fip_rec, dict)
            and fip_rec.get('status') == 'available'
            and any(isinstance(p, dict) for p in (fip_rec.get('phases') or []))
        )
        dc = self._dataset.get('deck_checks') if has_ds else None
        has_deck_checks = (
            isinstance(dc, dict)
            and dc.get('status') == 'available'
            and any(isinstance(c, dict) for c in (dc.get('checks') or []))
        )
        self.export_fip_btn.setEnabled(bool(has_fip))
        self.export_components_btn.setEnabled(bool(has_comps))
        self.export_fip_closure_btn.setEnabled(bool(has_closure))
        self.export_deck_checks_btn.setEnabled(bool(has_deck_checks))
        self.export_independent_fip_btn.setEnabled(has_ds and bool(idata.independent_fip_rows(self._dataset)))
        self.export_depth_profiles_btn.setEnabled(has_ds and bool(idata.depth_profile_rows(self._dataset)))
        self.export_saturations_btn.setEnabled(has_ds and bool(idata.saturation_regions(self._dataset)))
        self.export_region_references_btn.setEnabled(
            has_ds and bool(idata.region_reference_rows(self._dataset) or idata.unused_tables(self._dataset)))
        self.export_coverage_btn.setEnabled(has_ds and bool(idata.coverage_rows(self._dataset)))
        self.export_connections_btn.setEnabled(has_ds and bool(idata.connection_rows(self._dataset)))

    def export_fip_csv(self, path: str | Path) -> Path:
        """Write stored field & regional Fluids-in-Place to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No initialization dataset loaded for FIP CSV export.')
        dest = Path(path)
        dest.write_text(idata.export_fip_csv(self._dataset), encoding='utf-8')
        return dest

    def export_components_csv(self, path: str | Path) -> Path:
        """Write linked component revisions to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No initialization dataset loaded for components CSV export.')
        dest = Path(path)
        dest.write_text(idata.export_components_csv(self._dataset), encoding='utf-8')
        return dest

    def export_fip_closure_csv(self, path: str | Path) -> Path:
        """Write regional-vs-field FIP closure reconciliation to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No initialization dataset loaded for FIP closure CSV export.')
        dest = Path(path)
        dest.write_text(idata.export_fip_closure_csv(self._dataset), encoding='utf-8')
        return dest

    def export_deck_checks_csv(self, path: str | Path) -> Path:
        """Write Core deck/initialization consistency checks to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No initialization dataset loaded for deck checks CSV export.')
        dest = Path(path)
        dest.write_text(idata.export_deck_checks_csv(self._dataset), encoding='utf-8')
        return dest

    def _export_csv(self, path: str | Path, build, what: str) -> Path:
        if self._dataset is None:
            raise ValueError(f'No initialization dataset loaded for {what} CSV export.')
        dest = Path(path)
        dest.write_text(build(self._dataset), encoding='utf-8')
        return dest

    def export_independent_fip_csv(self, path: str | Path) -> Path:
        """Write Core's fluid in place from the cells beside Flow's to CSV at ``path`` (#277)."""
        return self._export_csv(path, idata.export_independent_fip_csv, 'cells vs Flow')

    def export_depth_profiles_csv(self, path: str | Path) -> Path:
        """Write Core's depth profile bins, every region, to CSV at ``path`` (#277)."""
        return self._export_csv(path, idata.export_depth_profiles_csv, 'depth profile')

    def export_saturation_distributions_csv(self, path: str | Path) -> Path:
        """Write Core's saturation histograms, every region, to CSV at ``path`` (#296)."""
        return self._export_csv(path, idata.export_saturation_distributions_csv, 'saturation histogram')

    def export_region_references_csv(self, path: str | Path) -> Path:
        """Write Core's region references and unused tables to CSV at ``path`` (#277)."""
        return self._export_csv(path, idata.export_region_references_csv, 'region references')

    def _save_dialog(self, title: str, suffix: str, export) -> None:
        if self._dataset is None:
            return
        deck_id = (self._dataset.get('deck') or {}).get('id', 'deck')
        path, _ = QFileDialog.getSaveFileName(self, title, f'deck_{deck_id}_{suffix}.csv', 'CSV files (*.csv)')
        if not path:
            return
        try:
            export(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, f'Could not {title[0].lower()}{title[1:]}', str(exc))

    def export_coverage_csv(self, path: str | Path) -> Path:
        """Write Core's table coverage rows to CSV at ``path`` (#281)."""
        return self._export_csv(path, idata.export_coverage_csv, 'table coverage')

    def export_connections_csv(self, path: str | Path) -> Path:
        """Write Core's well connection rows to CSV at ``path`` (#281)."""
        return self._export_csv(path, idata.export_connections_csv, 'well connections')

    def _export_coverage_dialog(self) -> None:
        self._save_dialog('Export table coverage as CSV', 'table_coverage', self.export_coverage_csv)

    def _export_connections_dialog(self) -> None:
        self._save_dialog('Export well connections as CSV', 'well_connections', self.export_connections_csv)

    def _export_independent_fip_dialog(self) -> None:
        self._save_dialog('Export fluid in place, cells vs Flow, as CSV', 'fip_cells_vs_flow',
                          self.export_independent_fip_csv)

    def _export_depth_profiles_dialog(self) -> None:
        self._save_dialog('Export depth profile bins as CSV', 'depth_bins', self.export_depth_profiles_csv)

    def _export_saturations_dialog(self) -> None:
        self._save_dialog('Export saturation histograms as CSV', 'saturation_histograms',
                          self.export_saturation_distributions_csv)

    def _export_region_references_dialog(self) -> None:
        self._save_dialog('Export region references as CSV', 'region_references', self.export_region_references_csv)

    def _export_fip_dialog(self) -> None:
        if self._dataset is None:
            return
        deck_id = (self._dataset.get('deck') or {}).get('id', 'deck')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export Fluids-in-Place as CSV', f'deck_{deck_id}_fip.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_fip_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export FIP CSV', str(exc))

    def _export_components_dialog(self) -> None:
        if self._dataset is None:
            return
        deck_id = (self._dataset.get('deck') or {}).get('id', 'deck')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export deck components as CSV', f'deck_{deck_id}_components.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_components_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export components CSV', str(exc))

    def _export_fip_closure_dialog(self) -> None:
        if self._dataset is None:
            return
        deck_id = (self._dataset.get('deck') or {}).get('id', 'deck')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export regional FIP closure as CSV', f'deck_{deck_id}_fip_closure.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_fip_closure_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export FIP closure CSV', str(exc))

    def _export_deck_checks_dialog(self) -> None:
        if self._dataset is None:
            return
        deck_id = (self._dataset.get('deck') or {}).get('id', 'deck')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export deck consistency checks as CSV', f'deck_{deck_id}_checks.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_deck_checks_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export deck checks CSV', str(exc))

    def clear(self, message: str = 'No initialization / FIP QA/QC dataset loaded.') -> None:
        self._dataset = None
        for tab in self.core_tabs:
            tab.invalidate()
        self.header_label.setText(message)
        self.summary_label.setText('')
        self.notice_label.setText('')
        self.currency_label.setText('')
        self.currency_label.setVisible(False)
        self.independent_fip_basis.setText('')
        self.depth_note.setText('')
        for combo in self._region_combos:
            combo.blockSignals(True)
            combo.clear()
            combo.blockSignals(False)
        self.coverage_combo.blockSignals(True)
        self.coverage_combo.clear()
        self.coverage_combo.blockSignals(False)
        self.coverage_notes.setText('')
        self.connection_flags_label.setText('')
        for canvas in self._all_canvases:
            canvas.clear(message)
        for tbl in (
            self.components_table, self.fip_table, self.fip_closure_table,
            self.deck_checks_table, self.checks_table, self.gate_table,
            self.independent_fip_table, self.depth_bins_table, self.region_refs_table, self.unused_tables_table,
            self.coverage_table, self.wells_table, self.connections_table, self.repeated_cells_table,
            self.unexpanded_table,
        ):
            tbl.clear()
        self._update_export_controls()

    def set_dataset(self, dataset: dict) -> None:
        self._dataset = dataset
        for tab in self.core_tabs:
            tab.invalidate()
        deck = dataset['deck']
        counts = dataset['counts']
        gate = dataset['acceptance_gate']
        iv = dataset['init_view']
        self._update_export_controls()

        units_txt = ', '.join(gate.get('unit_systems') or []) or 'not recorded'
        self.header_label.setText(
            f"Deck #{deck['id']} ({deck['name']}, origin: {deck.get('origin') or '—'}) · "
            f"status: {deck['status']} · "
            f"components approved: {counts.get('approved_components', 0)}/{counts.get('components', 0)} · "
            f"units: {units_txt} · "
            f"review state: {gate.get('review_state', 'pending')}"
        )

        if iv['status'] == 'available':
            ip = iv.get('in_place') or {}
            u = iv.get('units') or {}
            fip_parts = [
                f"{k}: {_fmt(ip[k])} {u.get(k, '')}".strip()
                for k in ('FOIP', 'FGIP', 'FWIP', 'FPR') if k in ip
            ]
            fip_txt = ', '.join(fip_parts) or 'no FIP quantities recorded'
        else:
            fip_txt = f"init_view {iv['status']} ({iv.get('reason') or 'unavailable'})"

        self.summary_label.setText(
            f"{fip_txt} · Regions: {counts.get('regions', 0)} · "
            f"Checks: {counts.get('checks', 0)} ({counts.get('warn_checks', 0)} warn, {counts.get('fail_checks', 0)} fail)"
        )

        gaps = ', '.join(str(g) for g in dataset.get('scope_gaps') or []) or 'none'
        state = gate.get('review_state', 'pending')
        stale_warn = 'STALE ACCEPTANCE (init_view hash changed since acceptance) · ' if state == 'stale_acceptance' else ''
        fip_rec = dataset.get('fip_reconciliation')
        fip_warn = (
            'REGIONAL FIP CLOSURE MISMATCH · '
            if isinstance(fip_rec, dict)
            and fip_rec.get('status') == 'available'
            and fip_rec.get('all_closed') is False
            else ''
        )
        dc = dataset.get('deck_checks')
        dc_warn = (
            'DECK CONSISTENCY CHECK FAILURES · '
            if isinstance(dc, dict)
            and dc.get('status') == 'available'
            and int((dc.get('counts') or {}).get('fail', 0) or 0) > 0
            else ''
        )
        current = iv.get('current')
        cur_warn = 'VIEW NOT CURRENT · ' if current is False else ''
        if current is False:
            self.currency_label.setText(
                f"This initialization view no longer describes the deck: "
                f"{iv.get('not_current_reason') or 'no reason given'}. Make it again: arsnt deck init {deck['id']}. "
                f"Its fluids in place, depth profiles and region references describe the earlier deck.")
        self.currency_label.setVisible(current is False)
        self.notice_label.setText(
            f"{cur_warn}{stale_warn}{fip_warn}{dc_warn}Read-only Core snapshot ({dataset['stored_source_fingerprint'][:36]}…) · "
            f"scope gaps: {gaps} · human acceptance required."
        )

        self._populate_tables(dataset)

        fip_fig = idata.fip_bar_figure(dataset)
        if fip_fig is not None:
            self.fip_canvas.set_figure(fip_fig)
        else:
            self.fip_canvas.clear('No stored field fluids-in-place for plot.')

        reg_fig = idata.region_fip_figure(dataset)
        if reg_fig is not None:
            self.region_canvas.set_figure(reg_fig)
        else:
            self.region_canvas.clear('No stored regional fluids-in-place for plot.')

        status, why = idata.block_state(dataset, 'independent_fip')
        basis = (dataset.get('independent_fip') or {}).get('basis') if status == 'available' else None
        if isinstance(basis, dict):
            self.independent_fip_basis.setText(' · '.join(
                f'{k.replace("_", " ")}: {_fmt(v)}' for k, v in basis.items() if k != 'judged')
                + ' · no tolerance: reported, not judged (Core)')
        else:
            self.independent_fip_basis.setText(f'Fluid in place from the cells: {status} ({why or "no reason"})')
        ifig = idata.independent_fip_figure(dataset)
        if ifig is not None:
            self.independent_fip_canvas.set_figure(ifig)
        else:
            self.independent_fip_canvas.clear(f'Fluid in place from the cells: {status}'
                                              + (f' ({why})' if why else ''))

        self.depth_region_combo.blockSignals(True)
        self.depth_region_combo.clear()
        for eqlnum in idata.depth_profile_regions(dataset):
            self.depth_region_combo.addItem(str(eqlnum), eqlnum)
        self.depth_region_combo.blockSignals(False)
        self._draw_depth_profile()

        self.pv_region_combo.blockSignals(True)
        self.pv_region_combo.clear()
        for eqlnum in idata.depth_profile_regions(dataset):
            self.pv_region_combo.addItem(str(eqlnum), eqlnum)
        self.pv_region_combo.blockSignals(False)
        self._draw_pv_depth_profile()

        for combo, regions in ((self.ratio_region_combo, idata.depth_profile_regions(dataset)),
                               (self.density_region_combo, idata.depth_profile_regions(dataset)),
                               (self.difference_region_combo, idata.depth_profile_regions(dataset)),
                               (self.saturation_region_combo, idata.saturation_regions(dataset))):
            combo.blockSignals(True)
            combo.clear()
            for eqlnum in regions:
                combo.addItem(str(eqlnum), eqlnum)
            combo.blockSignals(False)
        self._draw_ratios()
        self._draw_densities()
        self._draw_difference()
        self._draw_saturations()

        self.coverage_combo.blockSignals(True)
        self.coverage_combo.clear()
        for choice in idata.coverage_choices(dataset):
            self.coverage_combo.addItem(' · '.join(choice), choice)
        self.coverage_combo.blockSignals(False)
        status, why = idata.block_state(dataset, 'table_coverage')
        self.coverage_notes.setText('\n'.join(idata.coverage_notes(dataset))
                                    or f'Table coverage: {status}' + (f' ({why})' if why else ''))
        self._draw_coverage()
        self._follow_initial_state()

    def _draw_coverage(self, *_args) -> None:
        if self._dataset is None:
            return
        choice = self.coverage_combo.currentData()
        if choice is None:
            status, why = idata.block_state(self._dataset, 'table_coverage')
            self.coverage_canvas.clear(f'Table coverage: {status}' + (f' ({why})' if why and status != 'available'
                                                                       else ': no evaluated table to draw'))
            return
        fig = idata.coverage_figure(self._dataset, *choice)
        if fig is not None:
            self.coverage_canvas.set_figure(fig)
        else:
            self.coverage_canvas.clear('No evaluated region value to draw.')

    def _draw_depth_profile(self, *_args) -> None:
        if self._dataset is None:
            return
        eqlnum = self.depth_region_combo.currentData()
        if eqlnum is None:
            status, why = idata.block_state(self._dataset, 'depth_profiles')
            msg = f'Depth profiles: {status}' + (f' ({why})' if why else '')
            self.depth_note.setText(msg)
            self.depth_canvas.clear(msg)
            return
        self.depth_note.setText(idata.pressure_profile_note(self._dataset, eqlnum))
        fig = idata.depth_profile_figure(self._dataset, eqlnum)
        if fig is not None:
            self.depth_canvas.set_figure(fig)
        else:
            self.depth_canvas.clear(f'EQLNUM {eqlnum}: no depth bins.')

    def _draw_pv_depth_profile(self, *_args) -> None:
        if self._dataset is None:
            return
        eqlnum = self.pv_region_combo.currentData()
        if eqlnum is None:
            status, why = idata.block_state(self._dataset, 'depth_profiles')
            msg = f'Pore volume by depth: {status}' + (f' ({why})' if why else '')
            self.pv_depth_note.setText(msg)
            self.pv_depth_canvas.clear(msg)
            return
        self.pv_depth_note.setText(idata.depth_profile_note(self._dataset, eqlnum))
        fig = idata.pore_volume_depth_figure(self._dataset, eqlnum)
        if fig is not None:
            self.pv_depth_canvas.set_figure(fig)
        else:
            self.pv_depth_canvas.clear(f'EQLNUM {eqlnum}: no pore volume bins.')

    def _follow_initial_state(self, *_args) -> None:
        """The tabs with their own Core command read the view this page shows, once open (#298, #304, #306)."""
        tab = self.plot_tabs.currentWidget()
        if self._dataset is None or tab not in self.core_tabs:
            return
        iv = self._dataset['init_view']
        if iv['status'] != 'available':
            tab.invalidate(f"No initial state: {iv.get('reason') or iv['status']}")
        elif self.target is not None and tab.target != self.target:
            tab.load(*self.target, view_sha256=iv.get('view_sha256'))

    def _share_region(self, source: QComboBox) -> None:
        """The region chosen on one tab is the region of the others that have it."""
        eqlnum = source.currentData()
        for combo in self._region_combos:
            i = combo.findData(eqlnum) if eqlnum is not None else -1
            if combo is not source and i >= 0:
                combo.setCurrentIndex(i)

    def _draw_ratios(self, *_args) -> None:
        if self._dataset is None:
            return
        eqlnum = self.ratio_region_combo.currentData()
        note = idata.ratio_note(self._dataset, eqlnum)
        self.ratio_note.setText(note)
        fig = idata.ratio_depth_figure(self._dataset, eqlnum) if eqlnum is not None else None
        if fig is not None:
            self.ratio_canvas.set_figure(fig)
        else:
            self.ratio_canvas.clear(note or f'EQLNUM {eqlnum}: no Rs or Rv to draw.')

    def _draw_densities(self, *_args) -> None:
        self._draw_by_depth(self.density_region_combo, self.density_note, self.density_canvas, idata.density_note,
                            idata.density_depth_figure, 'no density to draw')

    def _draw_difference(self, *_args) -> None:
        self._draw_by_depth(self.difference_region_combo, self.difference_note, self.difference_canvas,
                            idata.hydrostatic_note, idata.pressure_difference_figure, 'no difference to draw')

    def _draw_by_depth(self, combo: QComboBox, label: QLabel, canvas: NativePlotCanvas, note_of, figure_of,
                       nothing: str) -> None:
        if self._dataset is None:
            return
        eqlnum = combo.currentData()
        note, fig = note_of(self._dataset, eqlnum), figure_of(self._dataset, eqlnum)
        label.setText(note)
        if fig is not None:
            canvas.set_figure(fig)
        else:
            canvas.clear(note or f'EQLNUM {eqlnum}: {nothing}.')

    def _draw_saturations(self, *_args) -> None:
        if self._dataset is None:
            return
        eqlnum = self.saturation_region_combo.currentData()
        note = idata.saturation_note(self._dataset, eqlnum)
        self.saturation_note.setText(note)
        fig = (idata.saturation_figure(self._dataset, eqlnum, self.saturation_weight_combo.currentData())
               if eqlnum is not None else None)
        if fig is not None:
            self.saturation_canvas.set_figure(fig)
        else:
            self.saturation_canvas.clear(note or 'No saturation histogram to draw.')

    def _populate_tables(self, dataset: dict) -> None:
        self.components_table.clear()
        for c in dataset.get('components') or []:
            QTreeWidgetItem(self.components_table, [
                _fmt(c.get('kind')), _fmt(c.get('model_name')), _fmt(c.get('version')),
                _fmt(c.get('version_id')), _fmt(c.get('status')), _fmt(c.get('unit_system')),
            ])

        self.fip_table.clear()
        iv = dataset['init_view']
        if iv['status'] != 'available':
            QTreeWidgetItem(self.fip_table, ['init_view', iv['status'], str(iv.get('reason') or 'unavailable'), '—'])
        else:
            units = iv.get('units') or {}
            for k, v in sorted((iv.get('in_place') or {}).items()):
                QTreeWidgetItem(self.fip_table, ['Field', str(k), _fmt(v), _fmt(units.get(k))])
            for i, reg in enumerate(iv.get('regions') or [], 1):
                if not isinstance(reg, dict):
                    continue
                rlabel = f"Region {reg.get('region', i)}"
                for k, v in sorted(reg.items()):
                    if k == 'region':
                        continue
                    QTreeWidgetItem(self.fip_table, [rlabel, str(k), _fmt(v), _fmt(units.get(k))])

        self.fip_closure_table.clear()
        fip_rec = dataset.get('fip_reconciliation')
        if not isinstance(fip_rec, dict):
            QTreeWidgetItem(
                self.fip_closure_table,
                ['Status', 'not provided by this Core version', '—', '—', '—', '—', '—', '—'],
            )
        else:
            status = str(fip_rec.get('status') or 'not_available')
            reason = fip_rec.get('reason')
            phases = fip_rec.get('phases') or []
            if status != 'available' or not phases:
                detail = f"{status} ({reason})" if reason else status
                QTreeWidgetItem(
                    self.fip_closure_table,
                    ['Status', detail, '—', '—', '—', '—', '—', '—'],
                )
            else:
                for ph in phases:
                    if not isinstance(ph, dict):
                        continue
                    closed_val = ph.get('closed')
                    closed_txt = 'YES' if closed_val is True else ('NO' if closed_val is False else '—')
                    QTreeWidgetItem(self.fip_closure_table, [
                        _fmt(ph.get('phase')),
                        _fmt(ph.get('field_key')),
                        _fmt(ph.get('field_value')),
                        _fmt(ph.get('region_sum')),
                        _fmt(ph.get('abs_delta')),
                        _fmt(ph.get('rel_delta')),
                        _fmt(ph.get('unit')),
                        closed_txt,
                    ])

        self.deck_checks_table.clear()
        dc = dataset.get('deck_checks')
        if not isinstance(dc, dict):
            QTreeWidgetItem(self.deck_checks_table, [
                '—', 'Deck checks', 'not provided', 'not provided by this Core version',
            ])
        else:
            dc_status = str(dc.get('status') or 'not_available')
            dc_rows = [c for c in (dc.get('checks') or []) if isinstance(c, dict)]
            if dc_status != 'available' or not dc_rows:
                QTreeWidgetItem(self.deck_checks_table, [
                    '—', 'Deck checks', dc_status, str(dc.get('reason') or 'not available'),
                ])
            else:
                for chk in dc_rows:
                    QTreeWidgetItem(self.deck_checks_table, [
                        _fmt(chk.get('area')),
                        _fmt(chk.get('check')),
                        _fmt(chk.get('status')),
                        _fmt(chk.get('detail')),
                    ])

        self.checks_table.clear()
        if iv['status'] != 'available':
            QTreeWidgetItem(self.checks_table, ['init_view', iv['status'], str(iv.get('reason') or 'unavailable')])
        else:
            checks = iv.get('checks') or []
            if not checks:
                QTreeWidgetItem(self.checks_table, ['—', 'none', 'No initialization checks recorded in init_view.json'])
            else:
                for chk in checks:
                    if isinstance(chk, dict):
                        QTreeWidgetItem(self.checks_table, [
                            _fmt(chk.get('check')), _fmt(chk.get('status')), _fmt(chk.get('detail')),
                        ])

        self._populate_view_blocks(dataset)
        self._populate_coverage_and_connections(dataset)

        self.gate_table.clear()
        gate = dataset['acceptance_gate']
        ir = dataset['init_review']
        latest = ir.get('latest') or {}
        for label, val in (
            ('Review state', gate.get('review_state')),
            ('Deck status', gate.get('deck_status')),
            ('All components approved', gate.get('all_components_approved')),
            ('Unit systems', ', '.join(gate.get('unit_systems') or []) or '—'),
            ('Current view SHA-256', gate.get('view_sha256')),
            ('View describes the deck now', 'not provided by this Core version' if 'view_current' not in gate
             else gate.get('view_current')),
            ('Not current because', iv.get('not_current_reason')),
            ('Accepted view SHA-256', gate.get('accepted_sha256')),
            ('Latest reviewer', latest.get('reviewer')),
            ('Latest decision', latest.get('decision')),
            ('Latest comment', latest.get('comment')),
            ('Decided at', latest.get('decided_at')),
            ('Total init reviews', ir.get('review_count')),
        ):
            QTreeWidgetItem(self.gate_table, [label, _fmt(val)])

    def _status_row(self, tree: QTreeWidget, name: str, label: str, col: int) -> bool:
        """One row saying why a block isn't shown; True when it is available."""
        status, why = idata.block_state(self._dataset or {}, name)
        if status == 'available':
            return True
        cells = ['—'] * tree.columnCount()
        cells[0], cells[col] = label, f'{status}: {why}' if why and status != 'not_provided' else why or status
        QTreeWidgetItem(tree, cells)
        return False

    @staticmethod
    def _mark(item: QTreeWidgetItem, col: int) -> None:
        item.setForeground(col, QBrush(QColor('#C62828')))
        font = QFont(item.font(col))
        font.setBold(True)
        item.setFont(col, font)

    def _populate_view_blocks(self, dataset: dict) -> None:
        """#277: Core's agugun/arsnt#608, #609 and #618 blocks, as Core gives them; nothing judged here."""
        t = self.independent_fip_table
        t.clear()
        if self._status_row(t, 'independent_fip', 'Fluid in place from the cells', 9):
            for r in idata.independent_fip_rows(dataset):
                QTreeWidgetItem(t, [
                    r['scope'], _fmt(r.get('component')), _fmt(r.get('flow_vector')), _fmt(r.get('unit')),
                    _fmt(r.get('core')), _fmt(r.get('flow')), _fmt(r.get('abs_delta')),
                    idata.rel_delta_text(r) or '—', _fmt(r.get('status')), _fmt(r.get('reason')),
                ])

        t = self.depth_bins_table
        t.clear()
        headers = ['EQLNUM', 'Top', 'Bottom', 'Cells', 'Pore Volume'] + [
            f'{q} {stat}' for q, stat in idata.depth_profile_stats(dataset)]
        t.setColumnCount(len(headers))
        t.setHeaderLabels(headers)
        if self._status_row(t, 'depth_profiles', 'Depth profiles', 1):
            for r in idata.depth_profile_rows(dataset):
                QTreeWidgetItem(t, [_fmt(r.get(k)) for k in r])

        t = self.region_refs_table
        t.clear()
        kinds = idata.region_reference_kinds(dataset)
        headers = ['Array', 'Value', 'Cells', 'Pore Volume', *kinds, 'Status', 'Missing', 'Note']
        t.setColumnCount(len(headers))
        t.setHeaderLabels(headers)
        status_col = 4 + len(kinds)
        if self._status_row(t, 'region_references', 'Region references', status_col):
            for r in idata.region_reference_rows(dataset):
                marks = ['' if k not in r['tables'] else ('✓' if r['tables'][k] else '✗') for k in kinds]
                item = QTreeWidgetItem(t, [
                    r['array'], _fmt(r['value']), _fmt(r['cells']), _fmt(r['pore_volume']), *marks,
                    r['status'], ' '.join(r['missing']) or '—', r['note'] or '—',
                ])
                if r['status'] == 'fail':
                    self._mark(item, status_col)
                    for i, k in enumerate(kinds):
                        if r['tables'].get(k) is False:
                            self._mark(item, 4 + i)
        self.unused_tables_table.clear()
        for u in idata.unused_tables(dataset):
            QTreeWidgetItem(self.unused_tables_table, [u['array'], _fmt(u.get('table')), _fmt(u.get('value'))])

    def _connection_item_target(self, item: QTreeWidgetItem | None) -> tuple[int, list[int], str] | None:
        if item is None or self._dataset is None:
            return None
        geo_vid = idata.geo_version_id(self._dataset)
        if geo_vid is None:
            return None
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(payload, dict):
            return None
        i, j, k = payload.get('i'), payload.get('j'), payload.get('k')
        if any(type(v) is not int or v < 1 for v in (i, j, k)):
            return None
        deck_id = (self._dataset.get('deck') or {}).get('id')
        well = payload.get('well') or 'well'
        prefix = f'Deck #{deck_id} ' if deck_id is not None else ''
        return geo_vid, [i, j, k], f'{prefix}well {well} ({i}, {j}, {k})'

    def _update_connection_geo_button(self) -> None:
        item = self._active_conn_table.currentItem()
        target = self._connection_item_target(item)
        if target is not None:
            _, _ijk, label = target
            self.open_connection_geo_btn.setEnabled(True)
            self.open_connection_geo_btn.setToolTip(f'Open {label} in the Geo spatial viewer')
            return
        self.open_connection_geo_btn.setEnabled(False)
        if self._dataset is None:
            self.open_connection_geo_btn.setToolTip('Load an initialization dataset to open cells in the Geo viewer')
        elif idata.geo_version_id(self._dataset) is None:
            self.open_connection_geo_btn.setToolTip('No linked Geo model version is recorded for this deck')
        elif item is None:
            self.open_connection_geo_btn.setToolTip('Select a well connection or repeated cell to open in the Geo spatial viewer')
        else:
            self.open_connection_geo_btn.setToolTip('Selected row does not have valid integer (I, J, K) indices')

    def _on_connection_table_selected(self, table: QTreeWidget) -> None:
        self._active_conn_table = table
        other = self.repeated_cells_table if table is self.connections_table else self.connections_table
        if table.selectedItems() and other.selectedItems():
            other.blockSignals(True)
            other.clearSelection()
            other.blockSignals(False)
        self._update_connection_geo_button()

    def _open_item_in_geo(self, item: QTreeWidgetItem, _col: int = 0) -> None:
        target = self._connection_item_target(item)
        if target is not None:
            self.open_geo_cell.emit(*target)

    def _open_selected_connection_in_geo(self) -> None:
        self._open_item_in_geo(self._active_conn_table.currentItem())

    def _fill_connections(self, *_args) -> None:
        t = self.connections_table
        t.clear()
        if self._dataset is None:
            self._update_connection_geo_button()
            return
        if not self._status_row(t, 'completions', 'Well connections', 15):
            self._update_connection_geo_button()
            return
        for r in idata.connection_rows(self._dataset, self.only_flagged_check.isChecked()):
            item = QTreeWidgetItem(t, [r['well'], *[_fmt(r.get(k)) for k in idata.CONNECTION_KEYS],
                                       ', '.join(r['flags']) or '—'])
            item.setData(0, Qt.ItemDataRole.UserRole, {
                'well': r.get('well'), 'i': r.get('i'), 'j': r.get('j'), 'k': r.get('k'),
            })
        self._update_connection_geo_button()

    def _populate_coverage_and_connections(self, dataset: dict) -> None:
        """#281: Core's agugun/arsnt#638 and #642 blocks, as Core gives them; no colour, no verdict (D1, D4)."""
        t = self.coverage_table
        t.clear()
        if self._status_row(t, 'table_coverage', 'Table coverage', 16):
            for r in idata.coverage_rows(dataset):
                QTreeWidgetItem(t, [
                    r['array'], _fmt(r['table']), _fmt(r['column']), _fmt(r['value']),
                    *[_fmt(r.get(k)) for k in idata.COVERAGE_KEYS], r['status'], r['reason'] or '—',
                ])
        self.connection_flags_label.setText(
            idata.flag_counts_text(dataset)
            or 'Well connections: {} ({})'.format(*idata.block_state(dataset, 'completions')))
        self.wells_table.clear()
        for w in idata.well_rows(dataset):
            QTreeWidgetItem(self.wells_table, [
                w['well'], _fmt(w['defined_step']), _fmt(w['defined_date']), _fmt(w['connections_step']),
                _fmt(w['connections_date']), _fmt(w['compdat_step']), str(w['connections']), w['note'] or '—'])
        self._fill_connections()
        self.repeated_cells_table.clear()
        for r in idata.repeated_cell_rows(dataset):
            item = QTreeWidgetItem(self.repeated_cells_table, [r['well'], _fmt(r['i']), _fmt(r['j']), _fmt(r['k']),
                                                               r['records']])
            item.setData(0, Qt.ItemDataRole.UserRole, {
                'well': r.get('well'), 'i': r.get('i'), 'j': r.get('j'), 'k': r.get('k'),
            })
        self.unexpanded_table.clear()
        for r in idata.unexpanded_records(dataset):
            QTreeWidgetItem(self.unexpanded_table, [_fmt(r.get('well')), _fmt(r.get('step')), _fmt(r.get('reason'))])
        self._update_connection_geo_button()
