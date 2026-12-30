"""Native read-only restart state slices of a stored simulation run (#219, agugun/arsnt#546).

A "Restart state" tab beside the stored simulation run's plots: the run's report steps and cell keywords from Core,
then one keyword at one step on a layer, row or column, drawn on cell-index axes. Every number shown is Core's: the
values, inactive cells (null), the unit by the Eclipse convention, and the slice's min, max and counts, which are also
its colour range (#219: per-slice range). Reads run on a worker with a generation counter; only the newest answer is
shown.

A click pins a cell (#222). Where Core's comparison of the run's grid with its deck's geo version allows it
(agugun/arsnt#550: same dimensions, ACTNUM compared), "Open in geo model" asks the workbench to open that geo version
at the cell; a cell Core lists as active on one side only is offered with Core's words as a notice.

The step's well connections in the slice (#226, agugun/arsnt#558) are drawn in their cells, open filled and shut
hollow, each well named once, as Core lists them; a "Wells" checkbox hides them.

A "Region" choice (#228, agugun/arsnt#573) narrows the slice to one region of the run's INIT file, as Core lists them:
Core's region slice, with the cells outside the region in a neutral colour apart from inactive ones (found from
Core's whole slice of the same plane), the colour range over the region, and the region kept when the slice changes.

The geo model's QC findings (#231, agugun/arsnt#578) are marked in their cells, red for fail and amber for warn, as
Core lists them where the run's grid has the geo model's dimensions; a "QC" checkbox hides them.

Reads (#252): a read a newer ask replaces is stopped, its Core process ended. Core's last CACHE_SIZE slice answers
are kept, the oldest used dropped first, and shown again without asking Core, with a note in the status line; a
region slice takes its whole slice from them when it's there. They are dropped on Refresh, a new run or listing, and
when the workspace's storage paths change. Refusals aren't kept.
"""
from __future__ import annotations

import copy
from collections import OrderedDict
from functools import partial

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .backend import Connection, CoreCancel, CoreCancelled, StudyReader
from . import sim_state_data as ssd
from .plot_canvas import NativePlotCanvas

BUSY_TEXT = 'Asking ARSNT Core…'
CACHE_SIZE = 32                                # slices kept per run (#252 D2, the maintainer's number)
CACHED_TEXT = "from this session's cache: Refresh to read again"
PIN_COLOUR = '#FF3B30'


class _Signals(QObject):
    finished = Signal(int, object, str)


class ReadState(QRunnable):
    """One read from Core: the listing (no slice) or one slice; for a region slice (#228), Core's whole slice too, to
    tell the cells outside the region from inactive ones, unless it's given from the cache (#252 D4). Answers
    (answer, whole), the whole slice None when it wasn't read. `cancel` stops it (#252 D1)."""

    def __init__(self, generation: int, connection: Connection, run_id: int, ask: tuple = (), whole: dict | None = None,
                 cancel: CoreCancel | None = None, read: str = 'read_sim_state'):
        super().__init__()
        self.read = read
        self.generation, self.connection, self.run_id, self.ask = generation, connection, run_id, ask
        self.whole, self.cancel = whole, cancel or CoreCancel()
        self.signals = _Signals()

    def run(self):
        try:
            read = getattr(StudyReader(self.connection), self.read)
            whole = None
            if len(self.ask) == 5 and self.ask[4] is not None:
                answer = read(self.run_id, *self.ask[:4], region=self.ask[4], cancel=self.cancel)
                if self.whole is None:
                    whole = read(self.run_id, *self.ask[:4], cancel=self.cancel)
            else:
                answer = read(self.run_id, *self.ask[:4], cancel=self.cancel)
            data = (answer, whole)
        except CoreCancelled:
            return                                      # a newer ask replaced it: nothing to say (#252 D1)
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
        self.listing: dict | None = None           # for the geo model's QC findings in a cell (#231)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self._panning_idx is not None or not self.slice_data:
            return
        text = self.cell_text_at(event.position())
        if text:
            self.hover_changed.emit(text)

    def cell_at(self, x: float, y: float) -> dict | None:
        """The slice's cell at data (x, y): its I, J, K, its place in the slice and Core's value; None off it."""
        d = self.slice_data
        if not d:
            return None
        rows, cols = d['slice']['shape']
        c, r = round(x), round(y)
        if not (1 <= c <= cols and 1 <= r <= rows):
            return None
        sl = d['slice']
        ijk = {sl['rows']: r, sl['columns']: c, ssd.AXES[sl['axis']]: sl['index']}
        return {'ijk': [ijk['I'], ijk['J'], ijk['K']], 'xy': (c, r), 'value': d['values'][r - 1][c - 1]}

    def cell_text_at(self, pos) -> str:
        """I, J, K and the value with its unit, for the cell under pos; '' off the slice."""
        hit = self._subplot_at(pos)
        if hit is None or not self.slice_data:
            return ''
        cell = self.cell_at(*self._px_to_data(hit[1], pos))
        return self.cell_text(cell) if cell else ''

    def cell_text(self, cell: dict) -> str:
        d = self.slice_data
        i, j, k = cell['ijk']
        v = cell['value']
        where = f"I {i}  J {j}  K {k}"
        c, r = cell['xy']
        tail = self._findings(cell) + self._wells(cell)
        if d.get('outside') and d['outside'][r - 1][c - 1]:
            return f'{where}   outside {ssd.region_label(d)}' + tail                 # #228 D4: no value
        if v is None:
            what = 'inactive cell' if not d['stats']['non_finite'] else 'inactive cell or value not finite'
            return f'{where}   {what}' + tail
        unit = d.get('unit') or f"unit not given: {d.get('reason') or 'no reason given'}"
        return f"{where}   {d['keyword']} {v:.6g} {unit}" + tail

    def _findings(self, cell: dict) -> str:
        """The geo model's QC findings naming the cell (#231 D3), after the value."""
        return ''.join(f'   {ssd.qc_finding_text(f)}' for f in ssd.qc_at(self.listing or {}, cell['ijk']))

    def _wells(self, cell: dict) -> str:
        """Core's connections in the cell (#226 D3), after the value."""
        conns = ssd.connections_at(self.slice_data, cell['ijk'])
        return ''.join(f'   {ssd.connection_text(c)}' for c in conns)


class NativeSimStateView(QWidget):
    changed = Signal()
    open_geo_cell = Signal(int, list, str)     # geo version id, [I, J, K], where the cell came from (#222)
    # what the initial state's view (#298) reads and says differently
    READ = 'read_sim_state'
    NONE_LOADED = 'No stored simulation run loaded.'
    LISTING_TEXT = "the run's report steps"
    STATE_TEXT = 'restart state'
    INIT_TEXT = "the run's INIT file"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._generation = 0
        self._building = False
        self.target: tuple[Connection, int] | None = None
        self.listing: dict | None = None
        self.slice: dict | None = None
        self.pending: tuple | None = None          # what is being asked of Core now (None: nothing)
        self.pinned: dict | None = None            # the clicked cell (#222): ijk, xy, value, step
        self.offered = False                       # whether Core's comparison allows the link for it (#222 D3)
        self._repin: dict | None = None            # a pin carried over a change of region on the same plane (#228 D4)
        self._cache: OrderedDict[tuple, dict] = OrderedDict()   # Core's slice answers, as parsed (#252 D2)
        self._cancel: CoreCancel | None = None     # the pending read's (#252 D1)
        self._cancels: dict[int, CoreCancel] = {}  # every read still running, by generation; stopped if the view goes
        self._given_whole: dict | None = None
        self.destroyed.connect(partial(_stop_all, self._cancels))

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
        self.region_combo = QComboBox()
        self.region_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for label, w in (('Step', self.step_combo), ('Keyword', self.kw_combo), ('Slice', self.axis_combo),
                         ('Index', self.index_spin), ('Region', self.region_combo)):
            lab = QLabel(label)
            if w is self.step_combo:
                self.step_label = lab
            bar.addWidget(lab)
            bar.addWidget(w)
        self.wells_check = QCheckBox('Wells')
        self.wells_check.setChecked(True)
        self.wells_check.setToolTip("The step's well connections in this slice, as Core reads them from the restart "
                                    'file: open filled, shut hollow')
        self.wells_check.toggled.connect(self._redraw)
        bar.addWidget(self.wells_check)
        self.qc_check = QCheckBox('QC')
        self.qc_check.setChecked(True)
        self.qc_check.setToolTip("The geo model's warn and fail QC findings in this slice, as Core lists them: red "
                                 'fail, amber warn')
        self.qc_check.toggled.connect(self._redraw)
        bar.addWidget(self.qc_check)
        bar.addStretch(1)
        root.addLayout(bar)
        self.status_label = QLabel(self.NONE_LOADED)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        split = QSplitter(Qt.Horizontal)
        self.canvas = StateCanvas()
        self.canvas.hover_changed.connect(self._hover)
        self.canvas.point_clicked.connect(self._clicked)
        split.addWidget(self.canvas)
        panel = QWidget()
        self.form = QFormLayout(panel)
        self.fields: dict[str, QLabel] = {}
        for name in ('Run', 'Step', 'Keyword', 'Unit', 'Slice', 'Min', 'Max', 'Cells with a value', 'Inactive cells',
                     'Values not finite', 'Wells in slice', 'Grid', 'Regions', 'Geo model', 'Geo QC findings', 'UNRST',
                     'EGRID', 'INIT'):
            lab = QLabel('—')
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.fields[name] = lab
            self.form.addRow(name, lab)
        self.hover_label = QLabel('')
        self.form.addRow('Under the pointer', self.hover_label)
        self.pin_label = QLabel('')
        self.pin_label.setWordWrap(True)
        self.pin_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.form.addRow('Pinned cell', self.pin_label)
        self.open_geo_btn = QPushButton('Open in geo model')
        self.open_geo_btn.setToolTip("The deck's geo version, opened in the workbench at this cell's layer, "
                                     'with the cell pinned')
        self.open_geo_btn.clicked.connect(self._open_geo)
        self.form.addRow('', self.open_geo_btn)
        self.link_notice = QLabel('')
        self.link_notice.setWordWrap(True)
        self.form.addRow('', self.link_notice)
        split.addWidget(self._details(panel))
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)

        self.step_combo.currentIndexChanged.connect(self._step_changed)
        self.kw_combo.currentIndexChanged.connect(self._ask_slice)
        self.axis_combo.currentIndexChanged.connect(self._axis_changed)
        self.index_spin.valueChanged.connect(self._ask_slice)
        self.region_combo.currentIndexChanged.connect(self._ask_slice)
        self.clear(self.NONE_LOADED)

    def _details(self, panel: QWidget) -> QWidget:
        """The details beside the picture, as the view lays them out."""
        return panel

    # ---- what the workbench calls
    def set_theme(self, theme: str) -> None:
        self.canvas.set_theme(theme)

    def invalidate(self, message: str = '') -> None:
        self._generation += 1
        self.stop_reads()
        self.target = None
        self.pending = None
        self._cache.clear()                            # a new run or Refresh: nothing kept (#252 D3)
        self.clear(message or self.NONE_LOADED)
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

    def stop_reads(self) -> None:
        """Ends every Core read this view has running (#252 D1); their answers, if any, are dropped."""
        self._cancel = None
        _stop_all(self._cancels)

    # ---- reads
    def _cached(self, key: tuple) -> dict | None:
        """A kept answer, a copy, the newest used; none once the workspace's storage paths have changed (#252 D3)."""
        connection = self.target[0]
        if key not in self._cache:
            return None
        if Connection.load(connection.config) != connection:
            self._cache.clear()                        # Core's read will say why
            return None
        self._cache.move_to_end(key)
        return copy.deepcopy(self._cache[key])

    def _keep(self, key: tuple, answer: dict) -> None:
        self._cache[key] = copy.deepcopy(answer)
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)

    def _ask(self, ask: tuple, keep_pin: dict | None = None) -> None:
        connection, run_id = self.target
        self.unpin()                                   # a cell is pinned on the slice it was clicked on
        self._repin = keep_pin                         # ... or carried over a change of region (#228 D4)
        self._generation += 1
        if self._cancel is not None:                   # a newer ask: the pending read is stopped (#252 D1)
            self._cancel.cancel()
            for g in [g for g, c in self._cancels.items() if c is self._cancel]:
                del self._cancels[g]                   # a stopped worker answers nothing
            self._cancel = None
        whole = None
        if ask:
            ask = _key(ask)
            answer = self._cached(ask)
            whole = self._cached(ask[:4] + (None,)) if ask[4] is not None else None
            if answer is not None and (ask[4] is None or whole is not None):
                self.pending = ask
                self._answered((answer, whole), '', cached=True)
                return
        self.pending = ask
        what = self.LISTING_TEXT if not ask else f'{ask[1]} at step {ask[0]}, {ask[2]} {ask[3]}'
        if len(ask) == 5 and ask[4] is not None:
            what += f', within {ask[4][0]} {ask[4][1]}'
        self.status_label.setText(f'{BUSY_TEXT} ({what})')
        if hasattr(self.canvas, 'set_busy') and self.canvas.slice_data:
            self.canvas.set_busy(BUSY_TEXT)           # #214's veil, where this Studio has it: the last picture stays
        self._given_whole = whole                      # the whole slice handed to the worker from the cache (#252 D4)
        job = ReadState(self._generation, connection, run_id, ask, whole=whole, read=self.READ)
        self._cancel = self._cancels[self._generation] = job.cancel
        job.signals.finished.connect(self._finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _finished(self, generation: int, data, error: str) -> None:
        self._cancels.pop(generation, None)            # it has ended
        if generation != self._generation or self.target is None:
            return                                     # a newer read, or another run: this answer is dropped
        self._cancel = None
        self._answered(data, error)

    def _answered(self, data, error: str, cached: bool = False) -> None:
        """Core's answer to the pending ask, read now or kept (#252): for a slice, (answer, whole slice or None)."""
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
                self.clear(f'Could not read the {self.STATE_TEXT}: {error}')
        elif self._replaced(data):
            pass                                       # said, and cleared, there
        elif not ask:
            self._cache.clear()                        # a new listing: slices read before it aren't kept (#252 D3)
            self._set_listing(data[0])
        else:
            answer, whole = data
            if not cached:
                self._keep(ask, answer)
                if whole is not None:
                    self._keep(ask[:4] + (None,), whole)
            try:
                data = copy.deepcopy(answer) if not cached else answer
                if ask[4] is not None:
                    whole = whole if whole is not None else copy.deepcopy(self._given_whole)
                    data = ssd.mark_outside(data, copy.deepcopy(whole))
            except Exception as exc:                    # as when the worker checked it (#228 D2)
                self._show_refusal(str(exc) or type(exc).__name__)
            else:
                self._set_slice(data)
                if cached:
                    self.status_label.setText(f'{self.status_label.text()} · {CACHED_TEXT}')
        self.changed.emit()

    def _replaced(self, data: tuple) -> bool:
        """Whether an answer isn't of what the view shows any more; a run's files don't change under it (#298)."""
        return False

    # ---- listing and controls
    def clear(self, message: str) -> None:
        self.listing = self.slice = None
        self.canvas.slice_data = self.canvas.listing = None
        self.qc_check.setEnabled(False)
        self._building = True
        for combo in (self.step_combo, self.kw_combo, self.region_combo):     # a new run: no region (#228 D4)
            combo.clear()
        self._building = False
        self._repin = None
        self._enable(False)
        self.status_label.setText(message)
        self.canvas.clear(message)
        for lab in self.fields.values():
            lab.setText('—')
        self.hover_label.setText('')
        self.unpin()

    def _enable(self, on: bool) -> None:
        for w in (self.step_combo, self.kw_combo, self.axis_combo, self.index_spin):
            w.setEnabled(on)
        self.region_combo.setEnabled(on and self.region_combo.count() > 1)

    def region(self) -> tuple[str, int] | None:
        """The chosen region as (keyword, value), or None for the whole slice."""
        text = self.region_combo.currentData()
        if not text:
            return None
        kw, value = text.split('=')
        return kw, int(value)

    def _set_regions(self, data: dict) -> None:
        """The selector from Core's listing (#228 D1), or off with Core's reason (D5)."""
        off = ssd.regions_off(data)
        self._building = True
        self.region_combo.clear()
        for label, region in ssd.region_choices(data):           # Qt keeps text, not tuples: NAME=N as the data
            self.region_combo.addItem(label, f'{region[0]}={region[1]}' if region else '')
        self._building = False
        self.region_combo.setToolTip(off or f'Within one region of {self.INIT_TEXT}, as Core lists them')
        self.fields['Regions'].setText(off or ', '.join(
            f"{r['keyword']} ({len(r['values'])} value{'' if len(r['values']) == 1 else 's'})"
            for r in data['regions']))

    def _set_listing(self, data: dict) -> None:
        self.listing = data
        self.canvas.listing = data
        off = ssd.qc_off(data)
        self.qc_check.setEnabled(not off)
        self.qc_check.setToolTip(off or "The geo model's warn and fail QC findings in this slice, as Core lists them: "
                                        'red fail, amber warn')
        self.fields['Geo QC findings'].setText(ssd.qc_text(data, None))
        qc = (((data.get('geo_link') or {}).get('geo') or {}).get('qc') or {})
        self.fields['Geo model'].setToolTip(f"QC summary: {qc['file']['path']}" if qc.get('file') else '')
        steps = [s for s in data['steps'] if s['keywords']]
        f = self.fields
        self._set_owner(data)
        f['Grid'].setText(f"{' x '.join(map(str, data['grid']['dims']))} · {data['grid']['active_cells']} active cells")
        f['Geo model'].setText(ssd.geo_text(data))
        self._files(data)
        self._set_regions(data)
        if not steps:
            self.clear('The run\'s restart file has no cell keywords at any report step.')
            self.listing = data
            f['Geo model'].setText(ssd.geo_text(data))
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

    def _set_owner(self, data: dict) -> None:
        run = data['run']
        self.fields['Run'].setText(f"#{run['id']}" + (f" · {run['status']}" if run.get('status') else ''))

    def _files(self, data: dict) -> None:
        for name in ('UNRST', 'EGRID', 'INIT'):
            fi = data['files'].get(name)
            if fi is None:
                if name == 'INIT' and 'INIT' not in (self.listing or {}).get('files', {}):
                    self.fields[name].setText('—')
                continue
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
        ask = (step['index'], kw, self.axis_combo.currentData(), self.index_spin.value())
        region = self.region()
        same_plane = self.slice is not None and (self.slice['step']['index'], self.slice['keyword'],
                                                 self.slice['slice']['axis'], self.slice['slice']['index']) == ask
        self._ask(ask + (region,), keep_pin=dict(self.pinned) if same_plane and self.pinned else None)

    # ---- a slice
    def _set_slice(self, data: dict) -> None:
        self.slice = data
        self.canvas.slice_data = data
        self.canvas.set_figure(self._picture())
        reg = data.get('region')
        if reg and not reg['cells_in_slice']:
            self.canvas.clear(f"No cell of {ssd.region_label(data)} in this slice "
                              f"({data['stats']['outside_region']:,} active cells outside it).")
        elif not data['stats']['count']:
            within = f" of {ssd.region_label(data)}" if reg else ''
            self.canvas.clear(f"No {data['keyword']} value{within} in this slice: every cell is inactive or not "
                              'finite.')
        st, f = data['stats'], self.fields
        f['Step'].setText(ssd.step_text(data['step']))
        f['Keyword'].setText(data['keyword'])
        f['Wells in slice'].setText(ssd.wells_text(data))
        f['Geo QC findings'].setText(ssd.qc_text(self.listing or {}, data))
        f['Unit'].setText(ssd.unit_text(data))
        f['Slice'].setText(f"{ssd.AXIS_LABELS[data['slice']['axis']]} {data['slice']['index']} · "
                           f"{data['slice']['rows']} x {data['slice']['columns']} "
                           f"({data['slice']['shape'][0]} x {data['slice']['shape'][1]})"
                           + (f"\n{ssd.region_text(data)}" if reg else ''))
        f['Min'].setText('—' if st['min'] is None else f"{st['min']:.6g}")
        f['Max'].setText('—' if st['max'] is None else f"{st['max']:.6g}")
        f['Cells with a value'].setText(str(st['count']))
        f['Inactive cells'].setText(str(st['inactive']))
        f['Values not finite'].setText(str(st['non_finite']))
        self._files(data)
        rng = f"{ssd.region_label(data)}'s min and max in this slice" if reg else "this slice's min and max"
        self.status_label.setText(f"Core's values · colour range: {rng} · unit {ssd.unit_text(data)}")
        self.pin_label.setText('Click a cell to pin it.')
        self._carry_pin(data)

    def _carry_pin(self, data: dict) -> None:
        """A pin over a change of region (#228 D4): kept if its cell isn't outside the new region, else a note."""
        keep, self._repin = self._repin, None
        if keep is None:
            return
        c, r = keep['xy']
        if data.get('outside') and data['outside'][r - 1][c - 1]:
            i, j, k = keep['ijk']
            self.pin_label.setText(f"The pinned cell (I {i}  J {j}  K {k}) is outside {ssd.region_label(data)}: "
                                   'unpinned.')
            return
        cell = self.canvas.cell_at(c, r)
        if cell is not None:
            self.pin(cell)

    def _show_refusal(self, error: str) -> None:
        self._repin = None
        self.slice = None
        self.canvas.slice_data = None
        self.canvas.clear(error)
        self.status_label.setText(error)

    def _hover(self, text: str) -> None:
        self.hover_label.setText(text)

    # ---- a pinned cell and its link to the geo model (#222)
    def unpin(self) -> None:
        was = self.pinned
        self.pinned = None
        if was is not None and self.slice is not None:
            self._draw(self._picture())
        self.offered = False
        self.pin_label.setText('Click a cell to pin it.' if self.slice else '')
        self.open_geo_btn.setVisible(False)
        self.link_notice.setText('')

    def _clicked(self, role: str, point: dict) -> None:
        if self.slice is None or self.busy or self.target is None:
            return
        cell = self.canvas.cell_at(float(point.get('x', 0)), float(point.get('y', 0)))
        if cell is None:
            return
        self.pin(cell)

    def pin(self, cell: dict) -> None:
        """Pin the cell, mark it, and offer the geo model where Core's comparison allows it (#222 D2, D3)."""
        self.pinned = {**cell, 'step': self.slice['step']}
        self._draw(self._picture())
        self.pin_label.setText(self.canvas.cell_text(cell))
        self.offered, notice = ssd.cell_link(self.listing or {}, cell['ijk'])
        self.open_geo_btn.setVisible(self.offered)
        self.link_notice.setText(notice)

    def _picture(self) -> dict:
        """The slice, with Core's well connections where the checkbox shows them, and the pin on top."""
        fig = ssd.figure(self.slice)
        if self.qc_check.isChecked() and self.qc_check.isEnabled():       # #231: under the wells and the pin
            fig['data'] += ssd.qc_traces(self.listing or {}, self.slice)
        if self.wells_check.isChecked():
            fig['data'] += ssd.overlay_traces(self.slice)
        if self.pinned is not None:
            c, r = self.pinned['xy']
            fig['data'].append({'type': 'scatter', 'mode': 'markers', 'x': [c], 'y': [r], 'showlegend': False,
                                'marker': {'symbol': 'diamond', 'size': 12, 'color': PIN_COLOUR},
                                'hoverinfo': 'skip', 'meta': {'role': 'skip'}})
        return fig

    def _redraw(self, *_) -> None:
        if self.slice is not None and self.slice['stats']['count']:
            self._draw(self._picture())

    def _draw(self, fig: dict) -> None:
        """The same slice redrawn (a pin marked or taken off), with the zoom and pan kept."""
        ranges = self.canvas.view_ranges()
        self.canvas.set_figure(fig)
        self.canvas.restore_ranges(ranges)

    def source_text(self) -> str:
        _, run_id = self.target
        return f"from run #{run_id}, {ssd.step_text(self.pinned['step'])}"

    def _open_geo(self) -> None:
        if self.pinned is None or self.target is None or not self.offered:
            return
        g = self.listing['geo_link']['geo']
        self.open_geo_cell.emit(g['geo_version_id'], list(self.pinned['ijk']), self.source_text())

    def show_link_notice(self, text: str) -> None:
        self.link_notice.setText(text)


def _key(ask: tuple) -> tuple:
    """A slice ask as the cache keys it (#252 D2): step, keyword, axis, index and region (None: the whole slice)."""
    return tuple(ask[:4]) + (ask[4] if len(ask) > 4 else None,)


def _stop_all(cancels: dict) -> None:
    """Ends the Core reads of a view, also once it's gone (#252 D1)."""
    for c in list(cancels.values()):
        c.cancel()
    cancels.clear()
