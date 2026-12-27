"""Presentation-only reader for Core's declared restart state slices (#219, agugun/arsnt#546).

Core's ``arsnt results state <run_id> --json`` lists a run's report steps and cell keywords, and with
``--step N --kw NAME --layer K | --row J | --column I`` gives one keyword at one step as a slice of global cells
(inactive cells null), with its stats and its Eclipse-convention unit. This module validates both answers strictly
and turns a slice into a NativePlotCanvas figure. It computes nothing: the colour range is the slice's own min and
max as Core gives them (#219: per-slice range, maintainer's decision), and no value is derived.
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


def check_state_declaration(contract: dict) -> None:
    """Core declares `results state` as #546 does; an older Core raises NotDeclared."""
    if not isinstance(contract, dict):
        raise ValueError('Invalid or unsupported restart state: contract is not a JSON object')
    command = (contract.get('commands') or {}).get(COMMAND)
    if command is None:
        raise NotDeclared(NOT_DECLARED)
    fields = command.get('json') if isinstance(command, dict) else None
    _require(isinstance(command, dict) and command.get('args') == ARGS and isinstance(fields, list)
             and all(isinstance(f, str) for f in fields) and REQUIRED_FIELDS <= set(fields),
             'command declaration')


def _file(f) -> bool:
    return (isinstance(f, dict) and isinstance(f.get('path'), str) and type(f.get('size_bytes')) is int
            and isinstance(f.get('modified'), str))


def _common(stdout: str, code: int, run_id: int, stderr: str) -> dict:
    if code != 0:
        raise ValueError(f'Core refused the restart state (exit {code}): '
                         f'{stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported restart state: malformed JSON ({exc})') from None
    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    run = data['run']
    _require(isinstance(run, dict) and type(run.get('id')) is int and run['id'] == run_id,
             f'run id mismatch (expected {run_id})')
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


def parse_listing(stdout: str, code: int, run_id: int, stderr: str = '') -> dict:
    """The run's report steps and the cell keywords at each, and Core's link to its geo model (#222, as `geo_link`)."""
    data = _common(stdout, code, run_id, stderr)
    steps = data.get('steps')
    _require(isinstance(steps, list) and all(_step(s) and isinstance(s.get('keywords'), list)
                                             and all(isinstance(k, str) for k in s['keywords']) for s in steps),
             'steps must be a list of {index, date, elapsed_days, keywords}')
    data['geo_link'] = _geo_link(data)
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
                stderr: str = '') -> dict:
    """One keyword at one step on one layer, row or column, as asked; its shape, nulls and stats checked."""
    data = _common(stdout, code, run_id, stderr)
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
    _require(isinstance(st, dict) and type(st.get('count')) is int and type(st.get('inactive')) is int
             and type(st.get('non_finite')) is int and st['count'] == len(shown)
             and st['inactive'] + st['non_finite'] == nulls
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
    if st['inactive']:
        # which nulls are inactive and which non-finite the answer doesn't say per cell: null cells are grey, named
        # by what the slice holds
        what = 'inactive cell' if not st['non_finite'] else 'inactive cell or value not finite'
        traces.append({'type': 'heatmap', 'x': x, 'y': y, 'showscale': False,
                       'z': [[0 if v is None else None for v in r] for r in values],
                       'colorscale': [[0, INACTIVE_GREY], [1, INACTIVE_GREY]], 'zmin': 0, 'zmax': 1,
                       'hovertemplate': f'{what}<extra></extra>', 'meta': {'role': 'inactive'}})
    if st['count']:
        traces.append({'type': 'heatmap', 'x': x, 'y': y, 'z': values, 'zmin': st['min'], 'zmax': st['max'],
                       'colorscale': 'Viridis', 'colorbar': {'title': {'text': title}}, 'meta': {'role': 'state'}})
    yaxis = {'title': {'text': rows}, 'autorange': 'reversed'}      # J and K grow downwards, as in Core's views
    return {'data': traces,
            'layout': {'title': {'text': f"{data['keyword']} · {step_text(data['step'])} · "
                                         f"{AXIS_LABELS[sl['axis']].split()[0]} {sl['index']}"},
                       'xaxis': {'title': {'text': cols}}, 'yaxis': yaxis}}
