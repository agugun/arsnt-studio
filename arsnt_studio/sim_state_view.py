"""Native read-only restart state slices of a stored simulation run (#219, agugun/arsnt#546).

A "Restart state" tab beside the stored simulation run's plots: the run's report steps and cell keywords from Core,
then one keyword at one step on a layer, row or column, drawn on cell-index axes. Every number shown is Core's: the
values, inactive cells (null), the unit by the Eclipse convention, and the slice's min, max and counts, which are also
its colour range (#219: per-slice range). Reads run on a worker with a generation counter; only the newest answer is
shown.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .backend import Connection, StudyReader
from . import sim_state_data as ssd
from .plot_canvas import NativePlotCanvas

BUSY_TEXT = 'Asking ARSNT Core…'


class _Signals(QObject):
    finished = Signal(int, object, str)


class ReadState(QRunnable):
    """One read from Core: the listing (no slice) or one slice."""

    def __init__(self, generation: int, connection: Connection, run_id: int, ask: tuple = ()):
        super().__init__()
        self.generation, self.connection, self.run_id, self.ask = generation, connection, run_id, ask
        self.signals = _Signals()

    def run(self):
        try:
            data = StudyReader(self.connection).read_sim_state(self.run_id, *self.ask)
        except ssd.NotDeclared as exc:
            self.signals.finished.emit(self.generation, {'not_declared': str(exc)}, '')
        except Exception as exc:                        # an error with no message still says what it was
            self.signals.finished.emit(self.generation, None, str(exc) or type(exc).__name__)
        else:
            self.signals.finished.emit(self.generation, data, '')


class StateCanvas(NativePlotCanvas):
    """The canvas, with a hover readout in cell indices and Core's unit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.slice_data: dict | None = None

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self._panning_idx is not None or not self.slice_data:
            return
        text = self.cell_text_at(event.position())
        if text:
            self.hover_changed.emit(text)

    def cell_text_at(self, pos) -> str:
        """I, J, K and the value with its unit, for the cell under pos; '' off the slice."""
        hit = self._subplot_at(pos)
        d = self.slice_data
        if hit is None or not d:
            return ''
        x, y = self._px_to_data(hit[1], pos)
        rows, cols = d['slice']['shape']
        c, r = round(x), round(y)
        if not (1 <= c <= cols and 1 <= r <= rows):
            return ''
        sl = d['slice']
        ijk = {sl['rows']: r, sl['columns']: c, ssd.AXES[sl['axis']]: sl['index']}
        v = d['values'][r - 1][c - 1]
        where = f"I {ijk['I']}  J {ijk['J']}  K {ijk['K']}"
        if v is None:
            what = 'inactive cell' if not d['stats']['non_finite'] else 'inactive cell or value not finite'
            return f'{where}   {what}'
        unit = d.get('unit') or f"unit not given: {d.get('reason') or 'no reason given'}"
        return f"{where}   {d['keyword']} {v:.6g} {unit}"


class NativeSimStateView(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._generation = 0
        self._building = False
        self.target: tuple[Connection, int] | None = None
        self.listing: dict | None = None
        self.slice: dict | None = None
        self.pending: tuple | None = None          # what is being asked of Core now (None: nothing)

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        bar = QHBoxLayout()
        self.step_combo = QComboBox()
        self.kw_combo = QComboBox()
        self.axis_combo = QComboBox()
        for axis, label in ssd.AXIS_LABELS.items():
            self.axis_combo.addItem(label, axis)
        self.index_spin = QSpinBox()
        self.index_spin.setMinimum(1)
        for label, w in (('Step', self.step_combo), ('Keyword', self.kw_combo), ('Slice', self.axis_combo),
                         ('Index', self.index_spin)):
            bar.addWidget(QLabel(label))
            bar.addWidget(w)
        bar.addStretch(1)
        root.addLayout(bar)
        self.status_label = QLabel('No stored simulation run loaded.')
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        split = QSplitter(Qt.Horizontal)
        self.canvas = StateCanvas()
        self.canvas.hover_changed.connect(self._hover)
        split.addWidget(self.canvas)
        panel = QWidget()
        self.form = QFormLayout(panel)
        self.fields: dict[str, QLabel] = {}
        for name in ('Run', 'Step', 'Keyword', 'Unit', 'Slice', 'Min', 'Max', 'Cells with a value', 'Inactive cells',
                     'Values not finite', 'Grid', 'UNRST', 'EGRID'):
            lab = QLabel('—')
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.fields[name] = lab
            self.form.addRow(name, lab)
        self.hover_label = QLabel('')
        self.form.addRow('Under the pointer', self.hover_label)
        split.addWidget(panel)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)

        self.step_combo.currentIndexChanged.connect(self._step_changed)
        self.kw_combo.currentIndexChanged.connect(self._ask_slice)
        self.axis_combo.currentIndexChanged.connect(self._axis_changed)
        self.index_spin.valueChanged.connect(self._ask_slice)
        self.clear('No stored simulation run loaded.')

    # ---- what the workbench calls
    def set_theme(self, theme: str) -> None:
        self.canvas.set_theme(theme)

    def invalidate(self, message: str = 'No stored simulation run loaded.') -> None:
        self._generation += 1
        self.target = None
        self.pending = None
        self.clear(message)
        self.changed.emit()

    def load(self, connection: Connection, run_id: int) -> None:
        self.invalidate()
        self.target = (connection, run_id)
        self._ask(())
        self.changed.emit()

    def refresh(self) -> None:
        if self.target:
            self.load(*self.target)

    @property
    def busy(self) -> bool:
        return self.pending is not None

    # ---- reads
    def _ask(self, ask: tuple) -> None:
        connection, run_id = self.target
        self._generation += 1
        self.pending = ask
        what = 'the run\'s report steps' if not ask else f'{ask[1]} at step {ask[0]}, {ask[2]} {ask[3]}'
        self.status_label.setText(f'{BUSY_TEXT} ({what})')
        if hasattr(self.canvas, 'set_busy') and self.canvas.slice_data:
            self.canvas.set_busy(BUSY_TEXT)           # #214's veil, where this Studio has it: the last picture stays
        job = ReadState(self._generation, connection, run_id, ask)
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _finished(self, generation: int, data, error: str) -> None:
        if generation != self._generation or self.target is None:
            return                                     # a newer read, or another run: this answer is dropped
        ask, self.pending = self.pending, None
        if hasattr(self.canvas, 'set_busy'):
            self.canvas.set_busy('')
        _, run_id = self.target
        if isinstance(data, dict) and 'not_declared' in data:
            self.clear(data['not_declared'])
        elif error:
            if ask:
                self._show_refusal(error)
            else:
                self.clear(f'Could not read the restart state: {error}')
        elif not ask:
            self._set_listing(data)
        else:
            self._set_slice(data)
        self.changed.emit()

    # ---- listing and controls
    def clear(self, message: str) -> None:
        self.listing = self.slice = None
        self.canvas.slice_data = None
        self._building = True
        for combo in (self.step_combo, self.kw_combo):
            combo.clear()
        self._building = False
        self._enable(False)
        self.status_label.setText(message)
        self.canvas.clear(message)
        for lab in self.fields.values():
            lab.setText('—')
        self.hover_label.setText('')

    def _enable(self, on: bool) -> None:
        for w in (self.step_combo, self.kw_combo, self.axis_combo, self.index_spin):
            w.setEnabled(on)

    def _set_listing(self, data: dict) -> None:
        self.listing = data
        steps = [s for s in data['steps'] if s['keywords']]
        f = self.fields
        f['Run'].setText(f"#{data['run']['id']}" + (f" · {data['run']['status']}" if data['run'].get('status') else ''))
        f['Grid'].setText(f"{' x '.join(map(str, data['grid']['dims']))} · {data['grid']['active_cells']} active cells")
        self._files(data)
        if not steps:
            self.clear('The run\'s restart file has no cell keywords at any report step.')
            self.listing = data
            return
        self._building = True
        self.step_combo.clear()
        for s in steps:
            self.step_combo.addItem(ssd.step_text(s), s['index'])
        self._building = False
        self._enable(True)
        self.status_label.setText(f"{len(data['steps'])} report steps · unit system "
                                  f"{data['unit_system'] or 'not named by the restart file'}")
        self._step_changed()

    def _files(self, data: dict) -> None:
        for name in ('UNRST', 'EGRID'):
            fi = data['files'][name]
            self.fields[name].setText(f"{fi['path']}\n{fi['size_bytes']:,} bytes · modified {fi['modified']}")

    def _step(self) -> dict | None:
        idx = self.step_combo.currentData()
        return next((s for s in (self.listing or {}).get('steps', []) if s['index'] == idx), None)

    def _step_changed(self, *_):
        if self._building:
            return
        step = self._step()
        if step is None:
            return
        keep = self.kw_combo.currentText()
        self._building = True
        self.kw_combo.clear()
        self.kw_combo.addItems(step['keywords'])
        if keep in step['keywords']:
            self.kw_combo.setCurrentText(keep)
        elif 'PRESSURE' in step['keywords']:
            self.kw_combo.setCurrentText('PRESSURE')
        self._building = False
        self._axis_changed()

    def _axis_changed(self, *_):
        if self._building or not self.listing:
            return
        nx, ny, nz = self.listing['grid']['dims']
        top = {'layer': nz, 'row': ny, 'column': nx}[self.axis_combo.currentData()]
        self._building = True
        self.index_spin.setMaximum(top)
        self._building = False
        self._ask_slice()

    def _ask_slice(self, *_):
        if self._building or not self.listing or self.target is None:
            return
        step = self._step()
        kw = self.kw_combo.currentText()
        if step is None or not kw:
            return
        self._ask((step['index'], kw, self.axis_combo.currentData(), self.index_spin.value()))

    # ---- a slice
    def _set_slice(self, data: dict) -> None:
        self.slice = data
        self.canvas.slice_data = data
        self.canvas.set_figure(ssd.figure(data))
        if not data['stats']['count']:
            self.canvas.clear(f"No {data['keyword']} value in this slice: every cell is inactive or not finite.")
        st, f = data['stats'], self.fields
        f['Step'].setText(ssd.step_text(data['step']))
        f['Keyword'].setText(data['keyword'])
        f['Unit'].setText(ssd.unit_text(data))
        f['Slice'].setText(f"{ssd.AXIS_LABELS[data['slice']['axis']]} {data['slice']['index']} · "
                           f"{data['slice']['rows']} x {data['slice']['columns']} "
                           f"({data['slice']['shape'][0]} x {data['slice']['shape'][1]})")
        f['Min'].setText('—' if st['min'] is None else f"{st['min']:.6g}")
        f['Max'].setText('—' if st['max'] is None else f"{st['max']:.6g}")
        f['Cells with a value'].setText(str(st['count']))
        f['Inactive cells'].setText(str(st['inactive']))
        f['Values not finite'].setText(str(st['non_finite']))
        self._files(data)
        self.status_label.setText(f"Core's values · colour range: this slice's min and max · unit "
                                  f"{ssd.unit_text(data)}")

    def _show_refusal(self, error: str) -> None:
        self.slice = None
        self.canvas.slice_data = None
        self.canvas.clear(error)
        self.status_label.setText(error)

    def _hover(self, text: str) -> None:
        self.hover_label.setText(text)
