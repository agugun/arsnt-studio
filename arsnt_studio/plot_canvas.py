"""Pure-PySide6 native 2D scientific plot canvas for ARSNT Core QC figures.

Renders ARSNT Core's structured figure JSON (heatmaps, scatter/line/text, histograms,
box plots, multi-subplot layouts, shapes, annotations, reversed/log axes, colorbars)
directly with Qt QPainter/QImage — zero browser, zero WebEngine, zero extra packages.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPolygonF,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

PALETTE = [
    '#1F77B4', '#D62728', '#2CA02C', '#FF7F0E', '#9467BD',
    '#17BECF', '#8C564B', '#E377C2', '#7F7F7F', '#BCBD22',
]

# Compact 6-stop scientific colormaps (interpolated smoothly to 256 LUT entries)
COLORMAP_STOPS = {
    'viridis': [
        (0.00, (68, 1, 84)), (0.25, (59, 82, 139)), (0.50, (33, 145, 140)),
        (0.75, (94, 201, 98)), (1.00, (253, 231, 37)),
    ],
    'rdbu': [
        (0.00, (178, 24, 43)), (0.25, (239, 138, 98)), (0.50, (247, 247, 247)),
        (0.75, (103, 169, 207)), (1.00, (33, 102, 172)),
    ],
    'plasma': [
        (0.00, (13, 8, 135)), (0.25, (126, 3, 168)), (0.50, (204, 71, 120)),
        (0.75, (248, 149, 64)), (1.00, (240, 249, 33)),
    ],
    'greys': [
        (0.00, (245, 245, 245)), (0.50, (135, 135, 135)), (1.00, (20, 20, 20)),
    ],
}


def _build_lut(name: str) -> list[tuple[int, int, int]]:
    key = (name or 'viridis').lower()
    if 'rdbu' in key or 'rdylbu' in key or 'bwr' in key:
        stops = COLORMAP_STOPS['rdbu']
    elif 'plasma' in key or 'inferno' in key:
        stops = COLORMAP_STOPS['plasma']
    elif 'grey' in key or 'gray' in key:
        stops = COLORMAP_STOPS['greys']
    else:
        stops = COLORMAP_STOPS['viridis']
    lut = []
    for idx in range(256):
        t = idx / 255.0
        for s_idx in range(len(stops) - 1):
            t0, c0 = stops[s_idx]
            t1, c1 = stops[s_idx + 1]
            if t0 <= t <= t1:
                f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
                lut.append((
                    int(round(c0[0] + f * (c1[0] - c0[0]))),
                    int(round(c0[1] + f * (c1[1] - c0[1]))),
                    int(round(c0[2] + f * (c1[2] - c0[2]))),
                ))
                break
        else:
            lut.append(stops[-1][1])
    return lut


_LUT_CACHE: dict[str, list[tuple[int, int, int]]] = {}


def _colormap_lut(name: str) -> list[tuple[int, int, int]]:
    key = (name or 'viridis').lower()
    if key not in _LUT_CACHE:
        _LUT_CACHE[key] = _build_lut(key)
    return _LUT_CACHE[key]


def _parse_rgb(spec) -> tuple[int, int, int] | None:
    """Parse '#rrggbb', '#rgb', 'rgb(r, g, b)', 'rgba(r, g, b, a)' or a Qt colour name strictly; None if invalid."""
    if not isinstance(spec, str):
        return None
    s = spec.strip()
    if not s:
        return None
    low = s.lower()
    if low.startswith('rgb(') and s.endswith(')'):
        parts = [p.strip() for p in s[4:-1].split(',')]
        if len(parts) != 3:
            return None
        nums = [_to_float(p) for p in parts]
        if any(v is None or v < 0.0 or v > 255.0 for v in nums):
            return None
        return (int(round(nums[0])), int(round(nums[1])), int(round(nums[2])))
    if low.startswith('rgba(') and s.endswith(')'):
        parts = [p.strip() for p in s[5:-1].split(',')]
        if len(parts) != 4:
            return None
        nums = [_to_float(p) for p in parts]
        if any(v is None for v in nums):
            return None
        if any(v < 0.0 or v > 255.0 for v in nums[:3]) or nums[3] < 0.0 or nums[3] > 1.0:
            return None
        return (int(round(nums[0])), int(round(nums[1])), int(round(nums[2])))
    if s.startswith('#') and len(s) not in (4, 7):
        return None
    c = QColor(s)
    if not c.isValid():
        return None
    return (c.red(), c.green(), c.blue())


def _static_hover_text(tr: dict) -> str:
    """The fixed words of a trace's plotly hovertemplate (the parts with no %{...} field), e.g. Core's "left out by
    the cell filter"; '' when it has none."""
    t = tr.get('hovertemplate')
    if not isinstance(t, str):
        return ''
    t = re.sub(r'<extra>.*?</extra>', '', t)
    return ' · '.join(p.strip() for p in t.split('<br>') if p.strip() and '%{' not in p)


def _parse_colorscale_stops(spec) -> list[tuple[float, tuple[int, int, int]]] | None:
    """Parse a plotly list colour scale [[pos, colour], ...] with positions in 0..1 in non-decreasing order."""
    if not isinstance(spec, (list, tuple)) or len(spec) < 2:
        return None
    stops: list[tuple[float, tuple[int, int, int]]] = []
    prev = -1.0
    for entry in spec:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            return None
        pos = _to_float(entry[0])
        if pos is None or pos < 0.0 or pos > 1.0 or pos < prev:
            return None
        rgb = _parse_rgb(entry[1])
        if rgb is None:
            return None
        stops.append((pos, rgb))
        prev = pos
    return stops


def _sample_stops(stops: list[tuple[float, tuple[int, int, int]]], t: float) -> tuple[int, int, int]:
    """Map t in 0..1 through ordered colour stops: linear between distinct positions, hard step at shared positions."""
    t = max(0.0, min(1.0, t))
    if t <= stops[0][0]:
        return stops[0][1]
    if t >= stops[-1][0]:
        return stops[-1][1]
    for idx in range(len(stops) - 1):
        t0, c0 = stops[idx]
        t1, c1 = stops[idx + 1]
        if t1 > t0 and t0 <= t <= t1:
            f = (t - t0) / (t1 - t0)
            return (
                int(round(c0[0] + f * (c1[0] - c0[0]))),
                int(round(c0[1] + f * (c1[1] - c0[1]))),
                int(round(c0[2] + f * (c1[2] - c0[2]))),
            )
    return stops[-1][1]


def _resolve_colorscale(
    spec,
) -> tuple[list[tuple[int, int, int]] | None, list[tuple[float, tuple[int, int, int]]] | None]:
    """Return (lut, None) for a named/default scale, or (None, stops) for a valid list scale."""
    if isinstance(spec, str):
        return _colormap_lut(spec), None
    stops = _parse_colorscale_stops(spec)
    if stops is not None:
        return None, stops
    return _colormap_lut('Viridis'), None


FLAT_3D = ('mesh3d', 'scatter3d')


def _unsupported_3d(figure: dict) -> str | None:
    """#208 D2: a figure with 3D traces is drawn only as Core's top-down map (an orthographic camera looking straight
    down); anything else is refused, never projected."""
    traces = [t for t in figure.get('data') or [] if isinstance(t, dict)]
    kinds = {(t.get('type') or '').lower() for t in traces}
    if not kinds & {'mesh3d', 'scatter3d', 'surface', 'volume', 'isosurface', 'cone', 'streamtube'}:
        return None
    if kinds - set(FLAT_3D):                    # another 3D kind, or 3D mixed with 2D: not Core's map
        return 'a 3D view Studio does not draw'
    cam = ((figure.get('layout') or {}).get('scene') or {}).get('camera') or {}
    eye = cam.get('eye') or {}
    proj = (cam.get('projection') or {}).get('type')
    ex, ey, ez = (_to_float(eye.get(k)) for k in ('x', 'y', 'z'))
    if proj != 'orthographic' or ex != 0 or ey != 0 or not (ez and ez > 0):
        return 'a 3D view Studio does not draw'
    return None


def _mesh_triangles(tr: dict) -> list[tuple[tuple[float, float], ...]]:
    """A mesh3d's triangles in x, y (i, j, k index its vertices); a triangle with a missing vertex is left out."""
    xs = [_to_float(v) for v in tr.get('x') or []]
    ys = [_to_float(v) for v in tr.get('y') or []]
    out = []
    for a, b, c in zip(tr.get('i') or [], tr.get('j') or [], tr.get('k') or []):
        try:
            pts = tuple((xs[int(n)], ys[int(n)]) for n in (a, b, c))
        except (IndexError, TypeError, ValueError):
            continue
        if all(x is not None and y is not None for x, y in pts):
            out.append(pts)
    return out


def _point_in_triangle(p, a, b, c) -> bool:
    def side(u, v, w):
        return (u[0] - w[0]) * (v[1] - w[1]) - (v[0] - w[0]) * (u[1] - w[1])
    d1, d2, d3 = side(p, a, b), side(p, b, c), side(p, c, a)
    neg, pos = d1 < 0 or d2 < 0 or d3 < 0, d1 > 0 or d2 > 0 or d3 > 0
    return not (neg and pos)


def _segment_distance(p: QPointF, a: QPointF, b: QPointF) -> float:
    """Pixels from p to the segment a-b."""
    dx, dy = b.x() - a.x(), b.y() - a.y()
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / n))
    return math.hypot(p.x() - (a.x() + t * dx), p.y() - (a.y() + t * dy))


def _evenly_spaced(vals: list[float]) -> bool:
    """Centres a single image can stand for: one step between all of them (to a part in a million)."""
    if len(vals) < 3:
        return True
    step = vals[1] - vals[0]
    tol = 1e-6 * max(abs(step), max(abs(v) for v in vals), 1e-12)
    return all(abs((b - a) - step) <= tol for a, b in zip(vals, vals[1:]))


def _cell_edges(vals: list[float]) -> list[float]:
    """The edges of cells centred on vals: midpoints between neighbours, half a step beyond the ends (#202 D1)."""
    if len(vals) == 1:
        return [vals[0] - 0.5, vals[0] + 0.5]
    mids = [(a + b) / 2.0 for a, b in zip(vals, vals[1:])]
    return [vals[0] - (mids[0] - vals[0])] + mids + [vals[-1] + (vals[-1] - mids[-1])]


def _to_float(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


_ISO_DATE_RE = re.compile(
    r'^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$'
)


def _parse_iso_date(val) -> float | None:
    """Parse an ISO 8601 date/datetime string into continuous days since 0001-01-01; None if not an ISO date."""
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not _ISO_DATE_RE.match(s):
        return None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    frac = (dt.hour * 3600 + dt.minute * 60 + dt.second + dt.microsecond / 1_000_000.0) / 86400.0
    return float(dt.toordinal()) + frac


def _axis_val(val, is_date: bool) -> float | None:
    if is_date:
        d = _parse_iso_date(val)
        if d is not None:
            return d
    return _to_float(val)


def _format_date_day(day: float, span_days: float = 30.0) -> str:
    if not math.isfinite(day):
        return ''
    clamped = max(1.0, min(3652059.0, day))
    if span_days < 2.0:
        ord_day = int(math.floor(clamped))
        sec = int(round((clamped - ord_day) * 86400.0))
        if sec >= 86400:
            ord_day = min(3652059, ord_day + 1)
            sec = 0
        h, rem = divmod(sec, 3600)
        m = rem // 60
        return f'{date.fromordinal(ord_day).isoformat()} {h:02d}:{m:02d}'
    return date.fromordinal(max(1, min(3652059, int(round(clamped))))).isoformat()


def _date_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return []
    if lo == hi:
        return [lo]
    if lo > hi:
        lo, hi = hi, lo
    span = hi - lo
    d_lo = date.fromordinal(max(1, min(3652059, int(math.floor(lo)))))
    d_hi = date.fromordinal(max(1, min(3652059, int(math.ceil(hi)))))
    if span >= 730.0:
        span_years = span / 365.25
        step_y = 1
        for cand in (1, 2, 5, 10, 20, 50):
            if span_years / cand <= max(count, 1) + 1:
                step_y = cand
                break
        y = ((d_lo.year + step_y - 1) // step_y) * step_y
        ticks: list[float] = []
        while y <= d_hi.year and len(ticks) < 20:
            if 1 <= y <= 9999:
                v = float(date(y, 1, 1).toordinal())
                if lo <= v <= hi:
                    ticks.append(v)
            y += step_y
        if ticks:
            return ticks
    if span >= 90.0:
        span_months = span / 30.4375
        step_m = 1
        for cand in (1, 2, 3, 6, 12):
            if span_months / cand <= max(count, 1) + 1:
                step_m = cand
                break
        ym = d_lo.year * 12 + (d_lo.month - 1)
        ym_end = d_hi.year * 12 + (d_hi.month - 1)
        ticks = []
        while ym <= ym_end and len(ticks) < 20:
            yr, mo0 = divmod(ym, 12)
            if 1 <= yr <= 9999:
                v = float(date(yr, mo0 + 1, 1).toordinal())
                if lo <= v <= hi:
                    ticks.append(v)
            ym += step_m
        if ticks:
            return ticks
    return _nice_ticks(lo, hi, count)


# plotly's typed arrays (plotly 6 writes figure arrays as {"dtype", "bdata", "shape"}): its dtype -> array typecode,
# little-endian as plotly writes them
_TYPED = {'i1': 'b', 'u1': 'B', 'i2': 'h', 'u2': 'H', 'i4': 'i', 'u4': 'I', 'f4': 'f', 'f8': 'd'}


class TypedArrayError(ValueError):
    """A plotly typed array Studio cannot read: shown as such, never guessed."""


def decode_typed_array(obj: dict) -> list:
    """A plotly typed array as plain (nested) lists: base64 'bdata' of 'dtype' values, reshaped by 'shape'."""
    import base64
    import sys
    from array import array
    code = _TYPED.get(str(obj.get('dtype')))
    if code is None or array(code).itemsize != int(str(obj.get('dtype'))[1:]):
        raise TypedArrayError(f"unsupported typed array dtype {obj.get('dtype')!r}")
    try:
        raw = base64.b64decode(obj['bdata'], validate=True)
    except (KeyError, TypeError, ValueError) as exc:
        raise TypedArrayError(f'typed array bdata is not base64: {exc}') from None
    values = array(code)
    if len(raw) % values.itemsize:
        raise TypedArrayError(f"typed array of {len(raw)} bytes is not a whole number of {obj['dtype']} values")
    values.frombytes(raw)
    if sys.byteorder != 'little':
        values.byteswap()
    flat = values.tolist()
    shape = obj.get('shape')
    if shape is None:
        return flat
    try:
        dims = [int(d) for d in (shape.split(',') if isinstance(shape, str) else shape)]
    except (TypeError, ValueError):
        raise TypedArrayError(f'typed array shape {shape!r} is not a list of sizes') from None
    if math.prod(dims) != len(flat):
        raise TypedArrayError(f'typed array shape {dims} does not hold its {len(flat)} values')
    for d in reversed(dims[1:]):
        flat = [flat[n:n + d] for n in range(0, len(flat), d)]
    return flat


def decode_figure(obj):
    """A plotly figure with every typed array replaced by its plain values; anything else unchanged."""
    if isinstance(obj, dict):
        if 'bdata' in obj and 'dtype' in obj:
            return decode_typed_array(obj)
        return {k: decode_figure(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [decode_figure(v) for v in obj]
    return obj


def _parse_color(spec, fallback: str) -> QColor:
    if isinstance(spec, str) and spec.strip():
        s = spec.strip()
        if s.startswith('rgba(') and s.endswith(')'):
            parts = [p.strip() for p in s[5:-1].split(',')]
            if len(parts) == 4:
                try:
                    return QColor(int(float(parts[0])), int(float(parts[1])),
                                  int(float(parts[2])), int(round(float(parts[3]) * 255)))
                except ValueError:
                    pass
        if s.startswith('rgb(') and s.endswith(')'):
            parts = [p.strip() for p in s[4:-1].split(',')]
            if len(parts) == 3:
                try:
                    return QColor(int(float(parts[0])), int(float(parts[1])), int(float(parts[2])))
                except ValueError:
                    pass
        c = QColor(s)
        if c.isValid():
            return c
    return QColor(fallback)


def _axis_key(ref: str | None, prefix: str) -> str:
    if not ref or ref == prefix:
        return f'{prefix}axis'
    suffix = ref[1:] if ref.startswith(prefix) else ref
    return f'{prefix}axis' if suffix in ('', '1') else f'{prefix}axis{suffix}'


def _nice_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return []
    if lo == hi:
        return [lo]
    if lo > hi:
        lo, hi = hi, lo
    span = hi - lo
    raw_step = span / max(count, 1)
    exp = math.floor(math.log10(raw_step)) if raw_step > 0 else 0
    frac = raw_step / (10 ** exp)
    if frac <= 1.5:
        nice = 1.0
    elif frac <= 3.0:
        nice = 2.0
    elif frac <= 7.0:
        nice = 5.0
    else:
        nice = 10.0
    step = nice * (10 ** exp)
    start = math.ceil(lo / step) * step
    ticks = []
    cur = start
    guard = 0
    while cur <= hi + step * 1e-6 and guard < 20:
        ticks.append(0.0 if abs(cur) < step * 1e-9 else cur)
        cur += step
        guard += 1
    return ticks


def _fmt_num(val: float) -> str:
    if val == 0:
        return '0'
    av = abs(val)
    if av >= 1e5 or av < 1e-3:
        return f'{val:.2e}'
    if av >= 100:
        return f'{val:.0f}'
    if av >= 1:
        return f'{val:.2f}'.rstrip('0').rstrip('.')
    return f'{val:.3f}'.rstrip('0').rstrip('.')


def _tick_labels(ticks: list[float]) -> list[str]:
    """Keep existing formatting unless it rounds distinct linear ticks to the same label."""
    labels = [_fmt_num(v) for v in ticks]
    distinct = len(set(ticks))
    if len(set(labels)) == distinct:
        return labels
    for digits in range(4, 18):
        labels = [format(v, f'.{digits}g') for v in ticks]
        if len(set(labels)) == distinct:
            break
    return labels


def _parse_explicit_ticks(cfg: dict, *, is_date: bool = False) -> list[tuple[float, str]] | None:
    """Parse plotly tickvals (and matching-length ticktext) into (value, label) pairs; None if absent/invalid."""
    if not isinstance(cfg, dict):
        return None
    raw_vals = cfg.get('tickvals')
    if not isinstance(raw_vals, (list, tuple)) or not raw_vals:
        return None
    raw_text = cfg.get('ticktext')
    if isinstance(raw_text, (list, tuple)) and len(raw_text) == len(raw_vals):
        pairs: list[tuple[float, str]] = []
        for v, txt in zip(raw_vals, raw_text):
            fv = _axis_val(v, is_date)
            if fv is not None:
                pairs.append((fv, '' if txt is None else str(txt)))
        return pairs or None
    vals = [fv for v in raw_vals if (fv := _axis_val(v, is_date)) is not None]
    if not vals:
        return None
    if is_date:
        span = max(vals) - min(vals) if len(vals) > 1 else 30.0
        return [(v, _format_date_day(v, span)) for v in vals]
    return list(zip(vals, _tick_labels(vals)))


@dataclass
class _Colorbar:
    lut: list[tuple[int, int, int]] | None
    stops: list[tuple[float, tuple[int, int, int]]] | None
    zmin: float
    zmax: float
    title: str
    ticks: list[tuple[float, str]] | None = None


@dataclass
class _Subplot:
    x_key: str
    y_key: str
    x_domain: tuple[float, float]
    y_domain: tuple[float, float]
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    x_rev: bool
    y_rev: bool
    x_log: bool
    y_log: bool
    x_title: str
    y_title: str
    x_categories: list[str]
    y_categories: list[str]
    traces: list[tuple[int, dict]]   # (curveNumber, trace)
    rect: QRectF = field(default_factory=QRectF)
    x_ticks: list[tuple[float, str]] | None = None
    y_ticks: list[tuple[float, str]] | None = None
    x_date: bool = False
    y_date: bool = False
    equal: bool = False              # #208 D3: one data unit is as long on x as on y (plotly's aspectmode "data")


class NativePlotCanvas(QWidget):
    """Native Qt interactive 2D scientific plot widget rendering ARSNT Core figure JSON."""

    point_clicked = Signal(str, dict)   # role, point dict for Core /api/locate
    hover_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self._theme = 'light'
        self._figure: dict | None = None
        self._title = ''
        self._subplots: list[_Subplot] = []
        self._base_ranges: list[tuple[float, float, float, float]] = []
        self._colorbar: _Colorbar | None = None
        self._panning_idx: int | None = None
        self._pan_start: QPointF | None = None
        self._pan_orig: tuple[float, float, float, float] | None = None
        self._empty_text = 'No plot loaded.'
        self._busy_text = ''              # #214 D3: shown over the last picture while Core answers

    def set_theme(self, theme: str):
        self._theme = 'dark' if theme == 'dark' else 'light'
        self.update()

    def clear(self, message: str = 'No plot loaded.'):
        self._figure = None
        self._title = ''
        self._subplots = []
        self._base_ranges = []
        self._colorbar = None
        self._empty_text = message
        self.hover_changed.emit('')
        self.update()

    def set_figure(self, figure: dict | None):
        if not figure or not isinstance(figure, dict):
            self.clear('No figure returned by ARSNT Core.')
            return
        try:
            figure = decode_figure(figure)      # Core's typed arrays (plotly 6) as plain values (M0D.1)
        except TypedArrayError as exc:
            self.clear(f'ARSNT Core sent a figure Studio cannot read: {exc}')
            return
        refused = _unsupported_3d(figure)
        if refused:
            self.clear(f'ARSNT Core sent {refused}: not drawn.')
            return
        self._figure = figure
        layout = figure.get('layout') or {}
        title = layout.get('title')
        self._title = title.get('text', '') if isinstance(title, dict) else str(title or '')
        self._build_subplots(figure)
        self.update()

    def view_ranges(self) -> list:
        """The zoom and pan of each subplot, to restore after the same figure is drawn again (#32)."""
        return [(sp.x_min, sp.x_max, sp.y_min, sp.y_max) for sp in self._subplots]

    def restore_ranges(self, ranges: list) -> bool:
        if not ranges or len(ranges) != len(self._subplots):
            return False
        for sp, (x0, x1, y0, y1) in zip(self._subplots, ranges):
            sp.x_min, sp.x_max, sp.y_min, sp.y_max = x0, x1, y0, y1
        self.update()
        return True

    def reset_view(self):
        for sp, base in zip(self._subplots, self._base_ranges):
            sp.x_min, sp.x_max, sp.y_min, sp.y_max = base
        self.update()

    def _build_subplots(self, figure: dict):
        traces = figure.get('data') or []
        layout = figure.get('layout') or {}
        groups: dict[tuple[str, str], list[tuple[int, dict]]] = {}
        self._colorbar = None

        for idx, tr in enumerate(traces):
            if not isinstance(tr, dict):
                continue
            if (tr.get('type') or '').lower() in FLAT_3D:      # #208: Core's top-down scene, drawn flat
                xk = yk = 'scene'
            else:
                xk = _axis_key(tr.get('xaxis'), 'x')
                yk = _axis_key(tr.get('yaxis'), 'y')
            groups.setdefault((xk, yk), []).append((idx, tr))

        subplots: list[_Subplot] = []
        base_ranges: list[tuple[float, float, float, float]] = []

        for (xk, yk), grp in groups.items():
            scene = (layout.get('scene') or {}) if xk == 'scene' else None
            x_cfg = (scene.get('xaxis') or {}) if scene is not None else (layout.get(xk) or {})
            y_cfg = (scene.get('yaxis') or {}) if scene is not None else (layout.get(yk) or {})
            x_dom = tuple(x_cfg.get('domain') or (0.0, 1.0))
            y_dom = tuple(y_cfg.get('domain') or (0.0, 1.0))
            x_log = x_cfg.get('type') == 'log'
            y_log = y_cfg.get('type') == 'log'
            x_rev = x_cfg.get('autorange') == 'reversed'
            y_rev = y_cfg.get('autorange') == 'reversed'

            x_cats: list[str] = list(x_cfg.get("category_labels") or [])
            y_cats: list[str] = list(y_cfg.get("category_labels") or [])
            x_date = x_cfg.get('type') == 'date'
            y_date = y_cfg.get('type') == 'date'
            if not x_date and not x_cats and x_cfg.get('type') not in ('category', 'log'):
                saw_x_date = False
                bad_x_str = False
                for _, tr in grp:
                    tt = (tr.get('type') or 'scatter').lower()
                    if tt in ('heatmap', 'histogram', 'box'):
                        continue
                    for v in (tr.get('x') or []):
                        if isinstance(v, str) and _to_float(v) is None:
                            if _parse_iso_date(v) is not None:
                                saw_x_date = True
                            else:
                                bad_x_str = True
                                break
                    if bad_x_str:
                        break
                x_date = saw_x_date and not bad_x_str
            if not y_date and not y_cats and y_cfg.get('type') not in ('category', 'log'):
                saw_y_date = False
                bad_y_str = False
                for _, tr in grp:
                    tt = (tr.get('type') or 'scatter').lower()
                    if tt in ('heatmap', 'histogram', 'box'):
                        continue
                    for v in (tr.get('y') or []):
                        if isinstance(v, str) and _to_float(v) is None:
                            if _parse_iso_date(v) is not None:
                                saw_y_date = True
                            else:
                                bad_y_str = True
                                break
                    if bad_y_str:
                        break
                y_date = saw_y_date and not bad_y_str
            xs_all: list[float] = []
            ys_all: list[float] = []

            for _, tr in grp:
                ttype = (tr.get('type') or 'scatter').lower()
                if ttype == 'heatmap':
                    z = tr.get('z') or []
                    rows = len(z)
                    cols = max((len(r) for r in z if isinstance(r, (list, tuple))), default=0)
                    tx = tr.get('x') or list(range(1, cols + 1))
                    ty = tr.get('y') or list(range(1, rows + 1))
                    xs_all.extend(f for f in (_to_float(v) for v in tx) if f is not None)
                    ys_all.extend(f for f in (_to_float(v) for v in ty) if f is not None)
                    zvals = [f for r in z if isinstance(r, (list, tuple)) for v in r if (f := _to_float(v)) is not None]
                    zmin = _to_float(tr.get('zmin'))
                    zmax = _to_float(tr.get('zmax'))
                    ranged = zvals or (zmin is not None and zmax is not None)     # a set range with no cell drawn
                    if ranged and self._colorbar is None and tr.get('showscale') is not False:   # #171: a trace
                        # without a scale (Core's left-out cells) never sets the colour bar
                        lut, stops = _resolve_colorscale(tr.get('colorscale'))
                        cb = tr.get('colorbar') if isinstance(tr.get('colorbar'), dict) else {}
                        cb_title = cb.get('title')
                        if isinstance(cb_title, dict):
                            cb_title = cb_title.get('text', '')
                        self._colorbar = _Colorbar(
                            lut=lut,
                            stops=stops,
                            zmin=zmin if zmin is not None else min(zvals),
                            zmax=zmax if zmax is not None else max(zvals),
                            title=str(cb_title or ''),
                            ticks=_parse_explicit_ticks(cb),
                        )
                elif ttype == 'mesh3d':                       # #208 D2: Core's cells, flat in x, y
                    xs_all.extend(f for v in (tr.get('x') or []) if (f := _to_float(v)) is not None)
                    ys_all.extend(f for v in (tr.get('y') or []) if (f := _to_float(v)) is not None)
                    ivals = [f for v in (tr.get('intensity') or []) if (f := _to_float(v)) is not None]
                    cmin, cmax = _to_float(tr.get('cmin')), _to_float(tr.get('cmax'))
                    if (ivals or (cmin is not None and cmax is not None)) and self._colorbar is None \
                            and tr.get('showscale') is not False:
                        lut, stops = _resolve_colorscale(tr.get('colorscale'))
                        cb = tr.get('colorbar') if isinstance(tr.get('colorbar'), dict) else {}
                        cb_title = cb.get('title')
                        if isinstance(cb_title, dict):
                            cb_title = cb_title.get('text', '')
                        self._colorbar = _Colorbar(
                            lut=lut, stops=stops,
                            zmin=cmin if cmin is not None else min(ivals),
                            zmax=cmax if cmax is not None else max(ivals),
                            title=str(cb_title or ''), ticks=_parse_explicit_ticks(cb))
                elif ttype == 'histogram':
                    vals = [f for v in (tr.get('x') or []) if (f := _to_float(v)) is not None]
                    if vals:
                        lo, hi = min(vals), max(vals)
                        xs_all.extend([lo, hi])
                        bins = self._histogram_bins(vals)
                        ys_all.extend([0.0, float(max((c for _, _, c in bins), default=1))])
                elif ttype == 'box':
                    raw_x = tr.get('x')
                    raw_y = tr.get('y') or []
                    yvals = [f for v in raw_y if (f := _to_float(v)) is not None]
                    ys_all.extend(yvals)
                    label = str(tr.get('name') or (raw_x[0] if isinstance(raw_x, list) and raw_x else 'Series'))
                    if label not in x_cats:
                        x_cats.append(label)
                    xs_all.append(float(x_cats.index(label)))
                elif ttype == 'bar' and self._bar_rects(tr) is not None:
                    # Core's own bins (M0D.4): bars span x +- width/2, from 0 to y
                    for x0, x1, h in self._bar_rects(tr):
                        xs_all.extend([x0, x1])
                        ys_all.extend([0.0, h])
                else:
                    # scatter (and a bar trace this canvas can't draw as bars)
                    raw_x = tr.get('x') or []
                    raw_y = tr.get('y') or []
                    for v in raw_x:
                        f = _axis_val(v, x_date)
                        if f is not None:
                            xs_all.append(f)
                        elif isinstance(v, str) and not x_date:
                            if v not in x_cats:
                                x_cats.append(v)
                            xs_all.append(float(x_cats.index(v)))
                    for v in raw_y:
                        f = _axis_val(v, y_date)
                        if f is not None:
                            ys_all.append(f)
                        elif isinstance(v, str) and not y_date:
                            if v not in y_cats:
                                y_cats.append(v)
                            ys_all.append(float(y_cats.index(v)))

            x_min, x_max = self._compute_bounds(xs_all, x_cfg.get('range'), x_log, x_date)
            y_min, y_max = self._compute_bounds(ys_all, y_cfg.get('range'), y_log, y_date)
            if x_cfg.get('range') and len(x_cfg['range']) == 2:
                r0, r1 = _axis_val(x_cfg['range'][0], x_date), _axis_val(x_cfg['range'][1], x_date)
                if r0 is not None and r1 is not None and r0 > r1:
                    x_rev = True
            if y_cfg.get('range') and len(y_cfg['range']) == 2:
                r0, r1 = _axis_val(y_cfg['range'][0], y_date), _axis_val(y_cfg['range'][1], y_date)
                if r0 is not None and r1 is not None and r0 > r1:
                    y_rev = True

            x_title = x_cfg.get('title')
            y_title = y_cfg.get('title')
            x_ticks = None if (x_cats or x_cfg.get('type') == 'category') else _parse_explicit_ticks(x_cfg, is_date=x_date)
            y_ticks = None if (y_cats or y_cfg.get('type') == 'category') else _parse_explicit_ticks(y_cfg, is_date=y_date)
            sp = _Subplot(
                x_key=xk, y_key=yk,
                x_domain=(float(x_dom[0]), float(x_dom[1])),
                y_domain=(float(y_dom[0]), float(y_dom[1])),
                x_min=x_min, x_max=x_max, y_min=y_min, y_max=y_max,
                x_rev=x_rev, y_rev=y_rev, x_log=x_log, y_log=y_log,
                x_title=x_title.get('text', '') if isinstance(x_title, dict) else str(x_title or ''),
                y_title=y_title.get('text', '') if isinstance(y_title, dict) else str(y_title or ''),
                x_categories=x_cats, y_categories=y_cats,
                traces=grp,
                x_ticks=x_ticks, y_ticks=y_ticks,
                x_date=x_date, y_date=y_date,
                equal=scene is not None and scene.get('aspectmode') == 'data',
            )
            subplots.append(sp)
            base_ranges.append((x_min, x_max, y_min, y_max))

        self._subplots = subplots
        self._base_ranges = base_ranges

    @staticmethod
    def _compute_bounds(vals: list[float], explicit_range, is_log: bool, is_date: bool = False) -> tuple[float, float]:
        if explicit_range and len(explicit_range) == 2:
            r0, r1 = _axis_val(explicit_range[0], is_date), _axis_val(explicit_range[1], is_date)
            if r0 is not None and r1 is not None and r0 != r1:
                lo, hi = (r0, r1) if r0 < r1 else (r1, r0)
                if is_log:
                    lo = max(lo, 1e-12)
                    hi = max(hi, lo * 10.0)
                return lo, hi
        if is_log:
            vals = [v for v in vals if v > 0]
        if not vals:
            return (0.1, 10.0) if is_log else (0.0, 1.0)
        lo, hi = min(vals), max(vals)
        if lo == hi:
            pad = abs(lo) * 0.1 if lo != 0 else 1.0
            lo, hi = lo - pad, hi + pad
        else:
            pad = (hi - lo) * 0.04
            lo, hi = lo - pad, hi + pad
        if is_log:
            lo = max(lo, min(vals) * 0.8, 1e-12)
        return lo, hi

    @staticmethod
    def _bar_rects(tr: dict) -> list[tuple[float, float, float]] | None:
        """A vertical bar trace with numeric x, y and width (one per bar or one for all) as (x0, x1, height); None
        when it isn't one, and the trace is drawn as points instead. No binning: the bars are the trace's own."""
        if str(tr.get('orientation') or 'v') != 'v':
            return None
        xs = [_to_float(v) for v in tr.get('x') or []]
        ys = [_to_float(v) for v in tr.get('y') or []]
        w = tr.get('width')
        ws = [_to_float(v) for v in w] if isinstance(w, (list, tuple)) else [_to_float(w)] * len(xs)
        if not xs or len(ys) != len(xs) or len(ws) != len(xs) or any(v is None for v in xs + ys + ws):
            return None
        return [(x - wd / 2.0, x + wd / 2.0, y) for x, y, wd in zip(xs, ys, ws)]

    @staticmethod
    def _histogram_bins(vals: list[float], nbins: int = 24) -> list[tuple[float, float, int]]:
        if not vals:
            return []
        lo, hi = min(vals), max(vals)
        if lo == hi:
            return [(lo - 0.5, hi + 0.5, len(vals))]
        width = (hi - lo) / nbins
        counts = [0] * nbins
        for v in vals:
            idx = min(nbins - 1, max(0, int((v - lo) / width)))
            counts[idx] += 1
        return [(lo + i * width, lo + (i + 1) * width, counts[i]) for i in range(nbins)]

    def _data_to_px(self, sp: _Subplot, x: float, y: float) -> QPointF:
        if sp.x_log:
            lx0, lx1 = math.log10(max(sp.x_min, 1e-12)), math.log10(max(sp.x_max, 1e-11))
            fx = (math.log10(max(x, 1e-12)) - lx0) / (lx1 - lx0) if lx1 > lx0 else 0.5
        else:
            fx = (x - sp.x_min) / (sp.x_max - sp.x_min) if sp.x_max > sp.x_min else 0.5
        if sp.x_rev:
            fx = 1.0 - fx

        if sp.y_log:
            ly0, ly1 = math.log10(max(sp.y_min, 1e-12)), math.log10(max(sp.y_max, 1e-11))
            fy = (math.log10(max(y, 1e-12)) - ly0) / (ly1 - ly0) if ly1 > ly0 else 0.5
        else:
            fy = (y - sp.y_min) / (sp.y_max - sp.y_min) if sp.y_max > sp.y_min else 0.5
        if sp.y_rev:
            fy = 1.0 - fy

        px = sp.rect.left() + fx * sp.rect.width()
        py = sp.rect.bottom() - fy * sp.rect.height()
        return QPointF(px, py)

    def _px_to_data(self, sp: _Subplot, pos: QPointF) -> tuple[float, float]:
        fx = (pos.x() - sp.rect.left()) / sp.rect.width() if sp.rect.width() > 0 else 0.0
        fy = (sp.rect.bottom() - pos.y()) / sp.rect.height() if sp.rect.height() > 0 else 0.0
        if sp.x_rev:
            fx = 1.0 - fx
        if sp.y_rev:
            fy = 1.0 - fy
        if sp.x_log:
            lx0, lx1 = math.log10(max(sp.x_min, 1e-12)), math.log10(max(sp.x_max, 1e-11))
            x = 10 ** (lx0 + fx * (lx1 - lx0))
        else:
            x = sp.x_min + fx * (sp.x_max - sp.x_min)
        if sp.y_log:
            ly0, ly1 = math.log10(max(sp.y_min, 1e-12)), math.log10(max(sp.y_max, 1e-11))
            y = 10 ** (ly0 + fy * (ly1 - ly0))
        else:
            y = sp.y_min + fy * (sp.y_max - sp.y_min)
        return x, y

    def _layout_rects(self):
        left = 68.0
        right = 88.0 if self._colorbar is not None else 24.0
        top = 34.0 if self._title else 16.0
        bottom = 46.0
        avail_w = max(80.0, self.width() - left - right)
        avail_h = max(80.0, self.height() - top - bottom)

        for sp in self._subplots:
            x0, x1 = sp.x_domain
            y0, y1 = sp.y_domain
            # Pad inner gaps slightly when multiple domains share the canvas
            px0 = left + x0 * avail_w + (26.0 if x0 > 0.02 else 0.0)
            px1 = left + x1 * avail_w - (12.0 if x1 < 0.98 else 0.0)
            py_top = top + (1.0 - y1) * avail_h + (16.0 if y1 < 0.98 else 0.0)
            py_bot = top + (1.0 - y0) * avail_h - (28.0 if y0 > 0.02 else 0.0)
            sp.rect = QRectF(px0, py_top, max(40.0, px1 - px0), max(40.0, py_bot - py_top))
            if sp.equal and sp.x_max > sp.x_min and sp.y_max > sp.y_min:   # #208 D3: same scale on x and y
                r = sp.rect
                per = max((sp.x_max - sp.x_min) / r.width(), (sp.y_max - sp.y_min) / r.height())
                w, h = (sp.x_max - sp.x_min) / per, (sp.y_max - sp.y_min) / per
                sp.rect = QRectF(r.left() + (r.width() - w) / 2.0, r.top() + (r.height() - h) / 2.0, w, h)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        dark = self._theme == 'dark'
        bg = QColor('#1E2228' if dark else '#FFFFFF')
        plot_bg = QColor('#252A32' if dark else '#FAFBFC')
        fg = QColor('#E5E9F0' if dark else '#1F2933')
        muted = QColor('#9AA5B1' if dark else '#616E7C')
        grid_color = QColor('#363D47' if dark else '#E4E7EB')
        border_color = QColor('#4B5563' if dark else '#CBD2D9')

        painter.fillRect(self.rect(), bg)

        if not self._subplots:
            painter.setPen(muted)
            painter.drawText(self.rect().adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap,
                             self._empty_text)
            self._paint_busy(painter, bg, fg)
            return

        self._layout_rects()

        # Figure title
        if self._title:
            title_font = QFont(self.font())
            title_font.setPointSize(max(10, title_font.pointSize() + 1))
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.setPen(fg)
            painter.drawText(QRectF(12, 6, self.width() - 24, 24), Qt.AlignCenter, self._title)

        axis_font = QFont(self.font())
        axis_font.setPointSize(max(8, axis_font.pointSize() - 1))
        painter.setFont(axis_font)
        fm = QFontMetricsF(axis_font)

        layout = (self._figure or {}).get('layout') or {}
        shapes = layout.get('shapes') or []
        annotations = layout.get('annotations') or []

        for sp in self._subplots:
            painter.fillRect(sp.rect, plot_bg)

            # Shapes with layer == 'below' render underneath grid and traces (Plotly convention).
            painter.save()
            painter.setClipRect(sp.rect)
            self._draw_shapes(painter, sp, shapes, layer='below')
            painter.restore()

            # Gridlines & ticks
            xtick_pairs = self._axis_ticks(sp, 'x')
            ytick_pairs = self._axis_ticks(sp, 'y')
            painter.setPen(QPen(grid_color, 1, Qt.SolidLine))
            for xv, _ in xtick_pairs:
                pt = self._data_to_px(sp, xv, sp.y_min)
                if sp.rect.left() - 1e-6 <= pt.x() <= sp.rect.right() + 1e-6:
                    painter.drawLine(QPointF(pt.x(), sp.rect.top()), QPointF(pt.x(), sp.rect.bottom()))
            for yv, _ in ytick_pairs:
                pt = self._data_to_px(sp, sp.x_min, yv)
                if sp.rect.top() - 1e-6 <= pt.y() <= sp.rect.bottom() + 1e-6:
                    painter.drawLine(QPointF(sp.rect.left(), pt.y()), QPointF(sp.rect.right(), pt.y()))

            # Clip to plot area for data traces, above-layer shapes, and annotations
            painter.save()
            painter.setClipRect(sp.rect)
            for idx, tr in sp.traces:
                self._draw_trace(painter, sp, idx, tr, fg)
            self._draw_shapes(painter, sp, shapes, layer='above')
            if annotations:
                self._draw_annotations(painter, sp, annotations, fg)
            painter.restore()

            # Plot border
            painter.setPen(QPen(border_color, 1))
            painter.drawRect(sp.rect)

            # Tick labels
            painter.setPen(muted)
            for xv, lbl in xtick_pairs:
                pt = self._data_to_px(sp, xv, sp.y_min)
                if sp.rect.left() - 2 <= pt.x() <= sp.rect.right() + 2:
                    w = fm.horizontalAdvance(lbl) + 6
                    painter.drawText(QRectF(pt.x() - w / 2, sp.rect.bottom() + 3, w, fm.height() + 2),
                                     Qt.AlignCenter, lbl)
            for yv, lbl in ytick_pairs:
                pt = self._data_to_px(sp, sp.x_min, yv)
                if sp.rect.top() - 2 <= pt.y() <= sp.rect.bottom() + 2:
                    painter.drawText(QRectF(4, pt.y() - fm.height() / 2, sp.rect.left() - 10, fm.height() + 2),
                                     Qt.AlignRight | Qt.AlignVCenter, lbl)

            # Axis titles
            painter.setPen(fg)
            if sp.x_title:
                painter.drawText(QRectF(sp.rect.left(), sp.rect.bottom() + fm.height() + 6,
                                        sp.rect.width(), fm.height() + 4),
                                 Qt.AlignCenter, sp.x_title)
            if sp.y_title:
                painter.save()
                painter.translate(14, sp.rect.center().y())
                painter.rotate(-90)
                painter.drawText(QRectF(-sp.rect.height() / 2, -10, sp.rect.height(), 20),
                                 Qt.AlignCenter, sp.y_title)
                painter.restore()

            # Compact legend for named non-heatmap traces
            self._draw_legend(painter, sp, fg, plot_bg, border_color)

        if self._colorbar is not None:
            self._draw_colorbar(painter, fg, muted, border_color)
        self._paint_busy(painter, bg, fg)

    def set_busy(self, text: str = ''):
        """#214 D3: grey the picture shown and say why ('' clears it). The picture itself is kept."""
        if text != self._busy_text:
            self._busy_text = text
            self.update()

    @property
    def busy_text(self) -> str:
        return self._busy_text

    def _paint_busy(self, painter: QPainter, bg: QColor, fg: QColor):
        if not self._busy_text:
            return
        veil = QColor(bg)
        veil.setAlpha(170)
        painter.fillRect(self.rect(), veil)
        painter.setPen(fg)
        painter.drawText(self.rect().adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self._busy_text)

    def _axis_ticks(self, sp: _Subplot, axis: str) -> list[tuple[float, str]]:
        """Return (data_value, label) ticks for an axis: explicit tickvals/ticktext when given, else existing rules."""
        layout = (self._figure or {}).get('layout') or {}
        if axis == 'x':
            lo, hi, is_log, is_date, explicit, cats, key = (
                sp.x_min, sp.x_max, sp.x_log, sp.x_date, sp.x_ticks, sp.x_categories, sp.x_key,
            )
        else:
            lo, hi, is_log, is_date, explicit, cats, key = (
                sp.y_min, sp.y_max, sp.y_log, sp.y_date, sp.y_ticks, sp.y_categories, sp.y_key,
            )
        if explicit is not None:
            return [(v, lbl) for v, lbl in explicit if lo <= v <= hi and (not is_log or v > 0)]
        cfg = layout.get(key) or {}
        if cfg.get('category_labels'):
            vals = [float(i) for i in range(len(cats)) if lo <= i <= hi]
            if axis == 'x':
                vals = vals[::max(1, math.ceil((hi - lo) / 8))]
        elif is_date:
            vals = _date_ticks(lo, hi, 5)
            span = abs(hi - lo)
            return [(v, _format_date_day(v, span)) for v in vals]
        else:
            vals = _nice_ticks(lo, hi, 5)
        return [
            (v, cats[round(v)] if cats and 0 <= round(v) < len(cats) else lbl)
            for v, lbl in zip(vals, _tick_labels(vals))
        ]

    def _draw_trace(self, painter: QPainter, sp: _Subplot, idx: int, tr: dict, fg: QColor):
        ttype = (tr.get('type') or 'scatter').lower()
        color = PALETTE[idx % len(PALETTE)]

        if ttype == 'heatmap':
            self._draw_heatmap(painter, sp, tr)
            return

        if ttype == 'mesh3d':
            self._draw_mesh(painter, sp, tr)
            return

        if ttype == 'histogram':
            vals = [f for v in (tr.get('x') or []) if (f := _to_float(v)) is not None]
            bins = self._histogram_bins(vals)
            fill = _parse_color((tr.get('marker') or {}).get('color'), color)
            fill.setAlpha(185)
            painter.setBrush(QBrush(fill))
            painter.setPen(QPen(fill.darker(120), 1))
            for x0, x1, count in bins:
                p0 = self._data_to_px(sp, x0, float(count))
                p1 = self._data_to_px(sp, x1, 0.0)
                painter.drawRect(QRectF(p0, p1).normalized())
            return

        if ttype == 'bar':
            rects = self._bar_rects(tr)
            if rects is not None:
                fill = _parse_color((tr.get('marker') or {}).get('color'), color)
                opacity = _to_float(tr.get('opacity'))
                fill.setAlpha(int(255 * opacity) if opacity is not None and 0 < opacity <= 1 else 185)
                painter.setBrush(QBrush(fill))
                painter.setPen(QPen(fill.darker(120), 1))
                for x0, x1, h in rects:
                    p0 = self._data_to_px(sp, x0, h)
                    p1 = self._data_to_px(sp, x1, 0.0)
                    painter.drawRect(QRectF(p0, p1).normalized())
                return

        if ttype == 'box':
            yvals = sorted(f for v in (tr.get('y') or []) if (f := _to_float(v)) is not None)
            if not yvals:
                return
            label = str(tr.get('name') or 'Series')
            cx = float(sp.x_categories.index(label)) if label in sp.x_categories else 0.0
            n = len(yvals)
            q1 = yvals[n // 4]
            med = yvals[n // 2]
            q3 = yvals[(3 * n) // 4]
            lo, hi = yvals[0], yvals[-1]
            c = _parse_color((tr.get('marker') or {}).get('color'), color)
            p_lo = self._data_to_px(sp, cx, lo)
            p_hi = self._data_to_px(sp, cx, hi)
            p_q1 = self._data_to_px(sp, cx, q1)
            p_q3 = self._data_to_px(sp, cx, q3)
            p_med = self._data_to_px(sp, cx, med)
            painter.setPen(QPen(c, 1.5))
            painter.drawLine(p_lo, p_hi)
            box_w = min(28.0, sp.rect.width() * 0.14)
            box_rect = QRectF(p_med.x() - box_w / 2, min(p_q1.y(), p_q3.y()),
                              box_w, max(2.0, abs(p_q3.y() - p_q1.y())))
            fill = QColor(c)
            fill.setAlpha(90)
            painter.setBrush(QBrush(fill))
            painter.drawRect(box_rect)
            painter.setPen(QPen(c.darker(130), 2.2))
            painter.drawLine(QPointF(box_rect.left(), p_med.y()), QPointF(box_rect.right(), p_med.y()))
            return

        # Scatter / line / markers / text
        raw_x = tr.get('x') or []
        raw_y = tr.get('y') or []
        texts = tr.get('text')
        mode = (tr.get('mode') or 'lines').lower()
        line_cfg = tr.get('line') or {}
        marker_cfg = tr.get('marker') or {}
        line_color = _parse_color(line_cfg.get('color') or marker_cfg.get('color'), color)
        line_width = float(line_cfg.get('width') or 1.8)
        dash = (line_cfg.get('dash') or 'solid').lower()
        pen_style = Qt.DashLine if 'dash' in dash else (Qt.DotLine if 'dot' in dash else Qt.SolidLine)

        pts: list[tuple[QPointF, str]] = []
        segments: list[list[QPointF]] = [[]]
        n = min(len(raw_x), len(raw_y))
        for i in range(n):
            vx = _axis_val(raw_x[i], sp.x_date)
            if vx is None and isinstance(raw_x[i], str) and raw_x[i] in sp.x_categories:
                vx = float(sp.x_categories.index(raw_x[i]))
            vy = _axis_val(raw_y[i], sp.y_date)
            if vy is None and isinstance(raw_y[i], str) and raw_y[i] in sp.y_categories:
                vy = float(sp.y_categories.index(raw_y[i]))
            if vx is None or vy is None:
                if segments[-1]:
                    segments.append([])
                continue
            pt = self._data_to_px(sp, vx, vy)
            segments[-1].append(pt)
            lbl = ''
            if isinstance(texts, list) and i < len(texts) and texts[i] is not None:
                lbl = str(texts[i])
            elif isinstance(texts, str):
                lbl = texts
            pts.append((pt, lbl))

        if 'lines' in mode:
            painter.setPen(QPen(line_color, line_width, pen_style))
            painter.setBrush(Qt.NoBrush)
            for seg in segments:
                if len(seg) >= 2:
                    path = QPainterPath(seg[0])
                    for p in seg[1:]:
                        path.lineTo(p)
                    painter.drawPath(path)

        if 'markers' in mode:
            msize = float(marker_cfg.get('size') or 6.0)
            radius = max(2.2, min(9.0, msize * 0.5))
            mcolor = _parse_color(marker_cfg.get('color'), line_color.name())
            symbol = str(marker_cfg.get('symbol') or 'circle').lower()
            if symbol.endswith('-open'):                   # #226: an outline in the marker's colour, nothing inside
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(mcolor, 2.0))
            else:
                painter.setBrush(QBrush(mcolor))
                painter.setPen(QPen(QColor('#FFFFFF') if self._theme == 'light' else QColor('#111827'), 0.8))
            for pt, _ in pts:
                if 'diamond' in symbol or 'star' in symbol:
                    poly = QPolygonF([
                        QPointF(pt.x(), pt.y() - radius * 1.2),
                        QPointF(pt.x() + radius * 1.2, pt.y()),
                        QPointF(pt.x(), pt.y() + radius * 1.2),
                        QPointF(pt.x() - radius * 1.2, pt.y()),
                    ])
                    painter.drawPolygon(poly)
                elif 'square' in symbol:              # #231: a cell's outline
                    painter.drawRect(QRectF(pt.x() - radius, pt.y() - radius, 2 * radius, 2 * radius))
                else:
                    painter.drawEllipse(pt, radius, radius)

        if 'text' in mode:
            painter.setPen(fg)
            for pt, lbl in pts:
                if lbl:
                    painter.drawText(QPointF(pt.x() + 5, pt.y() - 4), lbl)

    def _draw_mesh(self, painter: QPainter, sp: _Subplot, tr: dict):
        """#208 D2: Core's flat mesh3d as filled triangles in x, y (z ignored): each coloured from its intensity
        through Core's colorscale, cmin and cmax (intensitymode "cell"), or all in the trace's own colour."""
        tris = _mesh_triangles(tr)
        if not tris:
            return
        inten = [_to_float(v) for v in tr.get('intensity') or []]
        own = tr.get('color')
        lut = stops = None
        lo = hi = None
        if own is None and inten:
            lut, stops = _resolve_colorscale(tr.get('colorscale'))
            vals = [v for v in inten if v is not None]
            lo = _to_float(tr.get('cmin'))
            hi = _to_float(tr.get('cmax'))
            lo = lo if lo is not None else (min(vals) if vals else 0.0)
            hi = hi if hi is not None else (max(vals) if vals else 1.0)
        fixed = _parse_color(own, '#888888') if own is not None else None
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)       # shared edges tile exactly: no seams
        painter.setPen(Qt.NoPen)
        for n, tri in enumerate(tris):
            if fixed is not None:
                col = fixed
            else:
                v = inten[n] if n < len(inten) else None
                if v is None:
                    continue
                t = max(0.0, min(1.0, (v - lo) / (hi - lo))) if hi > lo else 0.5
                rr, gg, bb = lut[int(round(t * 255))] if lut is not None else _sample_stops(stops, t)
                col = QColor(rr, gg, bb, 255)
            painter.setBrush(QBrush(col))
            painter.drawPolygon(QPolygonF([self._data_to_px(sp, x, y) for x, y in tri]))
        painter.restore()

    def _draw_heatmap(self, painter: QPainter, sp: _Subplot, tr: dict):
        z = tr.get('z') or []
        rows = len(z)
        if rows == 0:
            return
        cols = max((len(r) for r in z if isinstance(r, (list, tuple))), default=0)
        if cols == 0:
            return
        tx = [f for v in (tr.get('x') or list(range(1, cols + 1))) if (f := _to_float(v)) is not None]
        ty = [f for v in (tr.get('y') or list(range(1, rows + 1))) if (f := _to_float(v)) is not None]
        if not tx or not ty:
            return

        lut, stops = _resolve_colorscale(tr.get('colorscale'))
        zvals = [f for r in z if isinstance(r, (list, tuple)) for v in r if (f := _to_float(v)) is not None]
        if not zvals:
            return
        zmin = _to_float(tr.get('zmin'))
        zmax = _to_float(tr.get('zmax'))
        zmin = zmin if zmin is not None else min(zvals)
        zmax = zmax if zmax is not None else max(zvals)
        zspan = zmax - zmin if zmax > zmin else 1.0

        img = QImage(cols, rows, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        for r_idx in range(rows):
            row = z[r_idx]
            if not isinstance(row, (list, tuple)):
                continue
            # QImage y=0 is top; invert row order if y-axis increases upward
            img_y = r_idx if sp.y_rev else (rows - 1 - r_idx)
            for c_idx in range(min(cols, len(row))):
                val = _to_float(row[c_idx])
                if val is None:
                    continue
                t = max(0.0, min(1.0, (val - zmin) / zspan))
                rr, gg, bb = lut[int(round(t * 255))] if lut is not None else _sample_stops(stops, t)
                img_x = (cols - 1 - c_idx) if sp.x_rev else c_idx
                img.setPixelColor(img_x, img_y, QColor(rr, gg, bb, 255))

        if _evenly_spaced(tx[:cols]) and _evenly_spaced(ty[:rows]):
            dx = (tx[1] - tx[0]) / 2.0 if len(tx) > 1 else 0.5
            dy = (ty[1] - ty[0]) / 2.0 if len(ty) > 1 else 0.5
            p0 = self._data_to_px(sp, min(tx) - abs(dx), min(ty) - abs(dy))
            p1 = self._data_to_px(sp, max(tx) + abs(dx), max(ty) + abs(dy))
            target = QRectF(p0, p1).normalized()
            painter.drawImage(target, img)
            return
        # #202 D1: uneven centres (a section by depth, agugun/arsnt#535): each column (row) between the midpoints
        # of its neighbours, as plotly places them
        xe, ye = _cell_edges(tx[:cols]), _cell_edges(ty[:rows])
        for c_idx in range(min(cols, len(xe) - 1)):
            src_x = (cols - 1 - c_idx) if sp.x_rev else c_idx
            for r_idx in range(min(rows, len(ye) - 1)):
                src_y = r_idx if sp.y_rev else (rows - 1 - r_idx)
                if img.pixelColor(src_x, src_y).alpha() == 0:
                    continue
                q0 = self._data_to_px(sp, xe[c_idx], ye[r_idx])
                q1 = self._data_to_px(sp, xe[c_idx + 1], ye[r_idx + 1])
                painter.fillRect(QRectF(q0, q1).normalized(), img.pixelColor(src_x, src_y))

    def _ref_to_px(self, sp: _Subplot, val: float | None, ref, axis: str) -> float | None:
        """Resolve a Plotly shape/annotation coordinate with xref/yref ('paper', '<axis> domain', or axis ref)."""
        if val is None:
            return None
        r = str(ref or axis).strip()
        target_key = sp.x_key if axis == 'x' else sp.y_key
        if r == 'paper' or r.endswith(' domain'):
            if r.endswith(' domain'):
                ax = r[:-7].strip()
                if _axis_key(ax, axis) != target_key:
                    return None
            if axis == 'x':
                return sp.rect.left() + val * sp.rect.width()
            return sp.rect.bottom() - val * sp.rect.height()
        if _axis_key(r, axis) != target_key:
            return None
        if axis == 'x':
            return self._data_to_px(sp, val, sp.y_min).x()
        return self._data_to_px(sp, sp.x_min, val).y()

    def _draw_shapes(self, painter: QPainter, sp: _Subplot, shapes: list, layer: str = 'above'):
        for sh in shapes:
            if not isinstance(sh, dict):
                continue
            sh_layer = str(sh.get('layer') or 'above').strip().lower()
            is_below = sh_layer == 'below'
            if (layer == 'below') != is_below:
                continue
            stype = str(sh.get('type') or '').lower()
            if stype not in ('line', 'rect'):
                continue
            xref = str(sh.get('xref') or 'x').strip()
            yref = str(sh.get('yref') or 'y').strip()
            x_paper = xref == 'paper' or xref.endswith(' domain')
            y_paper = yref == 'paper' or yref.endswith(' domain')
            x0 = _axis_val(sh.get('x0'), sp.x_date and not x_paper)
            x1 = _axis_val(sh.get('x1'), sp.x_date and not x_paper)
            y0 = _axis_val(sh.get('y0'), sp.y_date and not y_paper)
            y1 = _axis_val(sh.get('y1'), sp.y_date and not y_paper)
            if x_paper:
                x0 = 0.0 if x0 is None else x0
                x1 = 1.0 if x1 is None else x1
            if y_paper:
                y0 = 0.0 if y0 is None else y0
                y1 = 1.0 if y1 is None else y1
            px0 = self._ref_to_px(sp, x0, xref, 'x')
            px1 = self._ref_to_px(sp, x1, xref, 'x')
            py0 = self._ref_to_px(sp, y0, yref, 'y')
            py1 = self._ref_to_px(sp, y1, yref, 'y')
            if px0 is None or px1 is None or py0 is None or py1 is None:
                continue

            opacity = _to_float(sh.get('opacity'))
            line_cfg = sh.get('line') if isinstance(sh.get('line'), dict) else {}

            if stype == 'rect':
                rect = QRectF(QPointF(px0, py0), QPointF(px1, py1)).normalized()
                raw_fill = sh.get('fillcolor')
                if raw_fill is not None and str(raw_fill).strip().lower() not in ('', 'none', 'transparent'):
                    shade = _parse_color(raw_fill, '#C6E2D5')
                    has_rgba = isinstance(raw_fill, str) and raw_fill.strip().lower().startswith('rgba(')
                    if opacity is not None and 0.0 <= opacity <= 1.0:
                        shade.setAlpha(int(round(shade.alpha() * opacity)))
                    elif not has_rgba:
                        shade.setAlpha(70)
                    painter.fillRect(rect, shade)
                lw = _to_float(line_cfg.get('width'))
                if lw is not None and lw > 0.0:
                    col = _parse_color(line_cfg.get('color'), '#9CA3AF')
                    if opacity is not None and 0.0 <= opacity <= 1.0:
                        col.setAlpha(int(round(col.alpha() * opacity)))
                    dash = (line_cfg.get('dash') or 'solid').lower()
                    style = Qt.DashLine if 'dash' in dash else (Qt.DotLine if 'dot' in dash else Qt.SolidLine)
                    painter.setBrush(Qt.NoBrush)
                    painter.setPen(QPen(col, lw, style))
                    painter.drawRect(rect)
                continue

            col = _parse_color(line_cfg.get('color'), '#9CA3AF')
            if opacity is not None and 0.0 <= opacity <= 1.0:
                col.setAlpha(int(round(col.alpha() * opacity)))
            dash = (line_cfg.get('dash') or 'solid').lower()
            style = Qt.DashLine if 'dash' in dash else (Qt.DotLine if 'dot' in dash else Qt.SolidLine)
            lw = _to_float(line_cfg.get('width'))
            painter.setPen(QPen(col, lw if lw is not None and lw > 0.0 else 1.2, style))
            painter.drawLine(QPointF(px0, py0), QPointF(px1, py1))

    def _draw_annotations(self, painter: QPainter, sp: _Subplot, annotations: list, fg: QColor):
        base_font = painter.font()
        for ann in annotations:
            if not isinstance(ann, dict):
                continue
            text = ann.get('text')
            if not isinstance(text, str) or not text.strip():
                continue
            xref = str(ann.get('xref') or 'x').strip()
            yref = str(ann.get('yref') or 'y').strip()
            ax_val = _axis_val(ann.get('x'), sp.x_date and xref != 'paper' and not xref.endswith(' domain'))
            ay_val = _axis_val(ann.get('y'), sp.y_date and yref != 'paper' and not yref.endswith(' domain'))
            px = self._ref_to_px(sp, ax_val, ann.get('xref'), 'x')
            py = self._ref_to_px(sp, ay_val, ann.get('yref'), 'y')
            if px is None or py is None:
                continue
            if not (sp.rect.left() - 2 <= px <= sp.rect.right() + 2
                    and sp.rect.top() - 2 <= py <= sp.rect.bottom() + 2):
                continue
            font_cfg = ann.get('font') if isinstance(ann.get('font'), dict) else {}
            font = QFont(base_font)
            fsize = _to_float(font_cfg.get('size'))
            if fsize is not None and 6.0 <= fsize <= 24.0:
                font.setPointSizeF(fsize)
            text_col = _parse_color(font_cfg.get('color'), fg.name())
            painter.setFont(font)
            fm = QFontMetricsF(font)
            w = fm.horizontalAdvance(text)
            h = fm.height()

            showarrow = ann.get('showarrow')
            has_arrow = True if showarrow is None else bool(showarrow)
            anchor_x, anchor_y = px, py
            if has_arrow:
                ax = _to_float(ann.get('ax'))
                ay = _to_float(ann.get('ay'))
                dx = ax if ax is not None else 0.0
                dy = ay if ay is not None else -24.0
                anchor_x = px + dx
                anchor_y = py + dy
                arrow_col = _parse_color(ann.get('arrowcolor'), text_col.name())
                aw = _to_float(ann.get('arrowwidth'))
                painter.setPen(QPen(arrow_col, aw if aw is not None and aw > 0.0 else 1.2))
                painter.drawLine(QPointF(anchor_x, anchor_y), QPointF(px, py))

            xanchor = str(ann.get('xanchor') or 'center').lower()
            yanchor = str(ann.get('yanchor') or ('bottom' if has_arrow and anchor_y < py else 'middle')).lower()
            if xanchor == 'left':
                tx = anchor_x + 3.0
            elif xanchor == 'right':
                tx = anchor_x - w - 4.0
            else:
                tx = anchor_x - w / 2.0
            if yanchor == 'top':
                ty = anchor_y + 2.0
            elif yanchor == 'bottom':
                ty = anchor_y - h - 2.0
            else:
                ty = anchor_y - h / 2.0
            painter.setPen(text_col)
            painter.drawText(QRectF(tx, ty, w + 2.0, h + 2.0), Qt.AlignLeft | Qt.AlignVCenter, text)
        painter.setFont(base_font)

    def _draw_legend(self, painter: QPainter, sp: _Subplot, fg: QColor, bg: QColor, border: QColor):
        entries = [
            (idx, str(tr.get('name')), tr)
            for idx, tr in sp.traces
            if tr.get('name') and tr.get('showlegend', True) is not False
            and (tr.get('type') or 'scatter').lower() != 'heatmap'
        ]
        if not entries or len(entries) > 8:
            return
        fm = painter.fontMetrics()
        max_w = max(fm.horizontalAdvance(name) for _, name, _ in entries)
        box_w = max_w + 28
        line_h = fm.height() + 3
        box_h = len(entries) * line_h + 8
        if box_w > sp.rect.width() * 0.45 or box_h > sp.rect.height() * 0.5:
            return
        rect = QRectF(sp.rect.right() - box_w - 6, sp.rect.top() + 6, box_w, box_h)
        bg_c = QColor(bg)
        bg_c.setAlpha(215)
        painter.fillRect(rect, bg_c)
        painter.setPen(QPen(border, 1))
        painter.drawRect(rect)
        for row_i, (idx, name, tr) in enumerate(entries):
            y = rect.top() + 4 + (row_i + 0.5) * line_h
            col = _parse_color((tr.get('line') or {}).get('color') or (tr.get('marker') or {}).get('color'),
                               PALETTE[idx % len(PALETTE)])
            painter.setPen(QPen(col, 2.5))
            painter.drawLine(QPointF(rect.left() + 6, y), QPointF(rect.left() + 18, y))
            painter.setPen(fg)
            painter.drawText(QPointF(rect.left() + 22, y + fm.ascent() * 0.35), name)

    def _colorbar_ticks(self) -> list[tuple[float, str]]:
        """Return (frac_from_top, label) entries for the active colorbar."""
        cb = self._colorbar
        if cb is None:
            return []
        if cb.ticks is None:
            return [
                (0.0, _fmt_num(cb.zmax)),
                (0.5, _fmt_num((cb.zmin + cb.zmax) * 0.5)),
                (1.0, _fmt_num(cb.zmin)),
            ]
        lo, hi = (cb.zmin, cb.zmax) if cb.zmin <= cb.zmax else (cb.zmax, cb.zmin)
        span = cb.zmax - cb.zmin
        out: list[tuple[float, str]] = []
        for val, lbl in cb.ticks:
            if not (lo <= val <= hi):
                continue
            frac = 1.0 - (val - cb.zmin) / span if span > 0 else 0.5
            out.append((frac, lbl))
        return out

    def _draw_colorbar(self, painter: QPainter, fg: QColor, muted: QColor, border: QColor):
        cb = self._colorbar
        if cb is None:
            return
        bar_x = self.width() - 72.0
        bar_top = 42.0
        bar_h = max(80.0, self.height() - 96.0)
        bar_w = 14.0
        if cb.lut is not None:
            img = QImage(1, 256, QImage.Format_RGB32)
            for i in range(256):
                rr, gg, bb = cb.lut[255 - i]
                img.setPixelColor(0, i, QColor(rr, gg, bb))
        else:
            rows = max(256, int(math.ceil(bar_h)))
            img = QImage(1, rows, QImage.Format_RGB32)
            for i in range(rows):
                t = (rows - 1 - i) / (rows - 1)
                rr, gg, bb = _sample_stops(cb.stops, t)
                img.setPixelColor(0, i, QColor(rr, gg, bb))
        rect = QRectF(bar_x, bar_top, bar_w, bar_h)
        painter.drawImage(rect, img)
        painter.setPen(QPen(border, 1))
        painter.drawRect(rect)
        painter.setPen(muted)
        for frac, lbl in self._colorbar_ticks():
            y = bar_top + frac * bar_h
            painter.drawText(QRectF(bar_x + bar_w + 4, y - 8, 52, 16), Qt.AlignLeft | Qt.AlignVCenter, lbl)
        if cb.title:
            painter.setPen(fg)
            painter.drawText(QRectF(bar_x - 8, bar_top - 18, 74, 16), Qt.AlignLeft, cb.title[:14])

    # ------------------------------------------------------------ interactivity
    def _subplot_at(self, pos: QPointF) -> tuple[int, _Subplot] | None:
        for idx, sp in enumerate(self._subplots):
            if sp.rect.contains(pos):
                return idx, sp
        return None

    def wheelEvent(self, event):
        hit = self._subplot_at(event.position())
        if hit is None:
            return
        _, sp = hit
        factor = 0.82 if event.angleDelta().y() > 0 else 1.22
        cx, cy = self._px_to_data(sp, event.position())
        if not sp.x_log:
            sp.x_min = cx - (cx - sp.x_min) * factor
            sp.x_max = cx + (sp.x_max - cx) * factor
        if not sp.y_log:
            sp.y_min = cy - (cy - sp.y_min) * factor
            sp.y_max = cy + (sp.y_max - cy) * factor
        self.update()
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self.reset_view()
        event.accept()

    def mousePressEvent(self, event):
        hit = self._subplot_at(event.position())
        if hit is None:
            return
        idx, sp = hit
        if event.button() in (Qt.RightButton, Qt.MiddleButton) or (
            event.button() == Qt.LeftButton and event.modifiers() & Qt.ShiftModifier
        ):
            self._panning_idx = idx
            self._pan_start = event.position()
            self._pan_orig = (sp.x_min, sp.x_max, sp.y_min, sp.y_max)
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self._emit_click_anchor(sp, event.position())
            event.accept()

    def mouseMoveEvent(self, event):
        if self._panning_idx is not None and self._pan_start is not None and self._pan_orig is not None:
            sp = self._subplots[self._panning_idx]
            dx_px = event.position().x() - self._pan_start.x()
            dy_px = event.position().y() - self._pan_start.y()
            x0, x1, y0, y1 = self._pan_orig
            if not sp.x_log and sp.rect.width() > 0:
                dx = (dx_px / sp.rect.width()) * (x1 - x0) * (-1.0 if not sp.x_rev else 1.0)
                sp.x_min, sp.x_max = x0 + dx, x1 + dx
            if not sp.y_log and sp.rect.height() > 0:
                dy = (dy_px / sp.rect.height()) * (y1 - y0) * (1.0 if not sp.y_rev else -1.0)
                sp.y_min, sp.y_max = y0 + dy, y1 + dy
            self.update()
            return

        hit = self._subplot_at(event.position())
        if hit is None:
            self.hover_changed.emit('')
            return
        _, sp = hit
        x, y = self._px_to_data(sp, event.position())
        z_part, z_tr = self._sample_heatmap(sp, x, y)
        x_txt = _format_date_day(x, sp.x_max - sp.x_min) if sp.x_date else _fmt_num(x)
        y_txt = _format_date_day(y, sp.y_max - sp.y_min) if sp.y_date else _fmt_num(y)
        if z_part is not None and z_tr is not None and z_tr.get('showscale') is False:
            note = _static_hover_text(z_tr)                 # #171: a trace of one state says what it is, not a Z
            msg = f'X: {x_txt}   Y: {y_txt}' + (f'   {note}' if note else '')
        else:
            msg = f'X: {x_txt}   Y: {y_txt}' + (f'   Z: {_fmt_num(z_part)}' if z_part is not None else '')
        self.hover_changed.emit(msg)

    def mouseReleaseEvent(self, event):
        if self._panning_idx is not None:
            self._panning_idx = None
            self._pan_start = None
            self._pan_orig = None
            self.unsetCursor()
            event.accept()

    def _sample_heatmap_z(self, sp: _Subplot, x: float, y: float) -> float | None:
        return self._sample_heatmap(sp, x, y)[0]

    def _sample_heatmap(self, sp: _Subplot, x: float, y: float) -> tuple[float | None, dict | None]:
        """The value under (x, y) of the topmost heatmap drawn there, and that heatmap (#171): where several overlap,
        the last one drawn with a value at that cell."""
        for _, tr in reversed(sp.traces):
            if (tr.get('type') or '').lower() != 'heatmap':
                continue
            z = tr.get('z') or []
            if not z:
                continue
            rows = len(z)
            cols = max((len(r) for r in z if isinstance(r, (list, tuple))), default=0)
            tx = [f for v in (tr.get('x') or list(range(1, cols + 1))) if (f := _to_float(v)) is not None]
            ty = [f for v in (tr.get('y') or list(range(1, rows + 1))) if (f := _to_float(v)) is not None]
            if not tx or not ty:
                continue
            ci = min(range(len(tx)), key=lambda i: abs(tx[i] - x))
            ri = min(range(len(ty)), key=lambda i: abs(ty[i] - y))
            if ri < len(z) and isinstance(z[ri], (list, tuple)) and ci < len(z[ri]):
                v = _to_float(z[ri][ci])
                if v is not None:
                    return v, tr
        return None, None

    def _emit_click_anchor(self, sp: _Subplot, pos: QPointF):
        # Prefer nearest scatter/pin marker within 14px; else fall back to heatmap/axes click
        best_dist = 14.0
        best_payload: tuple[str, dict] | None = None
        for curve_idx, tr in sp.traces:
            ttype = (tr.get('type') or 'scatter').lower()
            meta = tr.get('meta') if isinstance(tr.get('meta'), dict) else {}
            role = str(meta.get('role') or '')
            if ttype in ('heatmap', 'mesh3d') or not role or role in ('skip', 'faults'):   # #202, #208 D4
                continue
            raw_x = tr.get('x') or []
            raw_y = tr.get('y') or []
            texts = tr.get('text')
            for i in range(min(len(raw_x), len(raw_y))):
                vx = _axis_val(raw_x[i], sp.x_date)
                if vx is None and isinstance(raw_x[i], str) and raw_x[i] in sp.x_categories:
                    vx = float(sp.x_categories.index(raw_x[i]))
                vy = _axis_val(raw_y[i], sp.y_date)
                if vy is None and isinstance(raw_y[i], str) and raw_y[i] in sp.y_categories:
                    vy = float(sp.y_categories.index(raw_y[i]))
                if vx is None or vy is None:
                    continue
                pt = self._data_to_px(sp, vx, vy)
                dist = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
                if dist < best_dist:
                    best_dist = dist
                    txt = texts[i] if isinstance(texts, list) and i < len(texts) else (texts if isinstance(texts, str) else None)
                    out_x = _format_date_day(vx, 30.0) if sp.x_date else (
                        raw_x[i] if isinstance(raw_x[i], str) and raw_x[i] in sp.x_categories else vx
                    )
                    out_y = _format_date_day(vy, 30.0) if sp.y_date else (
                        raw_y[i] if isinstance(raw_y[i], str) and raw_y[i] in sp.y_categories else vy
                    )
                    best_payload = (role, {
                        'x': out_x, 'y': out_y, 'curveNumber': curve_idx, 'pointNumber': i,
                        **({'text': txt} if txt is not None else {}),
                    })
        if best_payload is None:
            best_payload = self._nearest_fault_line(sp, pos)
        if best_payload is not None:
            self.point_clicked.emit(*best_payload)
            return

        x, y = self._px_to_data(sp, pos)
        out_x = _format_date_day(x, 30.0) if sp.x_date else x
        out_y = _format_date_day(y, 30.0) if sp.y_date else y
        for curve_idx, tr in reversed(sp.traces):          # #208 D4: the mesh drawn on top that holds the point
            meta = tr.get('meta') if isinstance(tr.get('meta'), dict) else {}
            role = str(meta.get('role') or '')
            if (tr.get('type') or '').lower() == 'mesh3d' and role and \
                    any(_point_in_triangle((x, y), *t) for t in _mesh_triangles(tr)):
                self.point_clicked.emit(role, {'x': out_x, 'y': out_y, 'curveNumber': curve_idx})
                return
        for curve_idx, tr in sp.traces:
            meta = tr.get('meta') if isinstance(tr.get('meta'), dict) else {}
            role = str(meta.get('role') or '')
            if role and role not in ('skip', 'faults'):
                self.point_clicked.emit(role, {'x': out_x, 'y': out_y, 'curveNumber': curve_idx})
                return

    FAULT_PICK_PX = 5.0

    def _nearest_fault_line(self, sp: _Subplot, pos: QPointF) -> tuple[str, dict] | None:
        """#202 D2: a click on a fault line, anywhere along it (Core's `role: faults` trace, agugun/arsnt#535), with
        its segment's hover text; within a few pixels, so a click beside it still reaches the cell below."""
        best, out = self.FAULT_PICK_PX, None
        for curve_idx, tr in sp.traces:
            meta = tr.get('meta') if isinstance(tr.get('meta'), dict) else {}
            if meta.get('role') != 'faults':
                continue
            xs, ys, texts = tr.get('x') or [], tr.get('y') or [], tr.get('text')
            for i in range(min(len(xs), len(ys)) - 1):
                a = (_to_float(xs[i]), _to_float(ys[i]))
                b = (_to_float(xs[i + 1]), _to_float(ys[i + 1]))
                if None in a or None in b:
                    continue
                pa, pb = self._data_to_px(sp, *a), self._data_to_px(sp, *b)
                d = _segment_distance(pos, pa, pb)
                if d <= best:
                    best = d
                    txt = texts[i] if isinstance(texts, list) and i < len(texts) else None
                    out = ('faults', {'x': a[0], 'y': a[1], 'curveNumber': curve_idx, 'pointNumber': i,
                                      **({'text': txt} if txt is not None else {})})
        return out
