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
    """The run's report steps and the cell keywords at each."""
    data = _common(stdout, code, run_id, stderr)
    steps = data.get('steps')
    _require(isinstance(steps, list) and all(_step(s) and isinstance(s.get('keywords'), list)
                                             and all(isinstance(k, str) for k in s['keywords']) for s in steps),
             'steps must be a list of {index, date, elapsed_days, keywords}')
    return data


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
    return data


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
