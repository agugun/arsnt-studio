"""Presentation-only reader for a deck's fluids in place and regions by zone and by layer (#304, agugun/arsnt#757).

Core's ``arsnt deck init-zones <deck_id> --json`` sums the initialization view's cells. This module checks the answer
and turns it into a bar plot, table rows and CSV. It computes and judges nothing.
"""
from __future__ import annotations

import json

from .init_data import _csv
from .sim_state_data import NotDeclared, _no_constant, _num, _strict_float

COMMAND = 'deck init-zones'
ARGS = '<deck_id> --json'
REQUIRED_FIELDS = frozenset({'deck', 'view_sha256', 'view_current', 'view_not_current_reason', 'grid', 'unit_system',
                             'geo_version_id', 'basis', 'components', 'region_arrays', 'zones', 'layers'})
NOT_DECLARED = ('This Core does not give fluids in place by zone and by layer (arsnt deck init-zones). '
                'Update Core to see them here.')
GROUPS = {'zones': 'Zones', 'layers': 'Layers'}
PORE_VOLUME = 'pore_volume'
MAX_LABELS = 24


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported zones and layers: {message}')


def check_zones_declaration(contract: dict) -> None:
    """Core declares `deck init-zones` as #757 does; an older Core raises NotDeclared."""
    _require(isinstance(contract, dict), 'contract is not a JSON object')
    command = (contract.get('commands') or {}).get(COMMAND)
    if command is None:
        raise NotDeclared(NOT_DECLARED)
    fields = command.get('json') if isinstance(command, dict) else None
    _require(isinstance(command, dict) and command.get('args') == ARGS and isinstance(fields, list)
             and all(isinstance(f, str) for f in fields) and REQUIRED_FIELDS <= set(fields), 'command declaration')


def _count(v) -> bool:
    return type(v) is int and v >= 0


def _check_row(row, by: str, components: list[str], arrays: list[str], nz: int) -> None:
    _require(isinstance(row, dict) and _count(row.get('first')) and _count(row.get('last'))
             and 1 <= row['first'] <= row['last'] <= nz, f'{by} rows need first and last layers within the grid')
    _require(by != 'zones' or isinstance(row.get('zone'), str), 'a zone needs its name')
    _require(_count(row.get('cells')) and _num(row.get(PORE_VOLUME)), f'{by} rows need cells and pore_volume')
    fluids, regions = row.get('fluids'), row.get('regions')
    _require(isinstance(fluids, dict) and all(c in fluids and (fluids[c] is None or _num(fluids[c]))
                                              for c in components), f'{by} rows need each component')
    _require(isinstance(regions, dict) and all(
        isinstance(regions.get(a), list) and all(isinstance(v, dict) and type(v.get('value')) is int
                                                 and _count(v.get('cells')) and _num(v.get(PORE_VOLUME))
                                                 for v in regions[a]) for a in arrays),
             f'{by} rows need each region array')


def parse_zones(stdout: str, code: int, deck_id: int, stderr: str = '') -> dict:
    if code != 0:
        raise ValueError(f'Core refused the zones and layers (exit {code}): '
                         f'{stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported zones and layers: malformed JSON ({exc})') from None
    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    deck, why = data['deck'], data['view_not_current_reason']
    _require(isinstance(deck, dict) and deck.get('id') == deck_id and isinstance(deck.get('name'), str),
             f'deck id mismatch (expected {deck_id})')
    _require(isinstance(data['view_sha256'], str) and data['view_sha256'], 'view_sha256')
    _require(data['view_current'] in (True, False, None) and (why is None or isinstance(why, str)),
             'view_current must be true, false or null, with its reason')
    dims = data['grid'].get('dims') if isinstance(data['grid'], dict) else None
    _require(isinstance(dims, list) and len(dims) == 3 and all(type(n) is int and n > 0 for n in dims),
             'grid must have dims [nx, ny, nz]')
    for name, key in (('components', 'component'), ('region_arrays', 'array')):
        _require(isinstance(data[name], list) and all(isinstance(c, dict) and isinstance(c.get(key), str)
                                                      for c in data[name]), f'{name} must be a list of objects')
    components = [c['component'] for c in data['components']]
    arrays = [a['array'] for a in data['region_arrays']]
    for by in GROUPS:
        block = data[by]
        _require(isinstance(block, dict) and block.get('status') in ('available', 'not_available')
                 and isinstance(block.get('rows'), list), f'{by} must have a status and rows')
        for row in block['rows']:
            _check_row(row, by, components, arrays, dims[2])
    return data


def quantities(data: dict) -> list[tuple[str, str]]:
    """What can be plotted: the pore volume, then each component Core evaluated."""
    return [(PORE_VOLUME, 'Pore volume')] + [
        (c['component'], c['component'].replace('_', ' ').capitalize()) for c in data['components']
        if c.get('status') == 'evaluated']


def _unit(data: dict, quantity: str) -> str:
    if quantity == PORE_VOLUME:                # Core names the array and gives no unit for it
        return 'RPORV'
    return next((c.get('unit') for c in data['components'] if c['component'] == quantity), None) or 'unit not given'


def _value(row: dict, quantity: str):
    return row[PORE_VOLUME] if quantity == PORE_VOLUME else row['fluids'][quantity]


def label(row: dict, by: str) -> str:
    return row['zone'] if by == 'zones' else str(row['first'])


def group_figure(data: dict, by: str, quantity: str) -> dict | None:
    """One bar per zone or layer, the top one first; None without rows."""
    rows = data[by]['rows']
    if not rows:
        return None
    every = -(-len(rows) // MAX_LABELS)
    ticks = list(range(0, len(rows), every))
    name = dict(quantities(data)).get(quantity, quantity)
    return {
        'data': [{'type': 'bar', 'x': list(range(len(rows))), 'width': 0.8, 'y': [_value(r, quantity) for r in rows],
                  'name': name, 'showlegend': False, 'marker': {'color': '#1F77B4'},
                  'meta': {'role': 'init_zones', 'by': by, 'quantity': quantity,
                           'labels': [label(r, by) for r in rows]}}],
        'layout': {'title': {'text': f"{data['deck']['name']} — {name.lower()} by "
                                     f"{'zone' if by == 'zones' else 'layer'}, {_unit(data, quantity)} (Core)"},
                   'xaxis': {'title': {'text': 'Zone, top first' if by == 'zones' else 'Layer K, top first'},
                             'range': [-0.6, len(rows) - 0.4], 'tickvals': ticks,
                             'ticktext': [label(rows[i], by) for i in ticks]},
                   'yaxis': {'title': {'text': ''}}}}    # the unit is in the title: it would cover the tick labels


def note(data: dict, by: str) -> str:
    """Whether the view still is the deck's, why there are no zones, and what Core didn't evaluate."""
    parts = []
    if data['view_current'] is False:
        parts.append('the deck as it was: ' + (data['view_not_current_reason'] or 'no reason given')
                     + f". Make the view again: arsnt deck init {data['deck']['id']}")
    if data['zones']['status'] != 'available':
        parts.append(f"no zones: {data['zones'].get('reason') or 'no reason given'}")
    parts += [f"{c['component']} not evaluated: {c.get('reason') or 'no reason given'}" for c in data['components']
              if c.get('status') != 'evaluated']
    parts += [f"{a['array']} {a['note']}" for a in data['region_arrays'] if a.get('note')]
    if not data[by]['rows'] and data[by]['status'] == 'available':
        parts.append(f'{by}: no rows')
    return '; '.join(parts)


def fluid_table(data: dict, by: str) -> tuple[list[str], list[list]]:
    """Headers and rows: the zone or layer, its layers, cells, pore volume and components; Core's sum last."""
    names = [c['component'] for c in data['components']]
    headers = ['Zone' if by == 'zones' else 'Layer', 'First Layer', 'Last Layer', 'Cells', 'Pore Volume',
               *[f"{n} ({_unit(data, n)})" for n in names]]
    rows = [[label(r, by), r['first'], r['last'], r['cells'], r[PORE_VOLUME], *[r['fluids'][n] for n in names]]
            for r in data[by]['rows']]
    total = data[by].get('sum')
    if rows and isinstance(total, dict):
        fluids = total.get('fluids') or {}
        rows.append(['Sum', None, None, total.get('cells'), total.get(PORE_VOLUME), *[fluids.get(n) for n in names]])
    return headers, rows


def region_table(data: dict, by: str) -> tuple[list[str], list[list]]:
    """Headers and rows: each region number in each zone or layer."""
    return (['Zone' if by == 'zones' else 'Layer', 'Array', 'Region', 'Cells', 'Pore Volume'],
            [[label(r, by), a['array'], v['value'], v['cells'], v[PORE_VOLUME]]
             for r in data[by]['rows'] for a in data['region_arrays'] for v in r['regions'][a['array']]])


def export_csv(data: dict, table) -> str:
    """fluid_table or region_table for the zones, if any, and the layers, told apart in the first column."""
    rows, headers = [], []
    for by in GROUPS:
        headers, found = table(data, by)
        rows += [[by, *r] for r in found]
    if not rows:
        raise ValueError('No zones or layers available for CSV export.')
    return _csv(['Grouped By', 'Name', *headers[1:]], rows)
