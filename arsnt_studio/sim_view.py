"""Native read-only Simulation Run QA/QC view for Core's declared sim dataset v1 (#167)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader
from .fluid_view import _Signals
from . import sim_data as sd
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


class ReadSim(QRunnable):
    def __init__(self, generation: int, connection: Connection, run_id: int):
        super().__init__()
        self.generation, self.connection, self.run_id = generation, connection, run_id
        self.signals = _Signals()

    def run(self):
        try:
            data = StudyReader(self.connection).read_sim_qc_data(self.run_id)
        except Exception as exc:
            self.signals.finished.emit(self.generation, None, str(exc))
        else:
            self.signals.finished.emit(self.generation, data, '')


class NativeSimQCView(QWidget):
    """Read-only native Qt view for Core's ``arsnt.sim_qc_dataset`` v1 payload."""

    changed = Signal()
    resinsight_run_requested = Signal(int)  # run_id

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._generation = 0
        self.target: tuple[Connection, int] | None = None
        self.loading = False
        self._dataset: dict | None = None
        self._overlay_vectors: list[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.header_label = QLabel('No simulation run QA/QC dataset loaded.')
        self.header_label.setWordWrap(True)
        root.addWidget(self.header_label)

        self.lifecycle_label = QLabel('')
        self.lifecycle_label.setWordWrap(True)
        root.addWidget(self.lifecycle_label)

        self.summary_label = QLabel('')
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)

        self.notice_label = QLabel('')
        self.notice_label.setWordWrap(True)
        root.addWidget(self.notice_label)

        # Scope, vector, overlay & CSV selector bar
        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel('Scope:'))
        self.scope_combo = QComboBox()
        self.scope_combo.addItems(['all', 'field', 'well', 'group', 'other'])
        self.scope_combo.currentTextChanged.connect(self._on_scope_changed)
        ctrl.addWidget(self.scope_combo)

        ctrl.addWidget(QLabel('Vector:'))
        self.vector_combo = QComboBox()
        self.vector_combo.currentTextChanged.connect(self._on_vector_changed)
        ctrl.addWidget(self.vector_combo, 1)

        self.overlay_btn = QPushButton('+ Overlay')
        self.overlay_btn.setToolTip('Pin the selected vector as an overlay curve for side-by-side comparison')
        self.overlay_btn.clicked.connect(lambda: self.add_overlay())
        self.overlay_btn.setEnabled(False)
        ctrl.addWidget(self.overlay_btn)

        self.clear_overlays_btn = QPushButton('Clear overlays')
        self.clear_overlays_btn.clicked.connect(self.clear_overlays)
        self.clear_overlays_btn.setEnabled(False)
        ctrl.addWidget(self.clear_overlays_btn)

        self.export_csv_btn = QPushButton('Export CSV…')
        self.export_csv_btn.setToolTip('Export the plotted summary vector(s) as CSV without interpolation')
        self.export_csv_btn.clicked.connect(self._export_csv_dialog)
        self.export_csv_btn.setEnabled(False)
        ctrl.addWidget(self.export_csv_btn)

        self.export_numerical_btn = QPushButton('Export Numerical CSV…')
        self.export_numerical_btn.setToolTip('Export Core numerical convergence diagnostics as CSV')
        self.export_numerical_btn.clicked.connect(self._export_numerical_dialog)
        self.export_numerical_btn.setEnabled(False)
        ctrl.addWidget(self.export_numerical_btn)

        self.export_checks_btn = QPushButton('Export Checks CSV…')
        self.export_checks_btn.setToolTip('Export Core simulation summary consistency checks as CSV')
        self.export_checks_btn.clicked.connect(self._export_checks_dialog)
        self.export_checks_btn.setEnabled(False)
        ctrl.addWidget(self.export_checks_btn)

        self.export_mb_btn = QPushButton('Export Material Balance CSV…')
        self.export_mb_btn.setToolTip('Export Core independent material balance reconciliation as CSV')
        self.export_mb_btn.clicked.connect(self._export_mb_dialog)
        self.export_mb_btn.setEnabled(False)
        ctrl.addWidget(self.export_mb_btn)

        self.export_controls_btn = QPushButton('Export Controls CSV…')
        self.export_controls_btn.setToolTip('Export Core operational controls comparison as CSV')
        self.export_controls_btn.clicked.connect(self._export_controls_dialog)
        self.export_controls_btn.setEnabled(False)
        ctrl.addWidget(self.export_controls_btn)

        self.export_history_btn = QPushButton('Export History CSV…')
        self.export_history_btn.setToolTip('Export Core observed-vs-simulated history alignment metrics as CSV')
        self.export_history_btn.clicked.connect(self._export_history_dialog)
        self.export_history_btn.setEnabled(False)
        ctrl.addWidget(self.export_history_btn)

        self.resinsight_btn = QPushButton('Open Run in ResInsight')
        self.resinsight_btn.setToolTip('Open this simulation run in ResInsight via ARSNT Core (arsnt results open)')
        self.resinsight_btn.clicked.connect(self._emit_resinsight_run)
        self.resinsight_btn.setEnabled(False)
        ctrl.addWidget(self.resinsight_btn)
        root.addLayout(ctrl)

        self.overlay_label = QLabel('')
        self.overlay_label.setWordWrap(True)
        root.addWidget(self.overlay_label)

        splitter = QSplitter(Qt.Vertical)
        root.addWidget(splitter, 1)

        # Upper: Plot tabs
        self.plot_tabs = QTabWidget()
        self.vector_canvas = NativePlotCanvas()
        self.field_canvas = NativePlotCanvas()
        self.convergence_canvas = NativePlotCanvas()
        self._all_canvases = (self.vector_canvas, self.field_canvas, self.convergence_canvas)
        self.plot_tabs.addTab(self.vector_canvas, 'Selected Vector')
        self.plot_tabs.addTab(self.field_canvas, 'Field Overview')
        self.plot_tabs.addTab(self.convergence_canvas, 'Timestep Sizes')
        splitter.addWidget(self.plot_tabs)

        # Lower: Summary vectors, Summary checks, Material balance, Controls, History, Log, Numerical, Artifacts
        self.table_tabs = QTabWidget()
        self.vectors_table = _make_tree([
            'Vector', 'Scope', 'Quantity', 'Entity', 'Points',
            't_min (d)', 't_max (d)', 'Min', 'Max', 'Last',
        ])
        self.checks_table = _make_tree(['Vector', 'Check', 'Status', 'Detail'])
        self.material_balance_table = _make_tree([
            'Phase', 'Status', 'Initial IP', 'Final IP', 'Net Prod',
            'Injected', 'Influx', 'Max Abs Res', 'Max Rel (%)', 'Worst Day', 'Detail',
        ])
        self.controls_table = _make_tree([
            'Well', 'Control', 'Vector', 'Target', 'Peak', 'Last',
            'Shortfall (%)', 'BHP Limit', 'Min BHP', 'Status', 'Detail',
        ])
        self.history_table = _make_tree([
            'Observed', 'Simulated', 'Entity', 'Role', 'Points',
            'Coverage (%)', 'RMSE', 'MAE', 'Bias',
        ])
        self.history_table.itemDoubleClicked.connect(self._on_history_pair_activated)
        self.log_table = _make_tree(['Field', 'Value'])
        self.numerical_table = _make_tree(['Metric', 'Value'])
        self.artifacts_table = _make_tree(['File', 'Type', 'Size (bytes)'])

        self.table_tabs.addTab(self.vectors_table, 'Summary Vectors')
        self.table_tabs.addTab(self.checks_table, 'Summary Checks')
        self.table_tabs.addTab(self.material_balance_table, 'Material Balance')
        self.table_tabs.addTab(self.controls_table, 'Operational Controls')
        self.table_tabs.addTab(self.history_table, 'History Alignment')
        self.table_tabs.addTab(self.log_table, 'Log Diagnostics')
        self.table_tabs.addTab(self.numerical_table, 'Numerical Convergence')
        self.table_tabs.addTab(self.artifacts_table, 'Output Artifacts')
        splitter.addWidget(self.table_tabs)

    def set_theme(self, theme: str) -> None:
        for canvas in self._all_canvases:
            canvas.set_theme(theme)

    def reset_zoom(self) -> None:
        current = self.plot_tabs.currentWidget()
        if isinstance(current, NativePlotCanvas):
            current.reset_view()

    def invalidate(self, message: str = 'No stored simulation run loaded.') -> None:
        self._generation += 1
        self.target = None
        self.loading = False
        self.clear(message)
        self.changed.emit()

    def load(self, connection: Connection, run_id: int) -> None:
        self.invalidate()
        self.target = (connection, run_id)
        self.loading = True
        self.header_label.setText(f'Simulation run #{run_id} — loading stored QA/QC dataset…')
        self.notice_label.setText('Read-only inspection; execution status is separate from engineering QC.')
        job = ReadSim(self._generation, connection, run_id)
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)
        self.changed.emit()

    def refresh(self) -> None:
        if self.target and not self.loading:
            self.load(*self.target)

    def _finished(self, generation: int, data: dict | None, error: str) -> None:
        if generation != self._generation or self.target is None:
            return
        connection, run_id = self.target
        self.loading = False
        try:
            if Connection.load(connection.config) != connection:
                raise ValueError('Workspace storage paths changed. Reopen the configuration.')
            if error:
                raise ValueError(error)
            if not isinstance(data, dict) or (data.get('run') or {}).get('id') != run_id:
                raise ValueError('Core returned another simulation run.')
            self.set_dataset(data)
        except Exception as exc:
            self.clear(f'Could not load stored simulation QA/QC: {exc}')
            self.notice_label.setText('Read-only inspection; execution status is separate from engineering QC.')
        self.changed.emit()

    def clear(self, message: str = 'No simulation run QA/QC dataset loaded.') -> None:
        self._dataset = None
        self._overlay_vectors.clear()
        self.header_label.setText(message)
        self.lifecycle_label.setText('')
        self.summary_label.setText('')
        self.notice_label.setText('')
        self.vector_combo.blockSignals(True)
        self.vector_combo.clear()
        self.vector_combo.blockSignals(False)
        for canvas in self._all_canvases:
            canvas.clear(message)
        for tbl in (
            self.vectors_table, self.checks_table, self.material_balance_table,
            self.controls_table, self.history_table,
            self.log_table, self.numerical_table, self.artifacts_table,
        ):
            tbl.clear()
        self._update_overlay_controls()

    def set_dataset(self, dataset: dict) -> None:
        self._dataset = dataset
        self._overlay_vectors.clear()
        run = dataset['run']
        deck = dataset['deck']
        counts = dataset['counts']
        evq = dataset['execution_vs_qc']

        self.header_label.setText(
            f"Run #{run['id']} ({deck['name']}, origin: {deck.get('origin') or '—'}) · "
            f"execution: {run['status']} (rc={_fmt(run.get('returncode'))}) · "
            f"engine: {_fmt(run.get('engine'))} · "
            f"models: fluid={deck.get('fluid_version_id')}, geo={deck.get('geo_version_id')}, "
            f"well={deck.get('well_version_id')}, res={deck.get('res_version_id')}"
        )

        self.lifecycle_label.setText(
            f"Lifecycle: {run['status']} · started: {_fmt(run.get('started_at'))} · "
            f"finished: {_fmt(run.get('finished_at'))} · "
            f"outputs: {counts.get('output_files', 0)} file(s) · "
            f"log errors: {counts.get('log_errors', 0)}"
        )

        log_diag = dataset['log_diagnostics']
        log_txt = (
            f"{log_diag.get('state') or 'available'} "
            f"(step {_fmt(log_diag.get('report_step'))}/{_fmt(log_diag.get('report_steps'))}, "
            f"{counts.get('log_errors', 0)} errors)"
            if log_diag['status'] == 'available'
            else f"not available ({log_diag.get('reason') or log_diag['status']})"
        )
        self.summary_label.setText(
            f"Vectors: {counts.get('vectors', 0)} "
            f"({counts.get('field_vectors', 0)} field, {counts.get('well_vectors', 0)} well, "
            f"{counts.get('group_vectors', 0)} group) · "
            f"Points: {counts.get('total_points', 0)} · "
            f"Outputs: {counts.get('output_files', 0)} files · "
            f"Log: {log_txt}"
        )

        gaps = ', '.join(str(g) for g in dataset.get('scope_gaps') or []) or 'none'
        qc_note = 'QC not evaluated (execution != engineering approval)' if not evq.get('qc_evaluated') else 'QC evaluated'
        sc = dataset.get('summary_checks')
        sc_fail = (
            'SUMMARY CONSISTENCY CHECK FAILURES · '
            if isinstance(sc, dict)
            and sc.get('status') == 'available'
            and int((sc.get('counts') or {}).get('fail', 0) or 0) > 0
            else ''
        )
        mb = dataset.get('material_balance')
        mb_fail = (
            'MATERIAL BALANCE FAILURES · '
            if isinstance(mb, dict)
            and int((mb.get('counts') or {}).get('fail', 0) or 0) > 0
            else ''
        )
        cut = ''
        if 'simulation_did_not_reach_its_end' in (dataset.get('scope_gaps') or []):    # Core's finding (agugun/arsnt#801)
            step, steps = log_diag.get('report_step'), log_diag.get('report_steps')
            at = f' (report step {step} of {steps})' if step is not None and steps is not None else ''
            cut = f'SIMULATION STOPPED BEFORE ITS END{at} · '
        self.notice_label.setText(
            f"{cut}{sc_fail}{mb_fail}Read-only Core snapshot ({dataset['stored_source_fingerprint'][:36]}…) · "
            f"{qc_note} · scope gaps: {gaps}"
        )

        self._populate_tables(dataset)

        f_fig = sd.field_overview_figure(dataset)
        if f_fig is not None:
            self.field_canvas.set_figure(f_fig)
        else:
            self.field_canvas.clear('No stored field summary vectors for overview plot.')

        step_fig = sd.timestep_size_figure(dataset)
        if step_fig is not None:
            self.convergence_canvas.set_figure(step_fig)
        else:
            self.convergence_canvas.clear('No report-step timestep series available in log diagnostics.')

        self._refresh_vector_combo()

    def _populate_tables(self, dataset: dict) -> None:
        self.vectors_table.clear()
        for v in dataset.get('summary_vectors') or []:
            QTreeWidgetItem(self.vectors_table, [
                _fmt(v.get('vector')), _fmt(v.get('scope')), _fmt(v.get('quantity')),
                _fmt(v.get('entity')), _fmt(v.get('point_count')),
                _fmt(v.get('time_min_days')), _fmt(v.get('time_max_days')),
                _fmt(v.get('value_min')), _fmt(v.get('value_max')), _fmt(v.get('value_last')),
            ])

        self.checks_table.clear()
        sc = dataset.get('summary_checks')
        if not isinstance(sc, dict):
            QTreeWidgetItem(self.checks_table, [
                '—', 'Summary checks', 'not provided', 'not provided by this Core version',
            ])
        else:
            sc_status = str(sc.get('status') or 'not_available')
            sc_rows = [c for c in (sc.get('checks') or []) if isinstance(c, dict)]
            if sc_status != 'available' or not sc_rows:
                QTreeWidgetItem(self.checks_table, [
                    '—', 'Summary checks', sc_status, str(sc.get('reason') or 'not available'),
                ])
            else:
                for chk in sc_rows:
                    QTreeWidgetItem(self.checks_table, [
                        _fmt(chk.get('vector')),
                        _fmt(chk.get('check')),
                        _fmt(chk.get('status')),
                        _fmt(chk.get('detail')),
                    ])

        self.material_balance_table.clear()
        mb = dataset.get('material_balance')
        if not isinstance(mb, dict):
            QTreeWidgetItem(self.material_balance_table, [
                '—', 'not provided', '—', '—', '—', '—', '—', '—', '—', '—',
                'not provided by this Core version',
            ])
        else:
            mb_phases = [p for p in (mb.get('phases') or []) if isinstance(p, dict)]
            if not mb_phases:
                QTreeWidgetItem(self.material_balance_table, [
                    '—', str(mb.get('status') or 'not_available'), '—', '—', '—', '—', '—', '—', '—', '—',
                    str(mb.get('reason') or 'not available'),
                ])
            else:
                for p in mb_phases:
                    rel = p.get('max_rel_residual')
                    rel_txt = f'{float(rel) * 100.0:.4g}%' if isinstance(rel, (int, float)) and not isinstance(rel, bool) else '—'
                    detail = p.get('reason') or p.get('assumptions') or '—'
                    QTreeWidgetItem(self.material_balance_table, [
                        _fmt(p.get('phase')),
                        _fmt(p.get('status')),
                        _fmt(p.get('initial_in_place')),
                        _fmt(p.get('final_in_place')),
                        _fmt(p.get('net_produced')),
                        _fmt(p.get('cumulative_injected')),
                        _fmt(p.get('cumulative_influx')),
                        _fmt(p.get('max_abs_residual')),
                        rel_txt,
                        _fmt(p.get('worst_time_days')),
                        str(detail),
                    ])

        self.controls_table.clear()
        oc = dataset.get('operational_controls')
        if not isinstance(oc, dict):
            QTreeWidgetItem(self.controls_table, [
                '—', '—', '—', '—', '—', '—', '—', '—', '—', 'not provided',
                'not provided by this Core version',
            ])
        else:
            oc_wells = [w for w in (oc.get('wells') or []) if isinstance(w, dict)]
            if not oc_wells:
                QTreeWidgetItem(self.controls_table, [
                    '—', '—', '—', '—', '—', '—', '—', '—', '—', str(oc.get('status') or 'not_available'),
                    str(oc.get('reason') or 'not available'),
                ])
            else:
                for w in oc_wells:
                    sf = w.get('shortfall_pct')
                    sf_txt = f'{float(sf):.3g}%' if isinstance(sf, (int, float)) and not isinstance(sf, bool) else '—'
                    QTreeWidgetItem(self.controls_table, [
                        _fmt(w.get('well_name')),
                        _fmt(w.get('control')),
                        _fmt(w.get('target_vector')),
                        _fmt(w.get('scheduled_target')),
                        _fmt(w.get('achieved_peak')),
                        _fmt(w.get('achieved_last')),
                        sf_txt,
                        _fmt(w.get('bhp_limit')),
                        _fmt(w.get('min_bhp')),
                        _fmt(w.get('status')),
                        _fmt(w.get('detail')),
                    ])

        self.history_table.clear()
        ha = dataset.get('history_alignment')
        if not isinstance(ha, dict):
            QTreeWidgetItem(self.history_table, [
                '—', '—', '—', 'not provided by this Core version', '—', '—', '—', '—', '—',
            ])
        else:
            ha_pairs = [p for p in (ha.get('pairs') or []) if isinstance(p, dict)]
            if str(ha.get('status') or 'not_available') != 'available' or not ha_pairs:
                QTreeWidgetItem(self.history_table, [
                    '—', '—', '—', str(ha.get('reason') or 'not available'), '—', '—', '—', '—', '—',
                ])
            else:
                for p in ha_pairs:
                    cov = p.get('coverage_pct')
                    cov_txt = f'{float(cov):.4g}%' if isinstance(cov, (int, float)) and not isinstance(cov, bool) else '—'
                    QTreeWidgetItem(self.history_table, [
                        _fmt(p.get('observed_vector')),
                        _fmt(p.get('simulated_vector')),
                        _fmt(p.get('entity')),
                        _fmt(p.get('role')),
                        _fmt(p.get('n_points')),
                        cov_txt,
                        _fmt(p.get('rmse')),
                        _fmt(p.get('mae')),
                        _fmt(p.get('bias')),
                    ])

        self.log_table.clear()
        log_diag = dataset['log_diagnostics']
        if log_diag['status'] != 'available':
            QTreeWidgetItem(self.log_table, ['Status', f"{log_diag['status']} ({log_diag.get('reason') or 'unavailable'})"])
        else:
            for label, key in (
                ('State', 'state'), ('Report step', 'report_step'), ('Total report steps', 'report_steps'),
                ('Simulated date', 'date'), ('Total days', 'total_days'), ('Simulated time done (%)', 'pct'),
                ('Sim time (s)', 'sim_s'),
            ):
                QTreeWidgetItem(self.log_table, [label, _fmt(log_diag.get(key))])
            errors = log_diag.get('errors') or []
            if errors:
                for i, err in enumerate(errors, 1):
                    QTreeWidgetItem(self.log_table, [f'Error {i}', str(err)])
            else:
                QTreeWidgetItem(self.log_table, ['Errors', 'none recorded'])

        self.numerical_table.clear()
        num_diag = dataset.get('numerical_diagnostics')
        if not isinstance(num_diag, dict):
            QTreeWidgetItem(self.numerical_table, ['Status', 'not provided by this Core version'])
        else:
            status = str(num_diag.get('status') or 'not_available')
            reason = num_diag.get('reason')
            if status == 'not_available':
                QTreeWidgetItem(
                    self.numerical_table,
                    ['Status', f"{status} ({reason or 'unavailable'})"],
                )
            else:
                if status != 'available':
                    QTreeWidgetItem(
                        self.numerical_table,
                        ['Status', f"{status} ({reason})" if reason else status],
                    )
                for label, key in (
                    ('Total time steps', 'total_time_steps'),
                    ('Nonlinear iterations', 'nonlinear_iterations'),
                    ('Linear iterations', 'linear_iterations'),
                    ('Failed time steps', 'failed_time_steps'),
                    ('Timestep cuts', 'timestep_cuts'),
                    ('Solver time (s)', 'solver_time_s'),
                ):
                    QTreeWidgetItem(self.numerical_table, [label, _fmt(num_diag.get(key))])
                if num_diag.get('cnv_max') is not None:
                    QTreeWidgetItem(self.numerical_table, ['Max CNV residual', _fmt(num_diag.get('cnv_max'))])
                if num_diag.get('mb_max') is not None:
                    QTreeWidgetItem(self.numerical_table, ['Max MB residual', _fmt(num_diag.get('mb_max'))])
                warnings = num_diag.get('convergence_warnings') or []
                if warnings:
                    for i, warn in enumerate(warnings, 1):
                        QTreeWidgetItem(self.numerical_table, [f'Warning {i}', str(warn)])
                else:
                    QTreeWidgetItem(self.numerical_table, ['Convergence warnings', 'none recorded'])

        self.artifacts_table.clear()
        art = dataset['output_artifacts']
        if art['status'] != 'available':
            QTreeWidgetItem(self.artifacts_table, ['—', art['status'], str(art.get('reason') or 'unavailable')])
        else:
            files = art.get('files') or []
            if not files:
                QTreeWidgetItem(self.artifacts_table, ['—', 'none', 'No simulator output files found in out_dir'])
            else:
                for f in files:
                    QTreeWidgetItem(self.artifacts_table, [
                        _fmt(f.get('name')), _fmt(f.get('ext')), _fmt(f.get('size_bytes')),
                    ])

    def _refresh_vector_combo(self) -> None:
        if self._dataset is None:
            return
        scope = self.scope_combo.currentText()
        names = sd.vector_names(self._dataset, scope=scope)
        self.vector_combo.blockSignals(True)
        self.vector_combo.clear()
        self.vector_combo.addItems(names)
        self.vector_combo.blockSignals(False)
        if names:
            self._draw_vector(names[0])
        elif self._overlay_vectors:
            self._draw_active()
        else:
            self.vector_canvas.clear(f'No stored summary vectors for scope "{scope}".')
        self._update_overlay_controls()

    def active_vectors(self) -> list[str]:
        """Return currently selected primary vector plus unique overlay vectors (preserving order)."""
        out: list[str] = []
        primary = self.vector_combo.currentText().strip()
        if primary:
            out.append(primary)
        for v in self._overlay_vectors:
            if v and v not in out:
                out.append(v)
        return out

    def add_overlay(self, vector: str | None = None) -> None:
        if self._dataset is None:
            return
        vec = (vector if vector is not None else self.vector_combo.currentText()).strip()
        if not vec or vec in self._overlay_vectors or len(self._overlay_vectors) >= 6:
            return
        self._overlay_vectors.append(vec)
        self._draw_active()
        self._update_overlay_controls()

    def clear_overlays(self) -> None:
        self._overlay_vectors.clear()
        if self._dataset is not None:
            self._draw_active()
        self._update_overlay_controls()

    def export_active_csv(self, path: str | Path) -> Path:
        """Write active_vectors() stored summary points to CSV at ``path`` (no interpolation)."""
        if self._dataset is None:
            raise ValueError('No simulation dataset loaded for CSV export.')
        csv_text = sd.export_vectors_csv(self._dataset, self.active_vectors())
        dest = Path(path)
        dest.write_text(csv_text, encoding='utf-8')
        return dest

    def _export_csv_dialog(self) -> None:
        if self._dataset is None or not self.active_vectors():
            return
        run_id = (self._dataset.get('run') or {}).get('id', 'run')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export summary vectors as CSV', f'run_{run_id}_summary.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_active_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export CSV', str(exc))

    def export_numerical_csv(self, path: str | Path) -> Path:
        """Write Core numerical convergence diagnostics to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No simulation dataset loaded for numerical CSV export.')
        csv_text = sd.export_numerical_csv(self._dataset)
        dest = Path(path)
        dest.write_text(csv_text, encoding='utf-8')
        return dest

    def _export_numerical_dialog(self) -> None:
        if self._dataset is None:
            return
        run_id = (self._dataset.get('run') or {}).get('id', 'run')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export numerical convergence diagnostics as CSV', f'run_{run_id}_numerical.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_numerical_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export numerical CSV', str(exc))

    def export_summary_checks_csv(self, path: str | Path) -> Path:
        """Write Core simulation summary consistency checks to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No simulation dataset loaded for summary checks CSV export.')
        csv_text = sd.export_summary_checks_csv(self._dataset)
        dest = Path(path)
        dest.write_text(csv_text, encoding='utf-8')
        return dest

    def _export_checks_dialog(self) -> None:
        if self._dataset is None:
            return
        run_id = (self._dataset.get('run') or {}).get('id', 'run')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export summary consistency checks as CSV', f'run_{run_id}_summary_checks.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_summary_checks_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export summary checks CSV', str(exc))

    def export_material_balance_csv(self, path: str | Path) -> Path:
        """Write Core independent material balance reconciliation to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No simulation dataset loaded for material balance CSV export.')
        csv_text = sd.export_material_balance_csv(self._dataset)
        dest = Path(path)
        dest.write_text(csv_text, encoding='utf-8')
        return dest

    def _export_mb_dialog(self) -> None:
        if self._dataset is None:
            return
        run_id = (self._dataset.get('run') or {}).get('id', 'run')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export material balance reconciliation as CSV', f'run_{run_id}_material_balance.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_material_balance_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export material balance CSV', str(exc))

    def export_operational_controls_csv(self, path: str | Path) -> Path:
        """Write Core operational controls comparison to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No simulation dataset loaded for operational controls CSV export.')
        csv_text = sd.export_operational_controls_csv(self._dataset)
        dest = Path(path)
        dest.write_text(csv_text, encoding='utf-8')
        return dest

    def _export_controls_dialog(self) -> None:
        if self._dataset is None:
            return
        run_id = (self._dataset.get('run') or {}).get('id', 'run')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export operational controls comparison as CSV', f'run_{run_id}_controls.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_operational_controls_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export operational controls CSV', str(exc))

    def export_history_alignment_csv(self, path: str | Path) -> Path:
        """Write Core observed-vs-simulated history alignment metrics to CSV at ``path``."""
        if self._dataset is None:
            raise ValueError('No simulation dataset loaded for history alignment CSV export.')
        csv_text = sd.export_history_alignment_csv(self._dataset)
        dest = Path(path)
        dest.write_text(csv_text, encoding='utf-8')
        return dest

    def _export_history_dialog(self) -> None:
        if self._dataset is None:
            return
        run_id = (self._dataset.get('run') or {}).get('id', 'run')
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export history alignment metrics as CSV', f'run_{run_id}_history_alignment.csv', 'CSV files (*.csv)',
        )
        if not path:
            return
        try:
            self.export_history_alignment_csv(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, 'Could not export history alignment CSV', str(exc))

    def _on_history_pair_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        if self._dataset is None or item is None:
            return
        obs = item.text(0).strip()
        sim = item.text(1).strip()
        if not obs or obs == '—' or not sim or sim == '—':
            return
        fig = sd.summary_figure(self._dataset, [obs, sim], title=f'Observed vs Simulated — {obs} / {sim}')
        if fig is not None:
            self.vector_canvas.set_figure(fig)
            self.plot_tabs.setCurrentWidget(self.vector_canvas)

    def _emit_resinsight_run(self) -> None:
        if self._dataset is None:
            return
        run_id = (self._dataset.get('run') or {}).get('id')
        if isinstance(run_id, int) and run_id > 0:
            self.resinsight_run_requested.emit(run_id)

    def _update_overlay_controls(self) -> None:
        has_ds = self._dataset is not None
        has_vec = bool(self.vector_combo.currentText().strip())
        has_active = bool(self.active_vectors())
        num_diag = self._dataset.get('numerical_diagnostics') if has_ds else None
        has_num = isinstance(num_diag, dict) and str(num_diag.get('status') or 'not_available') != 'not_available'
        sc = self._dataset.get('summary_checks') if has_ds else None
        has_checks = (
            isinstance(sc, dict)
            and sc.get('status') == 'available'
            and any(isinstance(c, dict) for c in (sc.get('checks') or []))
        )
        mb = self._dataset.get('material_balance') if has_ds else None
        has_mb = (
            isinstance(mb, dict)
            and str(mb.get('status') or 'not_available') != 'not_available'
            and any(isinstance(p, dict) for p in (mb.get('phases') or []))
        )
        oc = self._dataset.get('operational_controls') if has_ds else None
        has_controls = (
            isinstance(oc, dict)
            and str(oc.get('status') or 'not_available') != 'not_available'
            and any(isinstance(w, dict) for w in (oc.get('wells') or []))
        )
        ha = self._dataset.get('history_alignment') if has_ds else None
        has_history = (
            isinstance(ha, dict)
            and ha.get('status') == 'available'
            and any(isinstance(p, dict) for p in (ha.get('pairs') or []))
        )
        art = self._dataset.get('output_artifacts') if has_ds else None
        has_outputs = (
            isinstance(art, dict)
            and art.get('status') == 'available'
            and bool(art.get('files'))
        )
        self.overlay_btn.setEnabled(has_ds and has_vec and len(self._overlay_vectors) < 6)
        self.clear_overlays_btn.setEnabled(bool(self._overlay_vectors))
        self.export_csv_btn.setEnabled(has_ds and has_active)
        self.export_numerical_btn.setEnabled(has_num)
        self.export_checks_btn.setEnabled(has_checks)
        self.export_mb_btn.setEnabled(has_mb)
        self.export_controls_btn.setEnabled(has_controls)
        self.export_history_btn.setEnabled(has_history)
        self.resinsight_btn.setEnabled(has_ds and has_outputs)
        if self._overlay_vectors:
            self.overlay_label.setText('Overlays: ' + ', '.join(self._overlay_vectors))
        else:
            self.overlay_label.setText('')

    def _on_scope_changed(self, _scope: str) -> None:
        self._refresh_vector_combo()

    def _on_vector_changed(self, vector: str) -> None:
        if self._dataset is not None and vector:
            self._draw_vector(vector)
        self._update_overlay_controls()

    def _draw_vector(self, vector: str) -> None:
        assert self._dataset is not None
        vecs = [vector] + [v for v in self._overlay_vectors if v != vector]
        fig = sd.summary_figure(self._dataset, vecs)
        if fig is not None:
            self.vector_canvas.set_figure(fig)
        else:
            self.vector_canvas.clear(f'No stored data points for {vector}.')

    def _draw_active(self) -> None:
        assert self._dataset is not None
        vecs = self.active_vectors()
        if not vecs:
            self.vector_canvas.clear('No stored summary vectors selected.')
            return
        fig = sd.summary_figure(self._dataset, vecs)
        if fig is not None:
            self.vector_canvas.set_figure(fig)
        else:
            self.vector_canvas.clear('No stored data points for selected vectors.')
