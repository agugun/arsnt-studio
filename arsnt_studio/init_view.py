"""Native read-only Initialization & FIP QA/QC view for Core's declared init dataset v1 (#173)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader
from .fluid_view import _Signals
from . import init_data as idata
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
        ctrl.addStretch(1)
        root.addLayout(ctrl)

        splitter = QSplitter(Qt.Vertical)
        root.addWidget(splitter, 1)

        # Upper: Plot tabs
        self.plot_tabs = QTabWidget()
        self.fip_canvas = NativePlotCanvas()
        self.region_canvas = NativePlotCanvas()
        self._all_canvases = (self.fip_canvas, self.region_canvas)
        self.plot_tabs.addTab(self.fip_canvas, 'Field Fluids-in-Place')
        self.plot_tabs.addTab(self.region_canvas, 'Regional Fluids-in-Place')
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

        self.table_tabs.addTab(self.components_table, 'Components')
        self.table_tabs.addTab(self.fip_table, 'Fluids-in-Place')
        self.table_tabs.addTab(self.fip_closure_table, 'FIP Closure')
        self.table_tabs.addTab(self.deck_checks_table, 'Deck Checks')
        self.table_tabs.addTab(self.checks_table, 'Init Checks')
        self.table_tabs.addTab(self.gate_table, 'Acceptance Gate')
        splitter.addWidget(self.table_tabs)

    def set_theme(self, theme: str) -> None:
        for canvas in self._all_canvases:
            canvas.set_theme(theme)

    def reset_zoom(self) -> None:
        current = self.plot_tabs.currentWidget()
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
        self.header_label.setText(message)
        self.summary_label.setText('')
        self.notice_label.setText('')
        for canvas in self._all_canvases:
            canvas.clear(message)
        for tbl in (
            self.components_table, self.fip_table, self.fip_closure_table,
            self.deck_checks_table, self.checks_table, self.gate_table,
        ):
            tbl.clear()
        self._update_export_controls()

    def set_dataset(self, dataset: dict) -> None:
        self._dataset = dataset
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
        self.notice_label.setText(
            f"{stale_warn}{fip_warn}{dc_warn}Read-only Core snapshot ({dataset['stored_source_fingerprint'][:36]}…) · "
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
            ('Accepted view SHA-256', gate.get('accepted_sha256')),
            ('Latest reviewer', latest.get('reviewer')),
            ('Latest decision', latest.get('decision')),
            ('Latest comment', latest.get('comment')),
            ('Decided at', latest.get('decided_at')),
            ('Total init reviews', ir.get('review_count')),
        ):
            QTreeWidgetItem(self.gate_table, [label, _fmt(val)])
