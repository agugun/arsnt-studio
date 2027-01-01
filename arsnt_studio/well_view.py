"""Native read-only Well Modeling QA/QC view for Core's declared well dataset v1 (#158)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader
from .fluid_view import _Signals
from . import well_data as wd
from .plot_canvas import NativePlotCanvas
from .tree_table import clear_tree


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


class ReadWell(QRunnable):
    def __init__(self, generation: int, connection: Connection, version: int):
        super().__init__()
        self.generation, self.connection, self.version = generation, connection, version
        self.signals = _Signals()

    def run(self):
        try:
            data = StudyReader(self.connection).read_well_qc_data(self.version)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, data, '')


class NativeWellQCView(QWidget):
    """Read-only native Qt view for Core's ``arsnt.well_qc_dataset`` v1 payload."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._generation = 0
        self.target: tuple[Connection, int] | None = None
        self.loading = False
        self._dataset: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Header & summary strip
        self.header_label = QLabel('No well QA/QC dataset loaded.')
        self.header_label.setWordWrap(True)
        root.addWidget(self.header_label)

        self.summary_label = QLabel('')
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)

        self.notice_label = QLabel('')
        self.notice_label.setWordWrap(True)
        root.addWidget(self.notice_label)

        # Well selector & CSV export bar
        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel('Well:'))
        self.well_combo = QComboBox()
        self.well_combo.currentTextChanged.connect(self._on_well_changed)
        ctrl.addWidget(self.well_combo)

        self.export_wells_btn = QPushButton('Export Wells CSV…')
        self.export_wells_btn.setEnabled(False)
        self.export_wells_btn.clicked.connect(
            lambda: self._export_dialog('Export well summaries as CSV', 'wells_summary.csv', self.export_wells_csv),
        )
        ctrl.addWidget(self.export_wells_btn)

        self.export_completions_btn = QPushButton('Export Completions CSV…')
        self.export_completions_btn.setEnabled(False)
        self.export_completions_btn.clicked.connect(
            lambda: self._export_dialog('Export well completions as CSV', 'well_completions.csv', self.export_completions_csv),
        )
        ctrl.addWidget(self.export_completions_btn)

        self.export_events_btn = QPushButton('Export Events CSV…')
        self.export_events_btn.setEnabled(False)
        self.export_events_btn.clicked.connect(
            lambda: self._export_dialog('Export well events as CSV', 'well_events.csv', self.export_events_csv),
        )
        ctrl.addWidget(self.export_events_btn)

        self.export_checks_btn = QPushButton('Export Checks CSV…')
        self.export_checks_btn.setToolTip('Export Core deterministic well consistency checks as CSV')
        self.export_checks_btn.setEnabled(False)
        self.export_checks_btn.clicked.connect(
            lambda: self._export_dialog('Export well consistency checks as CSV', 'well_checks.csv', self.export_well_checks_csv),
        )
        ctrl.addWidget(self.export_checks_btn)
        ctrl.addStretch(1)
        root.addLayout(ctrl)

        splitter = QSplitter(Qt.Vertical)
        root.addWidget(splitter, 1)

        # Upper: Plot tabs (Trajectory, Plan, Events, Pressures, Schedule, Field Map)
        self.plot_tabs = QTabWidget()
        self.trajectory_canvas = NativePlotCanvas()
        self.plan_canvas = NativePlotCanvas()
        self.events_canvas = NativePlotCanvas()
        self.pressure_canvas = NativePlotCanvas()
        self.schedule_canvas = NativePlotCanvas()
        self.field_map_canvas = NativePlotCanvas()
        self._all_canvases = (
            self.trajectory_canvas, self.plan_canvas, self.events_canvas,
            self.pressure_canvas, self.schedule_canvas, self.field_map_canvas,
        )
        self.plot_tabs.addTab(self.trajectory_canvas, 'Trajectory (TVD vs MD)')
        self.plot_tabs.addTab(self.plan_canvas, 'Trajectory Plan (X–Y)')
        self.plot_tabs.addTab(self.events_canvas, 'Well Events')
        self.plot_tabs.addTab(self.pressure_canvas, 'Pressures (BHP / THP)')
        self.plot_tabs.addTab(self.schedule_canvas, 'Field Schedule')
        self.plot_tabs.addTab(self.field_map_canvas, 'Field Map (X–Y)')
        splitter.addWidget(self.plot_tabs)

        # Lower: Stored source tables & QC findings
        self.table_tabs = QTabWidget()
        self.wells_table = _make_tree([
            'Well', 'Type', 'Phase', 'Group', 'Mode', 'Stations', 'Completions (open)',
            'History', 'Prediction', 'Econ',
        ])
        self.completions_table = _make_tree([
            'Well', 'Date', 'State', 'I', 'J', 'K1', 'K2', 'Top MD', 'Bottom MD', 'Diameter', 'Skin', 'CF', 'Kh',
        ])
        self.events_table = _make_tree([
            'Well', 'Date', 'Mode', 'Status', 'Control', 'Oil', 'Water', 'Gas', 'Liquid', 'Inj', 'BHP', 'THP',
        ])
        self.trajectory_table = _make_tree(['Well', 'MD', 'X', 'Y', 'TVD'])
        self.groups_table = _make_tree(['Group', 'Parent'])
        self.econ_table = _make_tree(['Well', 'Min Oil', 'Min Gas', 'Max WCT', 'Max GOR', 'Max WGR', 'Workover', 'End Run'])
        self.checks_table = _make_tree(['Area', 'Check', 'Well', 'Status', 'Detail'])
        self.findings_table = _make_tree(['Area', 'Check', 'Status', 'Detail'])

        self.table_tabs.addTab(self.wells_table, 'Wells')
        self.table_tabs.addTab(self.completions_table, 'Completions')
        self.table_tabs.addTab(self.events_table, 'Events')
        self.table_tabs.addTab(self.trajectory_table, 'Trajectory')
        self.table_tabs.addTab(self.groups_table, 'Groups')
        self.table_tabs.addTab(self.econ_table, 'Econ Limits')
        self.table_tabs.addTab(self.checks_table, 'Consistency Checks')
        self.table_tabs.addTab(self.findings_table, 'QC Findings')
        splitter.addWidget(self.table_tabs)

    def set_theme(self, theme: str) -> None:
        for canvas in self._all_canvases:
            canvas.set_theme(theme)

    def reset_zoom(self) -> None:
        current = self.plot_tabs.currentWidget()
        if isinstance(current, NativePlotCanvas):
            current.reset_view()

    def invalidate(self, message: str = 'No stored well revision loaded.') -> None:
        self._generation += 1
        self.target = None
        self.loading = False
        self.clear(message)
        self.changed.emit()

    def load(self, connection: Connection, version_id: int) -> None:
        self.invalidate()
        self.target = (connection, version_id)
        self.loading = True
        self.header_label.setText(f'Well revision ID {version_id} — loading stored well QA/QC…')
        self.notice_label.setText('Read-only inspection; human approval still required.')
        job = ReadWell(self._generation, connection, version_id)
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)
        self.changed.emit()

    def refresh(self) -> None:
        if self.target and not self.loading:
            self.load(*self.target)

    def _finished(self, generation: int, data: dict | None, error: str) -> None:
        if generation != self._generation or self.target is None:
            return
        connection, version_id = self.target
        self.loading = False
        try:
            if Connection.load(connection.config) != connection:
                raise ValueError('Workspace storage paths changed. Reopen the configuration.')
            if error:
                raise ValueError(error)
            if not isinstance(data, dict) or (data.get('revision') or {}).get('version_id') != version_id:
                raise ValueError('Core returned another well revision.')
            self.set_dataset(data)
        except Exception as exc:
            self.clear(f'Could not load stored well QA/QC: {exc}')
            self.notice_label.setText('Read-only inspection; human approval still required.')
        self.changed.emit()

    def _update_export_controls(self) -> None:
        has_ds = self._dataset is not None
        tables = (self._dataset.get('tables') or {}) if has_ds else {}
        wc = self._dataset.get('well_checks') if has_ds else None
        has_checks = (
            isinstance(wc, dict)
            and wc.get('status') == 'available'
            and any(isinstance(c, dict) for c in (wc.get('checks') or []))
        )
        self.export_wells_btn.setEnabled(bool(has_ds and self._dataset.get('well_summaries')))
        self.export_completions_btn.setEnabled(bool(has_ds and tables.get('well_completions')))
        self.export_events_btn.setEnabled(bool(has_ds and tables.get('well_events')))
        self.export_checks_btn.setEnabled(bool(has_checks))

    def export_wells_csv(self, path: str | Path) -> Path:
        if self._dataset is None:
            raise ValueError('No well dataset loaded for CSV export.')
        dest = Path(path)
        dest.write_text(wd.export_wells_csv(self._dataset), encoding='utf-8')
        return dest

    def export_completions_csv(self, path: str | Path, well_name: str | None = None) -> Path:
        if self._dataset is None:
            raise ValueError('No well dataset loaded for CSV export.')
        dest = Path(path)
        dest.write_text(wd.export_completions_csv(self._dataset, well_name=well_name), encoding='utf-8')
        return dest

    def export_events_csv(self, path: str | Path, well_name: str | None = None) -> Path:
        if self._dataset is None:
            raise ValueError('No well dataset loaded for CSV export.')
        dest = Path(path)
        dest.write_text(wd.export_events_csv(self._dataset, well_name=well_name), encoding='utf-8')
        return dest

    def export_well_checks_csv(self, path: str | Path) -> Path:
        if self._dataset is None:
            raise ValueError('No well dataset loaded for CSV export.')
        dest = Path(path)
        dest.write_text(wd.export_well_checks_csv(self._dataset), encoding='utf-8')
        return dest

    def _export_dialog(self, title: str, default_name: str, writer_fn) -> None:
        if self._dataset is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, title, default_name, 'CSV files (*.csv)')
        if not path:
            return
        try:
            writer_fn(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export CSV', str(exc))

    def clear(self, message: str = 'No well QA/QC dataset loaded.') -> None:
        self._dataset = None
        self.header_label.setText(message)
        self.summary_label.setText('')
        self.notice_label.setText('')
        self.well_combo.blockSignals(True)
        self.well_combo.clear()
        self.well_combo.blockSignals(False)
        for canvas in self._all_canvases:
            canvas.clear(message)
        for tbl in (
            self.wells_table, self.completions_table, self.events_table,
            self.trajectory_table, self.groups_table, self.econ_table,
            self.checks_table, self.findings_table,
        ):
            clear_tree(tbl)
        self._update_export_controls()

    def set_dataset(self, dataset: dict) -> None:
        self._dataset = dataset
        self._update_export_controls()
        rev = dataset['revision']
        counts = dataset['counts']
        geo = rev.get('geo_revision')
        geo_txt = (
            f"{geo['model_name']} v{geo['version']} ({geo['status']})"
            if isinstance(geo, dict) else 'none linked'
        )
        self.header_label.setText(
            f"Well model {rev['model_name']} v{rev['version']} (id {rev['version_id']}) · "
            f"status: {rev['status']} · units: {rev['unit_system']} · origin: {rev['origin']} · "
            f"geo: {geo_txt}"
        )
        qc = dataset['qc_summary']
        qc_txt = (
            f"{counts.get('findings_total', 0)} recorded ({qc['status']})"
            if qc['status'] == 'available'
            else f"not available ({qc.get('reason') or qc['status']})"
        )
        self.summary_label.setText(
            f"Wells: {counts.get('wells', 0)} ({counts.get('producers', 0)} producers, "
            f"{counts.get('injectors', 0)} injectors) · "
            f"Trajectories: {counts.get('wells_with_trajectory', 0)} wells / {counts.get('trajectory_stations', 0)} stations · "
            f"Completions: {counts.get('completions', 0)} · "
            f"Events: {counts.get('events', 0)} ({counts.get('history_events', 0)} history, "
            f"{counts.get('prediction_events', 0)} prediction) · "
            f"QC findings: {qc_txt}"
        )
        gaps = ', '.join(str(g) for g in dataset.get('scope_gaps') or []) or 'none'
        wc = dataset.get('well_checks')
        wc_fail = (
            'WELL CONSISTENCY CHECK FAILURES · '
            if isinstance(wc, dict)
            and wc.get('status') == 'available'
            and int((wc.get('counts') or {}).get('fail', 0) or 0) > 0
            else ''
        )
        self.notice_label.setText(
            f"{wc_fail}Read-only Core snapshot ({dataset['stored_source_fingerprint'][:36]}…) · "
            f"scope gaps: {gaps} · human approval still required."
        )

        self._populate_tables(dataset)
        sched = wd.schedule_figure(dataset)
        if sched is not None:
            self.schedule_canvas.set_figure(sched)
        else:
            self.schedule_canvas.clear('No stored well events for schedule plot.')

        fmap = wd.field_map_figure(dataset)
        if fmap is not None:
            self.field_map_canvas.set_figure(fmap)
        else:
            self.field_map_canvas.clear('No stored X–Y well coordinates for field map.')

        names = wd.well_names(dataset)
        self.well_combo.blockSignals(True)
        self.well_combo.clear()
        self.well_combo.addItems(names)
        self.well_combo.blockSignals(False)
        if names:
            self._update_well_plots(names[0])
        else:
            self.trajectory_canvas.clear('No wells stored in this revision.')
            self.plan_canvas.clear('No wells stored in this revision.')
            self.events_canvas.clear('No wells stored in this revision.')
            self.pressure_canvas.clear('No wells stored in this revision.')

    def _populate_tables(self, dataset: dict) -> None:
        tables = dataset['tables']

        clear_tree(self.wells_table)
        for s in dataset.get('well_summaries') or []:
            QTreeWidgetItem(self.wells_table, [
                _fmt(s.get('well_name')),
                _fmt(s.get('well_type')),
                _fmt(s.get('preferred_phase')),
                _fmt(s.get('group_name')),
                _fmt(s.get('coordinate_mode')),
                _fmt(s.get('trajectory_station_count')),
                f"{s.get('completion_count', 0)} ({s.get('open_completion_count', 0)})",
                _fmt(s.get('history_event_count')),
                _fmt(s.get('prediction_event_count')),
                _fmt(s.get('has_econ_limits')),
            ])

        clear_tree(self.completions_table)
        for c in tables['well_completions']:
            QTreeWidgetItem(self.completions_table, [
                _fmt(c.get('well_name')), _fmt(c.get('event_date')), _fmt(c.get('state')),
                _fmt(c.get('i')), _fmt(c.get('j')), _fmt(c.get('k1')), _fmt(c.get('k2')),
                _fmt(c.get('top_md')), _fmt(c.get('bottom_md')), _fmt(c.get('diameter')),
                _fmt(c.get('skin')), _fmt(c.get('conn_factor')), _fmt(c.get('kh')),
            ])

        clear_tree(self.events_table)
        for e in tables['well_events']:
            QTreeWidgetItem(self.events_table, [
                _fmt(e.get('well_name')), _fmt(e.get('event_date')), _fmt(e.get('mode')),
                _fmt(e.get('status')), _fmt(e.get('control')), _fmt(e.get('oil_rate')),
                _fmt(e.get('water_rate')), _fmt(e.get('gas_rate')), _fmt(e.get('liquid_rate')),
                _fmt(e.get('inj_rate')), _fmt(e.get('bhp')), _fmt(e.get('thp')),
            ])

        clear_tree(self.trajectory_table)
        for t in tables['well_trajectory']:
            QTreeWidgetItem(self.trajectory_table, [
                _fmt(t.get('well_name')), _fmt(t.get('md')), _fmt(t.get('x')),
                _fmt(t.get('y')), _fmt(t.get('tvd')),
            ])

        clear_tree(self.groups_table)
        for g in tables['well_groups']:
            QTreeWidgetItem(self.groups_table, [_fmt(g.get('group_name')), _fmt(g.get('parent_group'))])

        clear_tree(self.econ_table)
        for ec in tables['well_econ_limits']:
            QTreeWidgetItem(self.econ_table, [
                _fmt(ec.get('well_name')), _fmt(ec.get('min_oil_rate')), _fmt(ec.get('min_gas_rate')),
                _fmt(ec.get('max_wct')), _fmt(ec.get('max_gor')), _fmt(ec.get('max_wgr')),
                _fmt(ec.get('workover')), _fmt(bool(ec.get('end_run'))),
            ])

        clear_tree(self.checks_table)
        wc = dataset.get('well_checks')
        if not isinstance(wc, dict):
            QTreeWidgetItem(self.checks_table, [
                '—', 'Consistency checks', '—', 'not provided', 'not provided by this Core version',
            ])
        else:
            wc_status = str(wc.get('status') or 'not_available')
            wc_rows = [c for c in (wc.get('checks') or []) if isinstance(c, dict)]
            if wc_status != 'available' or not wc_rows:
                QTreeWidgetItem(self.checks_table, [
                    '—', 'Consistency checks', '—', wc_status, str(wc.get('reason') or 'not available'),
                ])
            else:
                for chk in wc_rows:
                    QTreeWidgetItem(self.checks_table, [
                        _fmt(chk.get('area')),
                        _fmt(chk.get('check')),
                        _fmt(chk.get('well_name')),
                        _fmt(chk.get('status')),
                        _fmt(chk.get('detail')),
                    ])

        clear_tree(self.findings_table)
        qc = dataset['qc_summary']
        if qc['status'] != 'available':
            it = QTreeWidgetItem(self.findings_table, [
                '—', 'Recorded QC summary', qc['status'], str(qc.get('reason') or 'not available'),
            ])
            it.setToolTip(3, 'Missing QC summary is never treated as passed.')
        else:
            for f in qc.get('findings') or []:
                QTreeWidgetItem(self.findings_table, [
                    _fmt(f.get('area')), _fmt(f.get('check')), _fmt(f.get('status')), _fmt(f.get('detail')),
                ])

    def _on_well_changed(self, well_name: str) -> None:
        if self._dataset is not None and well_name:
            self._update_well_plots(well_name)

    def _update_well_plots(self, well_name: str) -> None:
        assert self._dataset is not None
        traj = wd.trajectory_figure(self._dataset, well_name)
        if traj is not None:
            self.trajectory_canvas.set_figure(traj)
        else:
            self.trajectory_canvas.clear(f'No stored trajectory stations for {well_name} (IJK-only well).')

        plan = wd.trajectory_plan_figure(self._dataset, well_name)
        if plan is not None:
            self.plan_canvas.set_figure(plan)
        else:
            self.plan_canvas.clear(f'No stored X–Y coordinates for {well_name}.')

        ev = wd.events_figure(self._dataset, well_name)
        if ev is not None:
            self.events_canvas.set_figure(ev)
        else:
            self.events_canvas.clear(f'No stored rate events for {well_name}.')

        pres = wd.pressure_figure(self._dataset, well_name)
        if pres is not None:
            self.pressure_canvas.set_figure(pres)
        else:
            self.pressure_canvas.clear(f'No stored BHP / THP pressures for {well_name}.')
