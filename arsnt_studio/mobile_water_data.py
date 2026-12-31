"""Presentation-only reader for the mobile water above the OWC in a deck's initial state (#306, agugun/arsnt#766).

Core's ``arsnt deck init-mobile-water <deck_id> --json`` counts the cells. This module checks the answer and turns it
into a plot by depth, table rows and CSV. It computes and judges nothing.
"""
from __future__ import annotations

import json

from .init_data import _csv
from .sim_state_data import NotDeclared, _no_constant, _num, _strict_float

COMMAND = 'deck init-mobile-water'
ARGS = '<deck_id> --json'
REQUIRED_FIELDS = frozenset({'deck', 'view_sha256', 'view_current', 'view_not_current_reason', 'grid', 'unit_system',
                             'units', 'pore_volume', 'endpoint_scaling', 'swcr_source', 'saturation_tolerance',
                             'judged', 'note', 'regions'})
NOT_DECLARED = ('This Core does not give the mobile water above the OWC (arsnt deck init-mobile-water). '
                'Update Core to see it here.')
PARTS = (('above', 'Above the OWC', '#9ECAE1'), ('mobile', 'With mobile water', '#1F77B4'))
SOURCES = {'tables': 'the stored saturation tables', 'init': "Flow's own per cell (end-point scaling is on)"}


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported mobile water: {message}')


def check_mobile_water_declaration(contract: dict) -> None:
    """Core declares `deck init-mobile-water` as #766 does; an older Core raises NotDeclared."""
    _require(isinstance(contract, dict), 'contract is not a JSON object')
    command = (contract.get('commands') or {}).get(COMMAND)
    if command is None:
        raise NotDeclared(NOT_DECLARED)
    fields = command.get('json') if isinstance(command, dict) else None
    _require(isinstance(command, dict) and command.get('args') == ARGS and isinstance(fields, list)
             and all(isinstance(f, str) for f in fields) and REQUIRED_FIELDS <= set(fields), 'command declaration')


def _sums(d) -> bool:
    return isinstance(d, dict) and type(d.get('cells')) is int and _num(d.get('pore_volume'))


def _check_region(r) -> None:
    _require(isinstance(r, dict) and type(r.get('eqlnum')) is int and type(r.get('cells')) is int
             and r.get('status') in ('available', 'not_evaluated')
             and (r.get('owc_depth') is None or _num(r['owc_depth'])),
             'regions need eqlnum, cells, status and owc_depth')
    if r['status'] != 'available':
        _require(isinstance(r.get('reason'), str), 'a region not evaluated needs its reason')
        return
    _require(all(_sums(r.get(k)) for k, _, _ in PARTS) and type(r.get('unknown_cells')) is int,
             'regions need above, mobile and unknown_cells')
    for k in ('shallowest_depth', 'height_above_owc', 'max_excess'):
        _require(k in r and (r[k] is None or _num(r[k])), f'{k} must be a number or null')
    ends = r.get('swcr')
    _require(ends is None or (isinstance(ends, dict) and _num(ends.get('min')) and _num(ends.get('max'))),
             'swcr must be null or min and max')
    _require(isinstance(r.get('bins'), list) and all(
        isinstance(b, dict) and _num(b.get('top')) and _num(b.get('bottom'))
        and all(_sums(b.get(k)) for k, _, _ in PARTS)
        for b in r['bins']), 'bins need top, bottom, above and mobile')


def parse_mobile_water(stdout: str, code: int, deck_id: int, stderr: str = '') -> dict:
    if code != 0:
        raise ValueError(f'Core refused the mobile water (exit {code}): '
                         f'{stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported mobile water: malformed JSON ({exc})') from None
    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    deck, why = data['deck'], data['view_not_current_reason']
    _require(isinstance(deck, dict) and deck.get('id') == deck_id and isinstance(deck.get('name'), str),
             f'deck id mismatch (expected {deck_id})')
    _require(isinstance(data['view_sha256'], str) and data['view_sha256'], 'view_sha256')
    _require(data['view_current'] in (True, False, None) and (why is None or isinstance(why, str)),
             'view_current must be true, false or null, with its reason')
    _require(isinstance(data['units'], dict) and isinstance(data['note'], str), 'units and note')
    _require(isinstance(data['regions'], list), 'regions must be a list')
    for r in data['regions']:
        _check_region(r)
    return data


def region(data: dict, eqlnum: int | None) -> dict | None:
    return next((r for r in data['regions'] if r['eqlnum'] == eqlnum), None)


def depth_figure(data: dict, eqlnum: int | None) -> dict | None:
    """One region: the pore volume above the OWC per depth bin and the part with mobile water, depth down, with the
    OWC. None when the region has no bin."""
    r = region(data, eqlnum)
    if r is None or r['status'] != 'available' or not r['bins']:
        return None
    owc, unit = r['owc_depth'], data['units'].get('depth') or 'unit not given'
    traces = [{'type': 'scatter', 'mode': 'lines+markers', 'x': [b[k]['pore_volume'] for b in r['bins']],
               'y': [(b['top'] + b['bottom']) / 2 for b in r['bins']], 'name': name, 'showlegend': True,
               'line': {'color': color, 'width': 2}, 'meta': {'role': 'mobile_water', 'quantity': k, 'eqlnum': eqlnum}}
              for k, name, color in PARTS]
    depths = [owc, *(b['top'] for b in r['bins']), *(b['bottom'] for b in r['bins'])]
    pad = (max(depths) - min(depths)) * 0.03 or 1.0
    return {'data': traces, 'layout': {
        'title': {'text': f"EQLNUM {eqlnum} — pore volume above the OWC by depth, not judged (Core)"},
        'xaxis': {'title': {'text': f"Pore volume per bin ({data['pore_volume']})"}},
        'yaxis': {'title': {'text': f'Depth ({unit})'}, 'range': [max(depths) + pad, min(depths) - pad]},
        'shapes': [{'type': 'line', 'xref': 'x domain', 'x0': 0, 'x1': 1, 'yref': 'y', 'y0': owc, 'y1': owc,
                    'line': {'color': '#1F77B4', 'dash': 'dash', 'width': 1.2}}],
        'annotations': [{'xref': 'x domain', 'x': 0.01, 'xanchor': 'left', 'yref': 'y', 'y': owc,
                         'text': f'OWC {owc:.6g}', 'showarrow': False, 'font': {'size': 9, 'color': '#1F77B4'}}]}}


def note(data: dict, eqlnum: int | None) -> str:
    """Whether the view still is the deck's, why the region isn't evaluated, and Core's note."""
    parts = []
    if data['view_current'] is False:
        parts.append('the deck as it was: ' + (data['view_not_current_reason'] or 'no reason given')
                     + f". Make the view again: arsnt deck init {data['deck']['id']}")
    r = region(data, eqlnum)
    if r is not None and r['status'] != 'available':
        return '; '.join([*parts, f"not evaluated: {r['reason']}"])
    if r is not None and r['unknown_cells']:
        parts.append(f"{r['unknown_cells']} cells with no finite saturation, not counted as mobile")
    if r is not None and r.get('bins_reason'):
        parts.append(f"no depth bins: {r['bins_reason']}")
    if data['swcr_source']:
        parts.append(f"critical water saturation from {SOURCES.get(data['swcr_source'], data['swcr_source'])}")
    return '; '.join([*parts, data['note']])


def table(data: dict) -> tuple[list[str], list[list]]:
    """Headers and one row per region; a region not evaluated has its reason last."""
    unit = data['units'].get('depth') or 'unit not given'
    headers = ['EQLNUM', 'Status', f'OWC ({unit})', 'Cells', 'Cells Above OWC', 'Pore Volume Above OWC',
               'Cells With Mobile Water', 'Pore Volume With Mobile Water', f'Shallowest ({unit})',
               f'Height Above OWC ({unit})', 'Highest SWAT - SWCR', 'SWCR Min', 'SWCR Max', 'Unknown Cells', 'Reason']
    rows = []
    for r in data['regions']:
        sums = [(r.get(k) or {}).get(x) for k, _, _ in PARTS for x in ('cells', 'pore_volume')]
        ends = r.get('swcr') or {}
        rows.append([r['eqlnum'], r['status'].replace('_', ' '), r['owc_depth'], r['cells'], *sums,
                     r.get('shallowest_depth'), r.get('height_above_owc'), r.get('max_excess'), ends.get('min'),
                     ends.get('max'), r.get('unknown_cells'), r.get('reason')])
    return headers, rows


def export_csv(data: dict) -> str:
    """The regions, then the depth bins, told apart in the first column."""
    headers, rows = table(data)
    if not rows:
        raise ValueError('No equilibration region available for CSV export.')
    n = len(headers)
    out = [['region', None, None, *r] for r in rows]
    for r in data['regions']:
        for b in r.get('bins') or []:
            line = [None] * n
            line[0] = r['eqlnum']
            line[4:8] = [b[k][x] for k, _, _ in PARTS for x in ('cells', 'pore_volume')]
            out.append(['depth bin', b['top'], b['bottom'], *line])
    return _csv(['Row', 'Bin Top', 'Bin Bottom', *headers], out)
