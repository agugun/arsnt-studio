"""Presentation-only reader for Core's declared restart state slices (#219, agugun/arsnt#546).

Core's ``arsnt results state <run_id> --json`` lists a run's report steps and cell keywords, and with
``--step N --kw NAME --layer K | --row J | --column I`` gives one keyword at one step as a slice of global cells
(inactive cells null), with its stats and its Eclipse-convention unit. This module validates both answers strictly
and turns a slice into a NativePlotCanvas figure. It computes nothing: the colour range is the slice's own min and
max as Core gives them (#219: per-slice range, maintainer's decision), and no value is derived.

Regions (#228, agugun/arsnt#573): the listing's `regions` (the run's INIT NUM keywords, as Core reads them) become
the selector's choices, one per keyword and value; a region slice is Core's answer to `--region NAME=N`. Core's nulls
don't say which cells are outside the region and which inactive, so Studio also asks Core for the whole slice: a cell
with a value there and none in the region slice is outside it (`mark_outside`, checked against Core's counts).

The geo model's QC findings (#231, agugun/arsnt#578): the listing's `geo.qc`, the geo version's warn and fail findings
naming cells or layers as its QC run wrote them, are marked on the slice in their cells, red for fail and amber for
warn; only the cells Core lists are marked.
"""
from __future__ import annotations

import json
import math

COMMAND = 'results state'
ARGS = '<run_id> --json [--step N --kw NAME (--layer K | --row J | --column I)]'
REQUIRED_FIELDS = frozenset({'run', 'files', 'grid', 'unit_system'})
SLICE_FIELDS = frozenset({'step', 'keyword', 'unit', 'slice', 'values', 'stats'})
AXES = {'layer': 'K', 'row': 'J', 'column': 'I'}
AXIS_LABELS = {'layer': 'Layer K', 'row': 'Row J', 'column': 'Column I'}
INACTIVE_GREY = '#A0A0A0'
NOT_DECLARED = ('This Core does not declare restart state slices (arsnt results state). '
                'Update Core to see them.')
INIT_NOT_DECLARED = ('This Core does not give slices of a deck\'s initial state (arsnt deck init-state). '
                     'Update Core to see it here.')
INIT_ARGS = '<deck_id> --json [--kw NAME (--layer K | --row J | --column I) [--region NAME=N]]'
STATE_NAMES = {'run': 'restart state', 'deck': 'initial state'}
DECLARED = {'run': (COMMAND, ARGS, REQUIRED_FIELDS, NOT_DECLARED),      # and agugun/arsnt#747, a deck's initial state
            'deck': ('deck init-state', INIT_ARGS,
                     frozenset({'deck', 'view_sha256', 'files', 'grid', 'unit_system'}), INIT_NOT_DECLARED)}


class NotDeclared(ValueError):
    """Core is older than agugun/arsnt#546: a notice, not an error."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported restart state: {message}')


def _no_constant(token: str):
    raise ValueError(f'non-finite JSON constant {token!r}')


def _strict_float(token: str) -> float:
    val = float(token)
    if not math.isfinite(val):
        raise ValueError(f'non-finite float {token!r}')
    return val


def _num(v) -> bool:
    return type(v) in (int, float) and math.isfinite(v)


def check_state_declaration(contract: dict, owner: str = 'run') -> None:
    """Core declares `results state` as #546 does, or for a deck's initial state `deck init-state` as #747 does; an
    older Core raises NotDeclared."""
    name, args, required, missing = DECLARED[owner]
    if not isinstance(contract, dict):
        raise ValueError('Invalid or unsupported restart state: contract is not a JSON object')
    command = (contract.get('commands') or {}).get(name)
    if command is None:
        raise NotDeclared(missing)
    fields = command.get('json') if isinstance(command, dict) else None
    _require(isinstance(command, dict) and command.get('args') == args and isinstance(fields, list)
             and all(isinstance(f, str) for f in fields) and required <= set(fields),
             'command declaration')


def _file(f) -> bool:
    return (isinstance(f, dict) and isinstance(f.get('path'), str) and type(f.get('size_bytes')) is int
            and isinstance(f.get('modified'), str))


def _common(stdout: str, code: int, ident: int, stderr: str, owner: str = 'run') -> dict:
    if code != 0:
        raise ValueError(f'Core refused the {STATE_NAMES[owner]} (exit {code}): '
                         f'{stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported restart state: malformed JSON ({exc})') from None
    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(DECLARED[owner][2] - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    who = data[owner]
    _require(isinstance(who, dict) and type(who.get('id')) is int and who['id'] == ident,
             f'{owner} id mismatch (expected {ident})')
    if owner == 'deck':
        _require(isinstance(who.get('name'), str) and isinstance(data['view_sha256'], str) and data['view_sha256'],
                 'a deck needs its name and view_sha256')
    files = data['files']
    _require(isinstance(files, dict) and _file(files.get('UNRST')) and _file(files.get('EGRID')),
             'files must name the UNRST and EGRID with path, size_bytes and modified')
    grid = data['grid']
    dims = grid.get('dims') if isinstance(grid, dict) else None
    _require(isinstance(dims, list) and len(dims) == 3 and all(type(n) is int and n > 0 for n in dims)
             and type(grid.get('active_cells')) is int, 'grid must have dims [nx, ny, nz] and active_cells')
    _require(data['unit_system'] is None or isinstance(data['unit_system'], str), 'unit_system')
    return data


def _step(s) -> bool:
    return (isinstance(s, dict) and type(s.get('index')) is int and (s.get('date') is None or isinstance(s['date'], str))
            and (s.get('elapsed_days') is None or _num(s['elapsed_days'])))


def parse_listing(stdout: str, code: int, run_id: int, stderr: str = '', owner: str = 'run') -> dict:
    """The run's report steps and the cell keywords at each, and Core's link to its geo model (#222, as `geo_link`).
    For a deck's initial state (owner 'deck', #298), its one step, and whether its view is still the deck's."""
    data = _common(stdout, code, run_id, stderr, owner)
    if owner == 'deck':
        why = data.get('view_not_current_reason')
        _require(data.get('view_current') in (True, False, None) and (why is None or isinstance(why, str)),
                 'view_current must be true, false or null, with its reason')
    steps = data.get('steps')
    _require(isinstance(steps, list) and all(_step(s) and isinstance(s.get('keywords'), list)
                                             and all(isinstance(k, str) for k in s['keywords']) for s in steps),
             'steps must be a list of {index, date, elapsed_days, keywords}')
    data['geo_link'] = _geo_link(data)
    _check_regions(data)
    return data


NO_GEO_FIELD = ("This Core doesn't compare the run's grid with its geo model (agugun/arsnt#550). "
                'Update Core to open a cell in its geo model.')
KIND_TEXT = {'active_in_geo_only': 'active in the geo model only', 'active_in_run_only': 'active in the run only'}


def _dims(v) -> bool:
    return isinstance(v, list) and len(v) == 3 and all(type(n) is int and n > 0 for n in v)


def _cells(v) -> bool:
    return isinstance(v, list) and all(isinstance(c, list) and len(c) == 3 and all(type(n) is int and n > 0
                                                                                    for n in c) for c in v)


def _geo_link(data: dict) -> dict | None:
    """Core's link from the run to its deck's geo version (agugun/arsnt#550), checked; None from an older Core."""
    if 'geo' not in data:
        return None
    link = data['geo']
    _require(isinstance(link, dict) and type(link.get('deck_id')) is int and 'geo' in link,
             'geo must be {deck_id, geo}')
    g = link['geo']
    if g is None:
        _require(isinstance(link.get('reason'), str), 'a null geo needs a reason')
        return link
    _require(isinstance(g, dict) and type(g.get('geo_version_id')) is int and isinstance(g.get('model_name'), str)
             and type(g.get('version')) in (int, str) and (g.get('dims') is None or _dims(g['dims']))
             and _dims(g.get('run_dims')) and g.get('same_dims') in (True, False, None)
             and isinstance(g.get('geometry'), str)
             and (g.get('actnum_source') is None or isinstance(g['actnum_source'], str))
             and (g.get('reason') is None or isinstance(g['reason'], str)),
             'geo must name the geo version, its dims, the run\'s dims and same_dims')
    a = g.get('actnum')
    if a is not None:
        counts = a.get('counts') if isinstance(a, dict) else None
        cells = a.get('cells') if isinstance(a, dict) else None
        _require(g['same_dims'] is True and isinstance(counts, dict)
                 and all(type(counts.get(k)) is int and counts[k] >= 0 for k in
                         ('active_in_both', 'active_in_geo_only', 'active_in_run_only', 'inactive_in_both'))
                 and isinstance(cells, dict) and all(_cells(cells.get(k)) for k in KIND_TEXT)
                 and type(a.get('listed_up_to')) is int and a['listed_up_to'] > 0 and isinstance(a.get('same'), bool)
                 and all(len(cells[k]) == min(counts[k], a['listed_up_to']) for k in KIND_TEXT),
                 'geo actnum must give whole counts and the cells listed up to its limit')
    _check_qc(g)
    return link


def geo_text(data: dict) -> str:
    """The panel's "Geo model" row: Core's comparison as Core gives it."""
    link = data.get('geo_link')
    if link is None:
        return NO_GEO_FIELD
    g = link['geo']
    if g is None:
        return f"Deck #{link['deck_id']}: no geo model to compare ({link['reason']})"
    head = f"{g['model_name']} v{g['version']} (deck #{link['deck_id']})"
    if g['same_dims'] is None:
        return f"{head} · not compared: {g.get('reason') or 'no reason given'}"
    if g['same_dims'] is False:
        geo_dims = ' x '.join(map(str, g['dims'])) if g.get('dims') else 'not given'
        return (f"{head} · dimensions differ: run {' x '.join(map(str, g['run_dims']))}, geo model {geo_dims}"
                f" · {g.get('reason') or 'ACTNUM not compared'}")
    a = g.get('actnum')
    if a is None:
        return f"{head} · same dimensions · ACTNUM not compared: {g.get('reason') or 'no reason given'}"
    c = a['counts']
    parts = [f"{c['active_in_both']} active in both"]
    parts += [f"{c[k]} {KIND_TEXT[k]}" for k in KIND_TEXT if c[k]]
    parts.append(f"{c['inactive_in_both']} inactive in both")
    same = 'same ACTNUM' if a['same'] else 'ACTNUM differs'
    return (f"{head} · same dimensions · {same}: {', '.join(parts)} · ACTNUM from {g.get('actnum_source')}"
            f" · geometry {g['geometry']}")


def cell_link(data: dict, ijk) -> tuple[bool, str]:
    """Whether "Open in geo model" is offered for the cell (I, J, K), and the notice that goes with it (#222 D3),
    from Core's comparison alone."""
    link = data.get('geo_link')
    if link is None:
        return False, NO_GEO_FIELD
    g = link['geo']
    if g is None:
        return False, f"No geo model to open: {link['reason']}."
    if g['same_dims'] is not True:
        return False, f"Not offered: {g.get('reason') or 'Core could not compare the dimensions'}."
    a = g.get('actnum')
    if a is None:
        return False, f"Not offered: {g.get('reason') or 'Core could not compare ACTNUM'}."
    cell = [int(n) for n in ijk]
    for kind, text in KIND_TEXT.items():
        if cell in a['cells'][kind]:
            return True, f'Core: this cell is {text}.'
    capped = [k for k in KIND_TEXT if a['counts'][k] > len(a['cells'][k])]
    if capped:
        listed = ' and '.join(f"{len(a['cells'][k])} of the {a['counts'][k]} cells {KIND_TEXT[k]}" for k in capped)
        return True, (f"Core listed {listed}; this cell is not among them, so whether its ACTNUM matches the geo "
                      'model is not known.')
    return True, ''


def parse_slice(stdout: str, code: int, run_id: int, step: int, keyword: str, axis: str, index: int,
                stderr: str = '', region: tuple[str, int] | None = None, owner: str = 'run') -> dict:
    """One keyword at one step on one layer, row or column, as asked, within one region if asked (#228); its shape,
    nulls and stats checked."""
    data = _common(stdout, code, run_id, stderr, owner)
    missing = sorted(SLICE_FIELDS - set(data))
    _require(not missing, f'missing slice fields: {", ".join(missing)}')
    _require(_step(data['step']) and data['step']['index'] == step, f'report step mismatch (expected {step})')
    _require(data['keyword'] == keyword, f'keyword mismatch (expected {keyword})')
    sl = data['slice']
    _require(isinstance(sl, dict) and sl.get('axis') == axis and sl.get('index') == index,
             f'slice mismatch (expected {axis} {index})')
    nx, ny, nz = data['grid']['dims']
    shape = {'layer': [ny, nx], 'row': [nz, nx], 'column': [nz, ny]}[axis]
    along = {'layer': ('J', 'I'), 'row': ('K', 'I'), 'column': ('K', 'J')}[axis]
    _require(sl.get('shape') == shape and (sl.get('rows'), sl.get('columns')) == along,
             f'slice shape must be {shape} ({along[0]} x {along[1]})')
    values = data['values']
    _require(isinstance(values, list) and len(values) == shape[0]
             and all(isinstance(r, list) and len(r) == shape[1] and all(v is None or _num(v) for v in r)
                     for r in values), 'values must be rows x columns of numbers or null')
    st = data['stats']
    shown = [v for r in values for v in r if v is not None]
    nulls = shape[0] * shape[1] - len(shown)
    outside = _check_region(data, region)
    _require(isinstance(st, dict) and type(st.get('count')) is int and type(st.get('inactive')) is int
             and type(st.get('non_finite')) is int and st['count'] == len(shown)
             and st['inactive'] + st['non_finite'] + outside == nulls
             and (st.get('min') is None if not shown else _num(st.get('min')) and _num(st.get('max'))),
             'stats must match the values (count, inactive, non_finite, min, max)')
    _require(data['unit'] is None or isinstance(data['unit'], str), 'unit')
    _require(data['unit'] is not None or isinstance(data.get('reason'), str), 'a missing unit needs a reason')
    _check_connections(data, axis, index)
    return data


# ---- well connections in a slice (#226, agugun/arsnt#558)
NO_CONNECTIONS_FIELD = "This Core doesn't give well connections (agugun/arsnt#558)."
OVERLAY_COLOUR = '#E8590C'
PLANE = {'layer': 'k', 'row': 'j', 'column': 'i'}


def _check_connections(data: dict, axis: str, index: int) -> None:
    """Core's connections for the slice, checked: each in this slice and inside the grid, with ICON's status and
    opm-common's label; or null with Core's reason. An older Core gives none: `connections_given` False."""
    data['connections_given'] = 'connections' in data
    if not data['connections_given']:
        return
    conns = data['connections']
    note = data.get('connections_note')
    _require(note is None or isinstance(note, str), 'connections_note')
    if conns is None:
        _require(isinstance(data.get('connections_reason'), str), 'null connections need a reason')
        return
    nx, ny, nz = data['grid']['dims']
    _require(isinstance(conns, list) and all(
        isinstance(c, dict) and isinstance(c.get('well'), str) and c['well']
        and all(type(c.get(k)) is int for k in ('i', 'j', 'k', 'status'))
        and 1 <= c['i'] <= nx and 1 <= c['j'] <= ny and 1 <= c['k'] <= nz
        and c.get('status_label') in ('open', 'shut') and c[PLANE[axis]] == index for c in conns),
        'connections must be {well, i, j, k, status, status_label} in this slice and inside the grid')


def connections_at(data: dict, ijk) -> list[dict]:
    """Core's connections in the cell (I, J, K) of the slice shown, in Core's order."""
    i, j, k = ijk
    return [c for c in data.get('connections') or [] if (c['i'], c['j'], c['k']) == (i, j, k)]


def connection_text(c: dict) -> str:
    return f"{c['well']} connection · {c['status_label']} (ICON status {c['status']})"


def wells_text(data: dict) -> str:
    """The panel's "Wells in slice" row: Core's connections counted per well, or why there are none."""
    if not data.get('connections_given'):
        return NO_CONNECTIONS_FIELD
    note = f" · {data['connections_note']}" if data.get('connections_note') else ''
    conns = data['connections']
    if conns is None:
        return f"Not read by Core: {data['connections_reason']}{note}"
    if not conns:
        return f'No well connections in this slice{note}'
    per: dict[str, list[int]] = {}
    for c in conns:
        per.setdefault(c['well'], [0, 0])[0 if c['status_label'] == 'open' else 1] += 1
    wells = ', '.join(f'{w} ({o} open, {sh} shut)' for w, (o, sh) in per.items())
    n = len(conns)
    return f"{n} connection{'s' if n != 1 else ''}: {wells}{note}"


def overlay_traces(data: dict) -> list[dict]:
    """Core's connections drawn in their cells: open filled, shut hollow, each well named once (#226 D1, D2)."""
    conns = data.get('connections') or []
    if not conns:
        return []
    sl = data['slice']
    col_of, row_of = sl['columns'].lower(), sl['rows'].lower()
    traces = []
    for label, symbol in (('open', 'circle'), ('shut', 'circle-open')):
        pts = [c for c in conns if c['status_label'] == label]
        if pts:
            traces.append({'type': 'scatter', 'mode': 'markers', 'x': [c[col_of] for c in pts],
                           'y': [c[row_of] for c in pts], 'showlegend': False, 'hoverinfo': 'skip',
                           'marker': {'symbol': symbol, 'size': 10, 'color': OVERLAY_COLOUR},
                           'meta': {'role': 'skip', 'connections': label}})
    first = {}
    for c in conns:
        first.setdefault(c['well'], c)
    traces.append({'type': 'scatter', 'mode': 'text', 'x': [c[col_of] for c in first.values()],
                   'y': [c[row_of] for c in first.values()], 'text': list(first), 'showlegend': False,
                   'hoverinfo': 'skip', 'meta': {'role': 'skip', 'connections': 'names'}})
    return traces


# ---- regions (#228, agugun/arsnt#573)
NO_REGIONS_FIELD = "This Core doesn't give the run's regions (agugun/arsnt#573)."
WHOLE = 'Whole slice'
OUTSIDE_COLOUR = '#E6DFCF'                    # neutral, apart from the inactive grey (#228 D2, maintainer's decision)


def _check_regions(data: dict) -> None:
    """Core's listing regions: each NUM keyword's values and cells, adding up to the active cells; null needs a
    reason. An older Core gives none (`regions_given` False)."""
    data['regions_given'] = 'regions' in data
    if not data['regions_given']:
        return
    regs = data['regions']
    if regs is None:
        _require(isinstance(data.get('regions_reason'), str), 'null regions need a reason')
        return
    active = data['grid']['active_cells']
    _require(isinstance(regs, list) and all(
        isinstance(r, dict) and isinstance(r.get('keyword'), str) and r['keyword'].endswith('NUM')
        and isinstance(r.get('values'), list) and r['values']
        and all(isinstance(v, dict) and type(v.get('value')) is int and type(v.get('cells')) is int and v['cells'] > 0
                for v in r['values'])
        and sum(v['cells'] for v in r['values']) == active for r in regs),
        'regions must be NUM keywords, each with {value, cells} adding up to the active cells')


def _check_region(data: dict, region) -> int:
    """A region slice's echo and outside count, as asked; a whole slice has neither. The cells outside it."""
    st = data['stats']
    if region is None:
        _require('region' not in data and 'outside_region' not in (st if isinstance(st, dict) else {}),
                 'a region in the answer that was not asked for')
        return 0
    kw, value = region
    r = data.get('region')
    _require(isinstance(r, dict) and r.get('keyword') == kw and r.get('value') == value
             and type(r.get('cells_in_slice')) is int, f'region mismatch (expected {kw} {value})')
    _require(isinstance(st, dict) and type(st.get('outside_region')) is int and st['outside_region'] >= 0
             and type(st.get('count')) is int and type(st.get('non_finite')) is int
             and st['count'] + st['non_finite'] == r['cells_in_slice'],
             "stats must count the region's cells in the slice and those outside it")
    return st['outside_region']


def region_choices(data: dict) -> list[tuple[str, tuple | None]]:
    """The selector (#228 D1): "Whole slice", then one choice per keyword and value with its cells, in Core's order."""
    out = [(WHOLE, None)]
    for r in data.get('regions') or []:
        for v in r['values']:
            cells = f"{v['cells']:,} cell" + ('' if v['cells'] == 1 else 's')
            out.append((f"{r['keyword']} {v['value']} ({cells})", (r['keyword'], v['value'])))
    return out


def regions_off(data: dict) -> str:
    """Why the selector is off (#228 D5), or '' when Core lists regions."""
    if not data.get('regions_given'):
        return NO_REGIONS_FIELD
    if data['regions'] is None:
        return f"No regions: {data.get('regions_reason') or 'no reason given'}"
    if not data['regions']:
        return "No regions: the run's INIT file has no NUM keyword"
    return ''


def mark_outside(data: dict, whole: dict) -> dict:
    """Which of a region slice's null cells are outside the region (#228 D2): those with a value in Core's whole slice
    of the same step, keyword and plane. Checked: the same slice, the same values where the region has one, the same
    inactive cells, and no more outside than Core counts. Sets data['outside'] (rows x columns of booleans)."""
    _require(whole['step'] == data['step'] and whole['keyword'] == data['keyword'] and whole['slice'] == data['slice']
             and whole['stats']['inactive'] == data['stats']['inactive'],
             'the whole slice must be the same step, keyword and plane')
    outside = []
    for rr, rw in zip(data['values'], whole['values']):
        for a, b in zip(rr, rw):
            _require(a is None or a == b, 'the region slice and the whole slice disagree on a value')
        outside.append([a is None and b is not None for a, b in zip(rr, rw)])
    _require(sum(map(sum, outside)) <= data['stats']['outside_region'],
             'more cells outside the region than Core counts')
    data['outside'] = outside
    return data


def region_label(data: dict) -> str:
    r = data.get('region')
    return f"{r['keyword']} {r['value']}" if r else ''


def region_text(data: dict) -> str:
    """The Slice row's addition (#228 D3), from Core's region and stats.outside_region; '' for a whole slice."""
    r = data.get('region')
    if not r:
        return ''
    n, out = r['cells_in_slice'], data['stats']['outside_region']
    cells = 'no cell of it in this slice' if not n else f"{n:,} cell{'' if n == 1 else 's'} in this slice"
    return f"within {region_label(data)}: {cells}, {out:,} active outside"


# ---- the geo model's QC findings (#231, agugun/arsnt#578)
NO_QC_FIELD = "This Core doesn't give the geo model's QC findings (agugun/arsnt#578)."
QC_COLOURS = {'fail': '#E03131', 'warn': '#F59F00'}          # #231 D1 (maintainer's decision): red fail, amber warn


def _check_qc(g: dict) -> None:
    """Core's geo.qc: warn and fail findings, each naming cells (#497's {count, ijk, truncated}, inside the grid)
    or layers; null needs qc_reason. An older Core gives none (`qc_given` False)."""
    g['qc_given'] = 'qc' in g
    if not g['qc_given']:
        return
    qc = g['qc']
    if qc is None:
        _require(isinstance(g.get('qc_reason'), str), 'a null geo qc needs a reason')
        return
    nx, ny, nz = g['run_dims']
    findings = qc.get('findings') if isinstance(qc, dict) else None
    _require(isinstance(qc, dict) and isinstance(qc.get('file'), dict) and isinstance(qc['file'].get('path'), str)
             and type(qc.get('findings_total')) is int and isinstance(findings, list)
             and qc['findings_total'] >= len(findings), 'geo qc must give its file, findings_total and findings')
    for f in findings:
        _require(isinstance(f, dict), 'a geo qc finding must be an object')
        cells, layers = f.get('cells'), f.get('layers')
        _require(f.get('status') in QC_COLOURS
                 and all(isinstance(f.get(k), str) for k in ('area', 'check', 'detail'))
                 and (cells is not None or layers is not None), 'a geo qc finding must be warn or fail and name '
                                                                 'cells or layers')
        if cells is not None:
            ijk = cells.get('ijk') if isinstance(cells, dict) else None
            _require(_cells(ijk) and type(cells.get('count')) is int and cells['count'] >= len(ijk)
                     and isinstance(cells.get('truncated'), bool)
                     and all(i <= nx and j <= ny and k <= nz for i, j, k in ijk),
                     "a geo qc finding's cells must be inside the grid, with count and truncated")
        if layers is not None:
            _require(isinstance(layers, list) and layers and all(type(k) is int and 1 <= k <= nz for k in layers),
                     "a geo qc finding's layers must be inside the grid")


def _qc(listing: dict | None) -> dict | None:
    g = ((listing or {}).get('geo_link') or {}).get('geo')
    return g.get('qc') if g and g.get('qc_given') else None


def qc_off(listing: dict) -> str:
    """Why there are no QC marks (#231 D5), or '' when Core gives findings."""
    link = listing.get('geo_link')
    if link is None:
        return NO_QC_FIELD
    g = link['geo']
    if g is None:
        return f"No geo model: {link['reason']}"
    if not g.get('qc_given'):
        return NO_QC_FIELD
    if g['qc'] is None:
        return f"Not given by Core: {g.get('qc_reason') or 'no reason given'}"
    return ''


def _in_slice(f: dict, sl: dict) -> list[tuple[int, int]]:
    """The (column, row) of the slice's cells a finding names: its listed cells in the plane, and for a layer
    finding the whole layer slice, or that K row of a row or column slice."""
    axis, index = sl['axis'], sl['index']
    col_of, row_of = 'IJK'.index(sl['columns']), 'IJK'.index(sl['rows'])
    at = 'IJK'.index(AXES[axis])
    pts = [(c[col_of], c[row_of]) for c in (f.get('cells') or {}).get('ijk', []) if c[at] == index]
    n_rows, n_cols = sl['shape']
    for k in f.get('layers') or []:
        if axis == 'layer' and k == index:
            pts += [(c, r) for r in range(1, n_rows + 1) for c in range(1, n_cols + 1)]
        elif axis != 'layer':
            pts += [(c, k) for c in range(1, n_cols + 1)]
    return list(dict.fromkeys(pts))


def qc_finding_text(f: dict) -> str:
    return f"{f['status']} · {f['area']}: {f['check']}"


def qc_at(listing: dict, ijk) -> list[dict]:
    """Core's findings naming the cell (I, J, K): by its listed cells or its layer (#231 D3)."""
    qc = _qc(listing)
    cell = [int(n) for n in ijk]
    return [f for f in (qc or {}).get('findings', [])
            if cell in (f.get('cells') or {}).get('ijk', []) or cell[2] in (f.get('layers') or [])]


def qc_text(listing: dict, data: dict | None) -> str:
    """The "Geo QC findings" row (#231 D2, D4): Core's count, then each finding with what of it is in this slice."""
    off = qc_off(listing)
    if off:
        return off
    qc = _qc(listing)
    lines = [f"{len(qc['findings'])} of {qc['findings_total']} findings in the geo model's QC summary"]
    for f in qc['findings']:
        parts = []
        cells = f.get('cells')
        if cells:
            here = len(_in_slice({'cells': cells}, data['slice'])) if data else None
            parts.append(f"{here} of {len(cells['ijk']):,} listed cells in this slice" if here is not None
                         else f"{len(cells['ijk']):,} listed cells")
            if cells['truncated']:
                parts.append(f"{len(cells['ijk']):,} of {cells['count']:,} cells listed by the QC: only those are "
                             'marked')
        if f.get('layers'):
            parts.append('layer K ' + ', '.join(map(str, f['layers'])))
        lines.append(f"{qc_finding_text(f)} — {'; '.join(parts)}")
    return '\n'.join(lines)


def qc_traces(listing: dict, data: dict) -> list[dict]:
    """Core's findings marked in their cells of the slice: outline squares, amber for warn under red for fail
    (#231 D1). Role "skip": a click still pins the cell."""
    qc = _qc(listing)
    if not qc:
        return []
    traces = []
    for status in ('warn', 'fail'):
        pts = list(dict.fromkeys(p for f in qc['findings'] if f['status'] == status
                                 for p in _in_slice(f, data['slice'])))
        if pts:
            traces.append({'type': 'scatter', 'mode': 'markers', 'x': [p[0] for p in pts], 'y': [p[1] for p in pts],
                           'showlegend': False, 'hoverinfo': 'skip',
                           'marker': {'symbol': 'square-open', 'size': 18, 'color': QC_COLOURS[status]},
                           'meta': {'role': 'skip', 'qc': status}})
    return traces


def unit_text(data: dict) -> str:
    if data.get('unit'):
        return f"{data['unit']} ({data.get('convention') or 'convention not named'})"
    return f"unit not given: {data.get('reason') or 'no reason given'}"


def step_text(step: dict) -> str:
    days = step.get('elapsed_days')
    return ' · '.join([f"step {step['index']}", step.get('date') or 'no date',
                       f'{days:g} days' if days is not None else 'elapsed days not recorded'])


def figure(data: dict) -> dict:
    """The slice as a heatmap on cell-index axes; inactive cells under it in grey, saying so on hover."""
    sl, st = data['slice'], data['stats']
    rows, cols = sl['rows'], sl['columns']
    values = data['values']
    n_rows, n_cols = sl['shape']
    x = list(range(1, n_cols + 1))
    y = list(range(1, n_rows + 1))
    unit = data.get('unit')
    title = f"{data['keyword']} ({unit})" if unit else data['keyword']
    traces = []
    outside = data.get('outside') or [[False] * n_cols for _ in range(n_rows)]
    what = 'inactive cell' if not st['non_finite'] else 'inactive cell or value not finite'
    if st['inactive']:
        # which nulls are inactive and which non-finite the answer doesn't say per cell: null cells are grey, named
        # by what the slice holds
        traces.append({'type': 'heatmap', 'x': x, 'y': y, 'showscale': False,
                       'z': [[0 if v is None and not o else None for v, o in zip(r, orow)]
                             for r, orow in zip(values, outside)],
                       'colorscale': [[0, INACTIVE_GREY], [1, INACTIVE_GREY]], 'zmin': 0, 'zmax': 1,
                       'hovertemplate': f'{what}<extra></extra>', 'meta': {'role': 'inactive'}})
    if any(map(any, outside)):                  # #228 D2: outside the region, neutral, apart from inactive cells
        traces.append({'type': 'heatmap', 'x': x, 'y': y, 'showscale': False,
                       'z': [[0 if o else None for o in orow] for orow in outside],
                       'colorscale': [[0, OUTSIDE_COLOUR], [1, OUTSIDE_COLOUR]], 'zmin': 0, 'zmax': 1,
                       'hovertemplate': f'outside {region_label(data)}<extra></extra>', 'meta': {'role': 'outside'}})
        for name, colour, shown_ in ((f'Outside {region_label(data)}', OUTSIDE_COLOUR, True),
                                     (what[0].upper() + what[1:], INACTIVE_GREY, st['inactive'] > 0)):
            if shown_:                          # legend entries only: no points
                traces.append({'type': 'scatter', 'mode': 'markers', 'x': [], 'y': [], 'name': name,
                               'marker': {'color': colour}, 'hoverinfo': 'skip', 'meta': {'role': 'skip'}})
    if st['count']:
        traces.append({'type': 'heatmap', 'x': x, 'y': y, 'z': values, 'zmin': st['min'], 'zmax': st['max'],
                       'colorscale': 'Viridis', 'colorbar': {'title': {'text': title}}, 'meta': {'role': 'state'}})
    yaxis = {'title': {'text': rows}, 'autorange': 'reversed'}      # J and K grow downwards, as in Core's views
    within = f" · within {region_label(data)}" if data.get('region') else ''
    return {'data': traces,
            'layout': {'title': {'text': f"{data['keyword']} · {step_text(data['step'])} · "
                                         f"{AXIS_LABELS[sl['axis']].split()[0]} {sl['index']}{within}"},
                       'xaxis': {'title': {'text': cols}}, 'yaxis': yaxis}}
