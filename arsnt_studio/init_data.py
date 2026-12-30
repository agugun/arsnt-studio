"""Presentation-only reader and figure projection for Core's declared init/FIP QA/QC dataset v1 (#173).

All deck metadata, component revisions, stored init_view.json fluids-in-place, checks, and
hash-bound init_review acceptance states come from Core's ``arsnt deck qc-data <deck_id> --json``
transport (agugun/arsnt#522). This module validates the transport strictly and projects stored
FIP metrics onto NativePlotCanvas figures without duplicating engineering calculations.
"""
from __future__ import annotations

import json
import math

SCHEMA = {'name': 'arsnt.init_qc_dataset', 'version': 1}
REQUIRED_FIELDS = frozenset({
    'schema', 'deck', 'components', 'stored_source_fingerprint', 'init_view',
    'init_review', 'counts', 'scope_gaps', 'acceptance_gate',
})
FIELD_FIP_KEYS = (
    ('FOIP', 'Oil in place (FOIP)', '#2CA02C'),
    ('FGIP', 'Gas in place (FGIP)', '#D62728'),
    ('FWIP', 'Water in place (FWIP)', '#1F77B4'),
)
REGION_FIP_KEYS = (
    ('ROIP', 'Oil (ROIP)', '#2CA02C'),
    ('RGIP', 'Gas (RGIP)', '#D62728'),
    ('RWIP', 'Water (RWIP)', '#1F77B4'),
)


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported initialization QA/QC: {message}')


def _no_constant(token: str):
    raise ValueError(f'non-finite JSON constant {token!r}')


def _strict_float(token: str) -> float:
    val = float(token)
    if not math.isfinite(val):
        raise ValueError(f'non-finite float {token!r}')
    return val


def _is_schema(value) -> bool:
    return isinstance(value, dict) and value == SCHEMA and type(value.get('version')) is int


def check_declaration(contract: dict) -> None:
    """Verify Core declares the supported ``deck qc-data`` command and v1 dataset schema."""
    if not isinstance(contract, dict):
        raise ValueError('Invalid or unsupported initialization QA/QC: contract is not a JSON object')
    command = (contract.get('commands') or {}).get('deck qc-data')
    if not isinstance(command, dict):
        raise ValueError(
            'This Core does not declare stored initialization QA/QC (arsnt deck qc-data). '
            'Update Core to inspect initialization and FIP datasets natively.'
        )
    fields = command.get('json')
    _require(
        _is_schema(command.get('dataset_schema'))
        and command.get('args') == '<deck_id> --json'
        and isinstance(fields, list)
        and all(isinstance(f, str) for f in fields)
        and REQUIRED_FIELDS <= set(fields),
        'command declaration',
    )


def parse_dataset(stdout: str, code: int, deck_id: int, stderr: str = '') -> dict:
    """Validate and return a parsed ``arsnt.init_qc_dataset`` v1 payload from Core stdout."""
    if code != 0:
        diag = stderr.strip()[:1500] or 'no diagnostic returned'
        raise ValueError(f'Core refused initialization QA/QC (exit {code}): {diag}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported initialization QA/QC: malformed JSON ({exc})') from None

    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    _require(_is_schema(data.get('schema')), 'unsupported schema or version')

    deck = data.get('deck')
    _require(isinstance(deck, dict), 'deck must be an object')
    _require(type(deck.get('id')) is int and deck['id'] == deck_id,
             f'deck id mismatch (expected {deck_id})')
    _require(isinstance(deck.get('name'), str) and bool(deck['name'].strip()), 'missing deck name')

    comps = data.get('components')
    _require(isinstance(comps, list) and all(isinstance(c, dict) for c in comps),
             'components must be a list of objects')

    fp = data.get('stored_source_fingerprint')
    _require(isinstance(fp, str) and bool(fp.strip()), 'missing stored_source_fingerprint')

    iv = data.get('init_view')
    _require(isinstance(iv, dict) and isinstance(iv.get('status'), str),
             'init_view must be an object with status')

    ir = data.get('init_review')
    _require(isinstance(ir, dict) and isinstance(ir.get('state'), str),
             'init_review must be an object with state')

    _require(isinstance(data.get('counts'), dict), 'counts must be an object')
    _require(isinstance(data.get('scope_gaps'), list), 'scope_gaps must be a list')
    _require(isinstance(data.get('acceptance_gate'), dict), 'acceptance_gate must be an object')
    _check_currency(iv, data['acceptance_gate'])
    for name, check in VIEW_BLOCKS.items():
        if name in data:                                # absent: an older Core (#277 D6)
            block = data[name]
            _require(isinstance(block, dict) and isinstance(block.get('status'), str),
                     f'{name} must be an object with status')
            if block['status'] == 'available':
                check(block)
    return data


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _maybe_bool(value) -> bool:
    return value is None or isinstance(value, bool)


def _check_currency(iv: dict, gate: dict) -> None:
    """agugun/arsnt#622: whether the view still describes the deck; optional, as an older Core sends none."""
    _require(_maybe_bool(iv.get('current')), 'init_view.current must be true, false or null')
    reason = iv.get('not_current_reason')
    _require(reason is None or isinstance(reason, str), 'init_view.not_current_reason must be text or null')
    _require(_maybe_bool(gate.get('view_current')), 'acceptance_gate.view_current must be true, false or null')


def _list_of_dicts(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, dict) for v in value)


def _check_independent_fip(block: dict) -> None:
    _require(_list_of_dicts(block.get('field')), 'independent_fip.field must be a list of objects')
    regions = block.get('regions')
    _require(_list_of_dicts(regions) and all(_list_of_dicts(r.get('components')) for r in regions),
             'independent_fip.regions must be a list of objects with components')
    for row in block['field'] + [c for r in regions for c in r['components']]:
        _require(isinstance(row.get('component'), str) and isinstance(row.get('status'), str),
                 'independent_fip rows need component and status')
        for key in ('core', 'flow', 'abs_delta', 'rel_delta'):
            _require(row.get(key) is None or _is_number(row[key]), f'independent_fip {key} must be a number or null')


HYDROSTATIC = ('HYDROSTATIC', 'PRESSURE_DIFFERENCE')    # the profile, and Flow's pressure minus it (#300)


def _check_depth_profiles(block: dict) -> None:
    regions = block.get('regions')
    _require(_list_of_dicts(regions) and all(_list_of_dicts(r.get('bins')) for r in regions),
             'depth_profiles.regions must be a list of objects with bins')
    _require(isinstance(block.get('quantities'), list), 'depth_profiles.quantities must be a list')
    for r in regions:
        _require(type(r.get('eqlnum')) is int, 'depth_profiles regions need an integer eqlnum')
        for b in r['bins']:
            _require(_is_number(b.get('top')) and _is_number(b.get('bottom')), 'depth_profiles bins need top and bottom')
        c = r.get('contacts')
        _require(c is None or (isinstance(c, dict) and all(v is None or _is_number(v) for v in c.values())),
                 'depth_profiles contacts must be numbers or null')
    ratios = block.get('ratio_quantities', [])          # agugun/arsnt#743; absent from an older Core
    _require(isinstance(ratios, list) and all(isinstance(q, str) for q in ratios),
             'depth_profiles.ratio_quantities must be a list of names')
    _require(isinstance(block.get('ratios_not_available', {}), dict),
             'depth_profiles.ratios_not_available must map names to reasons')
    _require(all(isinstance(b.get(q), dict) for r in regions for b in r['bins'] for q in ratios),
             'depth_profiles bins need each ratio quantity')
    for names, reasons in (('density_quantities', 'densities_not_available'),      # agugun/arsnt#751; same
                           ('saturation_pressures', 'saturation_pressures_not_available')):
        given = block.get(names, [])
        _require(isinstance(given, list) and all(isinstance(q, str) for q in given),
                 f'depth_profiles.{names} must be a list of names')
        _require(isinstance(block.get(reasons, {}), dict), f'depth_profiles.{reasons} must map names to reasons')
        _require(all(isinstance(b.get(q), dict) for r in regions for b in r['bins'] for q in given),
                 f'depth_profiles bins need each of {names}')
    for r in regions:
        h = r.get('hydrostatic', {})
        _require(isinstance(h, dict) and _list_of_dicts(h.get('columns', [])),
                 'depth_profiles hydrostatic must be an object with columns')
        _require(h.get('status') != 'available'
                 or all(isinstance(b.get(q), dict) for b in r['bins'] for q in HYDROSTATIC),
                 'depth_profiles bins need HYDROSTATIC and PRESSURE_DIFFERENCE where a profile is available')


def _check_saturation_distributions(block: dict) -> None:
    edges, regions = block.get('edges'), block.get('regions')
    _require(isinstance(edges, list) and len(edges) > 1 and all(_is_number(e) for e in edges)
             and all(a < b for a, b in zip(edges, edges[1:])), 'saturation_distributions.edges must be rising numbers')
    _require(isinstance(block.get('quantities'), list) and _list_of_dicts(regions),
             'saturation_distributions needs quantities and a list of regions')
    for r in regions:
        _require(type(r.get('eqlnum')) is int and isinstance(r.get('saturations'), dict),
                 'saturation_distributions regions need an integer eqlnum and saturations')
        for q in block['quantities']:
            h = r['saturations'].get(q)
            _require(isinstance(h, dict), f'saturation_distributions regions need {q}')
            for key in ('cells', 'pore_volume'):
                _require(isinstance(h.get(key), list) and len(h[key]) == len(edges) - 1
                         and all(_is_number(v) for v in h[key]),
                         f'saturation_distributions {key} must be one number per bin')
            for key in APART:
                _require(isinstance(h.get(key), dict) and _is_number(h[key].get('cells'))
                         and _is_number(h[key].get('pore_volume')),
                         f'saturation_distributions {key} must give cells and pore_volume')


def _check_region_references(block: dict) -> None:
    arrays = block.get('arrays')
    _require(_list_of_dicts(arrays), 'region_references.arrays must be a list of objects')
    for a in arrays:
        _require(isinstance(a.get('array'), str) and isinstance(a.get('status'), str),
                 'region_references arrays need array and status')
        _require(_list_of_dicts(a.get('values')) and _list_of_dicts(a.get('unused')),
                 'region_references values and unused must be lists of objects')
        for v in a['values']:
            _require(isinstance(v.get('tables'), dict), 'region_references values need tables')


def _num_or_none(value) -> bool:
    return value is None or _is_number(value)


def _check_table_coverage(block: dict) -> None:
    arrays = block.get('arrays')
    _require(_list_of_dicts(arrays), 'table_coverage.arrays must be a list of objects')
    for a in arrays:
        _require(isinstance(a.get('array'), str) and isinstance(a.get('status'), str)
                 and _list_of_dicts(a.get('tables')), 'table_coverage arrays need array, status and tables')
        for t in a['tables']:
            _require(isinstance(t.get('table'), str) and isinstance(t.get('column'), str)
                     and isinstance(t.get('status'), str) and _list_of_dicts(t.get('values')),
                     'table_coverage tables need table, column, status and values')
            for v in t['values']:
                _require(type(v.get('value')) is int and isinstance(v.get('status'), str),
                         'table_coverage values need an integer value and status')
                for key in ('table_min', 'table_max', 'cell_min', 'cell_max', 'pore_volume',
                            'below_pore_volume', 'above_pore_volume'):
                    _require(_num_or_none(v.get(key)), f'table_coverage {key} must be a number or null')
    _require(block.get('not_applicable') is None or _list_of_dicts(block.get('not_applicable')),
             'table_coverage.not_applicable must be a list of objects')


def _check_completions(block: dict) -> None:
    wells = block.get('wells')
    _require(_list_of_dicts(wells), 'completions.wells must be a list of objects')
    for w in wells:
        _require(isinstance(w.get('well'), str) and _list_of_dicts(w.get('connections'))
                 and _list_of_dicts(w.get('repeated_cells') or [])
                 and _list_of_dicts(w.get('not_evaluated_records') or []),
                 'completions wells need well, connections, repeated_cells and not_evaluated_records')
        for c in w['connections']:
            _require(all(type(c.get(k)) is int for k in ('i', 'j', 'k')),
                     'completions connections need integer i, j, k')
            _require(isinstance(c.get('flags'), list) and all(isinstance(f, str) for f in c['flags']),
                     'completions connection flags must be a list of text')
            for key in ('cf', 'connection_depth', 'cell_depth', 'below_owc_by', 'above_goc_by', 'swat', 'sgas'):
                _require(_num_or_none(c.get(key)), f'completions {key} must be a number or null')
    flags = block.get('flags')
    _require(isinstance(flags, dict) and all(type(v) is int for v in flags.values()),
             'completions.flags must map flags to counts')


APART = {'below_0': 'below 0', 'above_1': 'above 1', 'non_finite': 'not finite'}     # counted outside the bins (Core)
VIEW_BLOCKS = {        # agugun/arsnt#608, #609, #618, #638, #642, #743: each optional, its shape checked when available
    'independent_fip': _check_independent_fip,
    'depth_profiles': _check_depth_profiles,
    'saturation_distributions': _check_saturation_distributions,
    'region_references': _check_region_references,
    'table_coverage': _check_table_coverage,
    'completions': _check_completions,
}
NOT_PROVIDED = 'not provided by this Core version'


def fip_bar_figure(dataset: dict) -> dict | None:
    """Build a bar chart of stored field fluids-in-place (FOIP, FGIP, FWIP), or None if absent."""
    iv = dataset.get('init_view') or {}
    if iv.get('status') != 'available':
        return None
    in_place = iv.get('in_place') or {}
    units = iv.get('units') or {}
    xs: list[str] = []
    ys: list[float] = []
    colors: list[str] = []
    for key, label, color in FIELD_FIP_KEYS:
        val = in_place.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            u = units.get(key) or ''
            xs.append(f'{label} ({u})' if u else label)
            ys.append(float(val))
            colors.append(color)
    if not xs:
        return None
    deck_name = (dataset.get('deck') or {}).get('name', '')
    return {
        'data': [{
            'type': 'bar',
            'x': xs,
            'y': ys,
            'name': 'Field FIP',
            'marker': {'color': colors},
            'meta': {'role': 'field_fip', 'deck': deck_name},
        }],
        'layout': {
            'title': {'text': f'{deck_name} — Field fluids-in-place (stored init_view)'},
            'xaxis': {'title': {'text': 'Phase'}},
            'yaxis': {'title': {'text': 'Stored volume (unit per label)'}},
        },
    }


def region_fip_figure(dataset: dict) -> dict | None:
    """Build a grouped bar chart of per-region fluids-in-place (ROIP/RGIP/RWIP), or None if absent."""
    iv = dataset.get('init_view') or {}
    if iv.get('status') != 'available':
        return None
    regions = iv.get('regions') or []
    if not regions:
        return None
    reg_labels = [f"Region {r.get('region', i + 1)}" for i, r in enumerate(regions) if isinstance(r, dict)]
    if not reg_labels:
        return None
    traces = []
    for key, label, color in REGION_FIP_KEYS:
        vals = []
        any_val = False
        for r in regions:
            if not isinstance(r, dict):
                continue
            v = r.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vals.append(float(v))
                any_val = True
            else:
                vals.append(0.0)
        if any_val:
            traces.append({
                'type': 'bar',
                'x': reg_labels,
                'y': vals,
                'name': label,
                'marker': {'color': color},
                'meta': {'role': 'region_fip', 'quantity': key},
            })
    if not traces:
        return None
    deck_name = (dataset.get('deck') or {}).get('name', '')
    return {
        'data': traces,
        'layout': {
            'title': {'text': f'{deck_name} — Regional fluids-in-place (FIPNUM)'},
            'barmode': 'group',
            'xaxis': {'title': {'text': 'FIP region'}},
            'yaxis': {'title': {'text': 'Stored regional volume'}},
        },
    }


def export_fip_csv(dataset: dict) -> str:
    """Export stored field & regional Fluids-in-Place from init_view as deterministic CSV."""
    import csv
    import io

    iv = dataset.get('init_view') or {}
    if iv.get('status') != 'available':
        raise ValueError('Stored init_view is not available for FIP CSV export.')

    units = iv.get('units') or {}
    rows: list[list[str]] = []
    for k, v in sorted((iv.get('in_place') or {}).items()):
        val_str = '' if v is None else (f'{float(v):.12g}' if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v))
        rows.append(['Field', str(k), val_str, str(units.get(k) or '')])

    for i, reg in enumerate(iv.get('regions') or [], 1):
        if not isinstance(reg, dict):
            continue
        rlabel = f"Region {reg.get('region', i)}"
        for k, v in sorted(reg.items()):
            if k == 'region':
                continue
            val_str = '' if v is None else (f'{float(v):.12g}' if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v))
            rows.append([rlabel, str(k), val_str, str(units.get(k) or '')])

    if not rows:
        raise ValueError('No stored Fluids-in-Place quantities available for CSV export.')

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['scope', 'quantity', 'value', 'unit'])
    writer.writerows(rows)
    return buf.getvalue()


def export_components_csv(dataset: dict) -> str:
    """Export linked deck component revisions as deterministic CSV."""
    import csv
    import io

    comps = [c for c in (dataset.get('components') or []) if isinstance(c, dict)]
    if not comps:
        raise ValueError('No linked component revisions available for CSV export.')

    deck = dataset.get('deck') or {}
    deck_id = str(deck.get('id') or '')
    deck_name = str(deck.get('name') or '')

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['deck_id', 'deck_name', 'kind', 'model_name', 'version', 'version_id', 'status', 'unit_system'])
    for c in comps:
        writer.writerow([
            deck_id,
            deck_name,
            str(c.get('kind') or ''),
            str(c.get('model_name') or ''),
            '' if c.get('version') is None else str(c.get('version')),
            '' if c.get('version_id') is None else str(c.get('version_id')),
            str(c.get('status') or ''),
            str(c.get('unit_system') or ''),
        ])
    return buf.getvalue()


def export_fip_closure_csv(dataset: dict) -> str:
    """Export Core's additive regional-vs-field FIP closure reconciliation as deterministic CSV."""
    import csv
    import io

    fip_rec = dataset.get('fip_reconciliation')
    if not isinstance(fip_rec, dict):
        raise ValueError('Regional FIP closure reconciliation is not provided by this Core version.')
    status = str(fip_rec.get('status') or 'not_available')
    if status != 'available':
        reason = fip_rec.get('reason') or 'unavailable'
        raise ValueError(f'Regional FIP closure reconciliation is not available ({status}: {reason}).')

    phases = [p for p in (fip_rec.get('phases') or []) if isinstance(p, dict)]
    if not phases:
        raise ValueError('No regional FIP closure phase rows available for CSV export.')

    def _csv_num(val) -> str:
        if val is None:
            return ''
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return f'{float(val):.12g}'
        return str(val)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'phase', 'field_key', 'region_key', 'region_count',
        'field_value', 'region_sum', 'abs_delta', 'rel_delta', 'unit', 'closed',
    ])
    for ph in phases:
        closed_val = ph.get('closed')
        closed_str = 'true' if closed_val is True else ('false' if closed_val is False else '')
        writer.writerow([
            str(ph.get('phase') or ''),
            str(ph.get('field_key') or ''),
            str(ph.get('region_key') or ''),
            '' if ph.get('region_count') is None else str(ph.get('region_count')),
            _csv_num(ph.get('field_value')),
            _csv_num(ph.get('region_sum')),
            _csv_num(ph.get('abs_delta')),
            _csv_num(ph.get('rel_delta')),
            str(ph.get('unit') or ''),
            closed_str,
        ])
    return buf.getvalue()


def export_deck_checks_csv(dataset: dict) -> str:
    """Export Core's additive deck_checks section as deterministic CSV."""
    import csv
    import io

    dc = dataset.get('deck_checks')
    if not isinstance(dc, dict):
        raise ValueError('Deck consistency checks are not provided by this Core version.')
    status = str(dc.get('status') or 'not_available')
    if status != 'available':
        reason = dc.get('reason') or 'unavailable'
        raise ValueError(f'Deck consistency checks are not available ({status}: {reason}).')
    checks = [c for c in (dc.get('checks') or []) if isinstance(c, dict)]
    if not checks:
        raise ValueError('No deck consistency checks available for CSV export.')

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['area', 'check', 'status', 'detail'])
    for c in checks:
        writer.writerow([
            str(c.get('area') or ''),
            str(c.get('check') or ''),
            str(c.get('status') or ''),
            str(c.get('detail') or ''),
        ])
    return buf.getvalue()




# --- #277: Core's fluid in place from the cells, depth profiles and region references, drawn as Core gives them ---

def block_state(dataset: dict, name: str) -> tuple[str, str]:
    """(status, why) for one of Core's view blocks; an older Core's missing block says so (#277 D6)."""
    block = dataset.get(name)
    if not isinstance(block, dict):
        return 'not_provided', NOT_PROVIDED
    return str(block.get('status') or 'not_available'), str(block.get('reason') or '')


def _available(dataset: dict, name: str) -> dict | None:
    block = dataset.get(name)
    return block if isinstance(block, dict) and block.get('status') == 'available' else None


def rel_delta_text(row: dict) -> str:
    """Core's relative difference as it gives it; Flow's zero has none (agugun/arsnt#608)."""
    if row.get('flow_zero') is True:
        return 'Flow 0, no relative difference'
    rd = row.get('rel_delta')
    return '' if rd is None else f'{float(rd):.6g}'


def independent_fip_rows(dataset: dict) -> list[dict]:
    """Field rows, then each FIPNUM region's, as Core gives them. A region row has no unit of its own: it is the
    field row's for the same component (Flow reports a component's field and region vectors in one unit)."""
    block = _available(dataset, 'independent_fip')
    if block is None:
        return []
    units = {r.get('component'): r.get('unit') for r in block.get('field') or []}
    rows = [{'scope': 'Field', **r} for r in block.get('field') or []]
    for reg in block.get('regions') or []:
        for r in reg.get('components') or []:
            rows.append({'scope': f"Region {reg.get('region')}", 'unit': units.get(r.get('component')), **r})
    return rows


def independent_fip_figure(dataset: dict) -> dict | None:
    """Core's sum from the cells beside Flow's for each evaluated field component: one panel per unit, so no axis
    mixes units. None when nothing was evaluated."""
    block = _available(dataset, 'independent_fip')
    if block is None:
        return None
    by_unit: dict[str, list[dict]] = {}
    for r in block.get('field') or []:
        if r.get('status') == 'evaluated' and (_is_number(r.get('core')) or _is_number(r.get('flow'))):
            by_unit.setdefault(str(r.get('unit') or 'unit not given'), []).append(r)
    if not by_unit:
        return None
    traces, layout = [], {
        'title': {'text': f"{(dataset.get('deck') or {}).get('name', '')} — fluid in place: Core from the cells vs Flow"},
        'barmode': 'group',
    }
    n, gap = len(by_unit), 0.08
    width = (1.0 - gap * (n - 1)) / n
    for i, (unit, rows) in enumerate(by_unit.items()):
        sx = '' if i == 0 else str(i + 1)
        labels = [str(r['component']) for r in rows]
        # The canvas draws bars at numeric x with a width: Core's left of each component's tick, Flow's right.
        for who, key, color, shift in (('Core (cells)', 'core', '#1F77B4', -0.2), ('Flow', 'flow', '#FF7F0E', 0.2)):
            traces.append({
                'type': 'bar', 'x': [j + shift for j in range(len(rows))], 'width': 0.38,
                'y': [float(r[key]) if _is_number(r.get(key)) else 0.0 for r in rows],
                'name': who, 'marker': {'color': color}, 'xaxis': f'x{sx}', 'yaxis': f'y{sx}',
                'showlegend': i == 0, 'meta': {'role': 'independent_fip', 'source': key, 'unit': unit,
                                               'components': labels},
            })
        x0 = i * (width + gap)
        layout[f'xaxis{sx}'] = {'domain': [x0, x0 + width], 'title': {'text': 'Field component'},
                                'range': [-0.6, len(rows) - 0.4], 'tickvals': list(range(len(rows))),
                                'ticktext': labels}
        layout[f'yaxis{sx}'] = {'title': {'text': unit}}
    return {'data': traces, 'layout': layout}


def depth_profile_regions(dataset: dict) -> list[int]:
    block = _available(dataset, 'depth_profiles')
    return [r['eqlnum'] for r in block.get('regions') or []] if block else []


def _depth_region(dataset: dict, eqlnum: int) -> dict | None:
    block = _available(dataset, 'depth_profiles')
    for r in (block or {}).get('regions') or []:
        if r.get('eqlnum') == eqlnum:
            return r
    return None


PROFILE_COLORS = {'PRESSURE': '#1F77B4', 'SWAT': '#1F77B4', 'SGAS': '#D62728', 'SOIL': '#2CA02C'}
CONTACTS = (('datum_depth', 'Datum', '#7F7F7F'), ('owc_depth', 'OWC', '#1F77B4'), ('goc_depth', 'GOC', '#D62728'))


def _depth_axis(region: dict, axes: tuple[str, ...]) -> tuple[list, list, dict]:
    """The region's stored datum, OWC and GOC as lines across each x axis, their labels, and the axis, depth down."""
    contacts = region.get('contacts') or {}
    depths = [b['top'] for b in region['bins']] + [b['bottom'] for b in region['bins']]
    shapes, notes = [], []
    for key, label, color in CONTACTS:
        d = contacts.get(key)
        if not _is_number(d):
            continue
        depths.append(d)
        for ax in axes:
            shapes.append({'type': 'line', 'xref': f'{ax} domain', 'x0': 0, 'x1': 1, 'yref': 'y', 'y0': d, 'y1': d,
                           'line': {'color': color, 'dash': 'dash', 'width': 1.2}})
        notes.append({'xref': 'x domain', 'x': 0.01, 'xanchor': 'left', 'yref': 'y', 'y': d,
                      'text': f'{label} {d:.6g}', 'showarrow': False, 'font': {'size': 9, 'color': color}})
    pad = (max(depths) - min(depths)) * 0.03 or 1.0
    return shapes, notes, {'title': {'text': 'Depth (cell centre)'}, 'range': [max(depths) + pad, min(depths) - pad]}


SATURATION_PRESSURE_NAMES = {'PBUB': 'Bubble point', 'PDEW': 'Dew point'}
SATURATION_PRESSURE_COLORS = {'PBUB': '#9467BD', 'PDEW': '#8C564B'}


def _has_hydrostatic(region: dict | None) -> bool:
    return ((region or {}).get('hydrostatic') or {}).get('status') == 'available'


def depth_profile_figure(dataset: dict, eqlnum: int) -> dict | None:
    """One EQLNUM region (#277 D3): pressure beside SWAT, SGAS and SOIL against depth, depth down. Per bin, at its
    middle, Core's pore-volume-weighted mean (solid) and its min and max (dotted); the region's datum, OWC and GOC as
    stored. Core's hydrostatic profile and bubble and dew point beside the pressure, where given (#300). None when the
    region has no bins."""
    block = _available(dataset, 'depth_profiles')
    region = _depth_region(dataset, eqlnum)
    if block is None or region is None or region.get('status') != 'available' or not region.get('bins'):
        return None
    bins = region['bins']
    mids = [(b['top'] + b['bottom']) / 2 for b in bins]
    traces = []
    for q in block.get('quantities') or []:
        axis = ('x', 'y') if q == 'PRESSURE' else ('x2', 'y')
        color = PROFILE_COLORS.get(q, '#9467BD')
        for stat, dash, width, legend in (('pv_mean', 'solid', 2, True), ('min', 'dot', 1, False),
                                          ('max', 'dot', 1, False)):
            pts = [(m, b[q][stat]) for m, b in zip(mids, bins)
                   if isinstance(b.get(q), dict) and _is_number(b[q].get(stat))]
            if not pts:
                continue
            traces.append({
                'type': 'scatter', 'mode': 'lines+markers' if stat == 'pv_mean' else 'lines',
                'x': [v for _, v in pts], 'y': [m for m, _ in pts], 'xaxis': axis[0], 'yaxis': axis[1],
                'name': q if legend else f'{q} {stat}', 'showlegend': legend,
                'line': {'color': color, 'dash': dash, 'width': width},
                'meta': {'role': 'depth_profile', 'quantity': q, 'stat': stat, 'eqlnum': eqlnum},
            })
    if not traces:
        return None
    computed = _has_hydrostatic(region)                 # #300 D2: beside Flow's pressure, on its axis
    for q, name, color, dash in ((('HYDROSTATIC', 'Hydrostatic', '#FF7F0E', 'dash'),) if computed else ()) + tuple(
            (q, SATURATION_PRESSURE_NAMES.get(q, q), SATURATION_PRESSURE_COLORS.get(q, '#8C564B'), 'dashdot')
            for q in block.get('saturation_pressures') or []):
        pts = [(m, b[q]['pv_mean']) for m, b in zip(mids, bins) if _is_number(b[q].get('pv_mean'))]
        if pts:
            traces.append({
                'type': 'scatter', 'mode': 'lines', 'x': [v for _, v in pts], 'y': [m for m, _ in pts],
                'xaxis': 'x', 'yaxis': 'y', 'name': name, 'showlegend': True,
                'line': {'color': color, 'dash': dash, 'width': 2},
                'meta': {'role': 'depth_profile', 'quantity': q, 'stat': 'pv_mean', 'eqlnum': eqlnum},
            })
    shapes, notes, depth_axis = _depth_axis(region, ('x', 'x2'))
    unit = ((block.get('units') or {}).get('pressure')) or 'unit not given'
    title = (f"EQLNUM {eqlnum} — bins {float(region.get('bin_thickness') or 0):.6g} thick, "
             f"weighted by {block.get('pore_volume') or 'pore volume'}; hydrostatic profile "
             f"{'from the stored datum' if computed else 'not computed'} (Core)")
    return {
        'data': traces,
        'layout': {
            'title': {'text': title},
            'xaxis': {'domain': [0.0, 0.45], 'title': {'text': f'Pressure ({unit})'}},
            'xaxis2': {'domain': [0.55, 1.0], 'title': {'text': 'Saturation'}},
            'yaxis': depth_axis,
            'shapes': shapes, 'annotations': notes,
        },
    }


def pore_volume_depth_figure(dataset: dict, eqlnum: int) -> dict | None:
    """One EQLNUM region (#292): bin pore volume beside active cell count against depth, depth down,
    with stored datum, OWC and GOC contact markers. None when depth_profiles or bins are unavailable."""
    block = _available(dataset, 'depth_profiles')
    region = _depth_region(dataset, eqlnum)
    if block is None or region is None or region.get('status') != 'available' or not region.get('bins'):
        return None
    bins = region['bins']
    mids = [(b['top'] + b['bottom']) / 2 for b in bins]
    pv_pts = [(m, b['pore_volume']) for m, b in zip(mids, bins) if _is_number(b.get('pore_volume'))]
    cell_pts = [(m, b['cells']) for m, b in zip(mids, bins) if _is_number(b.get('cells'))]
    traces = []
    if pv_pts:
        traces.append({
            'type': 'scatter', 'mode': 'lines+markers',
            'x': [v for _, v in pv_pts], 'y': [m for m, _ in pv_pts],
            'xaxis': 'x', 'yaxis': 'y',
            'name': 'Pore Volume', 'showlegend': True,
            'line': {'color': '#1F77B4', 'width': 2},
            'meta': {'role': 'pore_volume_depth', 'quantity': 'pore_volume', 'eqlnum': eqlnum},
        })
    if cell_pts:
        traces.append({
            'type': 'scatter', 'mode': 'lines+markers',
            'x': [v for _, v in cell_pts], 'y': [m for m, _ in cell_pts],
            'xaxis': 'x2', 'yaxis': 'y',
            'name': 'Active Cells', 'showlegend': True,
            'line': {'color': '#2CA02C', 'width': 2},
            'meta': {'role': 'pore_volume_depth', 'quantity': 'cells', 'eqlnum': eqlnum},
        })
    if not traces:
        return None
    shapes, notes, depth_axis = _depth_axis(region, ('x', 'x2'))
    pv_label = block.get('pore_volume') or 'Pore Volume'
    title = (f"EQLNUM {eqlnum} — bin {pv_label} and active cells by depth "
             f"(bins {float(region.get('bin_thickness') or 0):.6g} thick)")
    return {
        'data': traces,
        'layout': {
            'title': {'text': title},
            'xaxis': {'domain': [0.0, 0.45], 'title': {'text': pv_label}},
            'xaxis2': {'domain': [0.55, 1.0], 'title': {'text': 'Active Cells'}},
            'yaxis': depth_axis,
            'shapes': shapes, 'annotations': notes,
        },
    }


RATIO_COLORS = {'RS': '#2CA02C', 'RV': '#D62728'}
RATIO_NAMES = {'RS': 'Rs, cells with oil', 'RV': 'Rv, cells with free gas'}


def ratio_depth_figure(dataset: dict, eqlnum: int) -> dict | None:
    """One EQLNUM region (#296): Rs and Rv against depth, depth down, each on its own axis with Core's unit; the mean
    solid, min and max dotted, over the cells that have the phase. None when there is no value to draw."""
    block = _available(dataset, 'depth_profiles')
    region = _depth_region(dataset, eqlnum)
    if block is None or region is None or region.get('status') != 'available' or not region.get('bins'):
        return None
    drawn = [q for q in block.get('ratio_quantities') or []
             if any(_is_number(b[q].get('pv_mean')) for b in region['bins'])]
    if not drawn:
        return None
    axes = ('x', 'x2')[:len(drawn)]
    domains = ([0.0, 1.0],) if len(drawn) == 1 else ([0.0, 0.45], [0.55, 1.0])
    traces, layout = [], {}
    for q, ax, domain in zip(drawn, axes, domains):
        for stat, dash, width in (('pv_mean', 'solid', 2), ('min', 'dot', 1), ('max', 'dot', 1)):
            pts = [((b['top'] + b['bottom']) / 2, b[q][stat]) for b in region['bins'] if _is_number(b[q].get(stat))]
            traces.append({
                'type': 'scatter', 'mode': 'lines+markers' if stat == 'pv_mean' else 'lines',
                'x': [v for _, v in pts], 'y': [m for m, _ in pts], 'xaxis': ax, 'yaxis': 'y',
                'name': q if stat == 'pv_mean' else f'{q} {stat}', 'showlegend': stat == 'pv_mean',
                'line': {'color': RATIO_COLORS.get(q, '#9467BD'), 'dash': dash, 'width': width},
                'meta': {'role': 'ratio_depth', 'quantity': q, 'stat': stat, 'eqlnum': eqlnum},
            })
        unit = (block.get('units') or {}).get(q) or 'unit not given'
        layout[ax.replace('x', 'xaxis')] = {'domain': domain, 'title': {'text': f'{RATIO_NAMES.get(q, q)} ({unit})'}}
    shapes, notes, depth_axis = _depth_axis(region, axes)
    return {'data': traces, 'layout': {
        'title': {'text': f"EQLNUM {eqlnum} — {' and '.join(drawn)} by depth, "
                          f"weighted by {block.get('pore_volume') or 'pore volume'}"},
        **layout, 'yaxis': depth_axis, 'shapes': shapes, 'annotations': notes}}


def ratio_note(dataset: dict, eqlnum: int | None) -> str:
    """Why Rs or Rv isn't drawn, and the cells Core left out of the region's values."""
    status, why = block_state(dataset, 'depth_profiles')
    if status != 'available':
        return f'Rs and Rv by depth: {status}' + (f' ({why})' if why else '')
    block = dataset['depth_profiles']
    if 'ratio_quantities' not in block:
        return f'Rs and Rv by depth: {NOT_PROVIDED}'
    parts = [f'{q} not available: {why}' for q, why in (block.get('ratios_not_available') or {}).items()]
    region = _depth_region(dataset, eqlnum) if eqlnum is not None else None
    if region:
        parts += [*_left_out(region, block['ratio_quantities']), depth_profile_note(dataset, eqlnum)]
    return '; '.join(p for p in parts if p)


DENSITY_NAMES = {'OIL_DEN': ('Oil', '#2CA02C'), 'GAS_DEN': ('Gas', '#D62728'), 'WAT_DEN': ('Water', '#1F77B4')}


def _drawable_region(dataset: dict, eqlnum: int | None) -> dict | None:
    region = _depth_region(dataset, eqlnum) if eqlnum is not None else None
    return region if region and region.get('status') == 'available' and region.get('bins') else None


def _stat_traces(region: dict, q: str, name: str, color: str, role: str) -> list[dict]:
    """A quantity's mean (solid), min and max (dotted) at the middle of each bin that has them."""
    traces = []
    for stat, dash, width in (('pv_mean', 'solid', 2), ('min', 'dot', 1), ('max', 'dot', 1)):
        pts = [((b['top'] + b['bottom']) / 2, b[q][stat]) for b in region['bins'] if _is_number(b[q].get(stat))]
        if pts:
            traces.append({
                'type': 'scatter', 'mode': 'lines+markers' if stat == 'pv_mean' else 'lines',
                'x': [v for _, v in pts], 'y': [m for m, _ in pts], 'xaxis': 'x', 'yaxis': 'y',
                'name': name if stat == 'pv_mean' else f'{name} {stat}', 'showlegend': stat == 'pv_mean',
                'line': {'color': color, 'dash': dash, 'width': width},
                'meta': {'role': role, 'quantity': q, 'stat': stat, 'eqlnum': region['eqlnum']},
            })
    return traces


def _one_axis_figure(region: dict, traces: list, title: str, x_title: str) -> dict:
    shapes, notes, depth_axis = _depth_axis(region, ('x',))
    return {'data': traces, 'layout': {
        'title': {'text': title}, 'xaxis': {'title': {'text': x_title}}, 'yaxis': depth_axis, 'shapes': shapes,
        'annotations': notes}}


def density_depth_figure(dataset: dict, eqlnum: int | None) -> dict | None:
    """One EQLNUM region (#300 D1): Flow's oil, gas and water density against depth, each over the cells that have the
    phase. None when there is no value to draw."""
    block, region = _available(dataset, 'depth_profiles'), _drawable_region(dataset, eqlnum)
    traces = [t for q in (block or {}).get('density_quantities') or [] if region
              for t in _stat_traces(region, q, *DENSITY_NAMES.get(q, (q, '#9467BD')), 'density_depth')]
    if not traces:
        return None
    unit = (block.get('units') or {}).get('density') or 'unit not given'
    return _one_axis_figure(region, traces, f"EQLNUM {eqlnum} — phase densities by depth (Flow's), weighted by "
                                            f"{block.get('pore_volume') or 'pore volume'}", f'Density ({unit})')


def pressure_difference_figure(dataset: dict, eqlnum: int | None) -> dict | None:
    """One EQLNUM region (#300 D3): Flow's pressure minus Core's hydrostatic profile against depth, not judged."""
    block, region = _available(dataset, 'depth_profiles'), _drawable_region(dataset, eqlnum)
    if block is None or region is None or not _has_hydrostatic(region):
        return None
    traces = _stat_traces(region, 'PRESSURE_DIFFERENCE', 'Flow minus hydrostatic', '#1F77B4', 'pressure_difference')
    if not traces:
        return None
    for t in traces:
        t['showlegend'] = False                         # one quantity, which the title names
    unit = (block.get('units') or {}).get('pressure') or 'unit not given'
    return _one_axis_figure(region, traces, f"EQLNUM {eqlnum} — Flow's pressure minus the hydrostatic profile, not "
                                            'judged (Core)', f'Pressure difference ({unit})')


def _left_out(region: dict, quantities: list) -> list[str]:
    """The cells Core left out of a region's values, per quantity."""
    parts = []
    for q in quantities:
        for key, text in (('phase_absent', 'without the phase'), ('phase_unknown', 'with no finite saturation'),
                          ('non_finite', 'with no finite value')):
            n = sum(b[q].get(key) or 0 for b in region['bins'])
            if n:
                parts.append(f'{q}: {n} cells {text} left out')
    return parts


def density_note(dataset: dict, eqlnum: int | None) -> str:
    """Why a density isn't drawn, and the cells Core left out of the region's values."""
    status, why = block_state(dataset, 'depth_profiles')
    if status != 'available':
        return f'Densities by depth: {status}' + (f' ({why})' if why else '')
    block = dataset['depth_profiles']
    if 'density_quantities' not in block:
        return f'Densities by depth: {NOT_PROVIDED}'
    parts = _reasons(block.get('densities_not_available') or {})
    region = _depth_region(dataset, eqlnum) if eqlnum is not None else None
    if region:
        parts += [*_left_out(region, block['density_quantities']), depth_profile_note(dataset, eqlnum)]
    return '; '.join(p for p in parts if p)


def _reasons(missing: dict) -> list[str]:
    """Each reason once, with the names it is for."""
    by_reason: dict[str, list[str]] = {}
    for q, why in missing.items():
        by_reason.setdefault(str(why), []).append(q)
    return [f"{', '.join(names)} not available: {why}" for why, names in by_reason.items()]


def hydrostatic_note(dataset: dict, eqlnum: int | None) -> str:
    """Why the region has no hydrostatic profile, or where its density was extrapolated and what the difference has."""
    status, why = block_state(dataset, 'depth_profiles')
    if status != 'available':
        return f'Hydrostatic profile: {status}' + (f' ({why})' if why else '')
    region = _depth_region(dataset, eqlnum) if eqlnum is not None else None
    if region is None:
        return ''
    if 'hydrostatic' not in region:
        return f'Hydrostatic profile: {NOT_PROVIDED}'
    h = region['hydrostatic']
    if h.get('status') != 'available':
        return f"Hydrostatic profile {h.get('status')}: {h.get('reason') or 'no reason given'}"
    beyond = [str(c.get('phase')) for c in h.get('columns') or [] if c.get('extrapolated')]
    parts = [f"density extrapolated beyond the cells with it in the column of: {', '.join(beyond)}"] if beyond else []
    basis = dataset['depth_profiles'].get('hydrostatic_basis')
    parts.append(str((basis if isinstance(basis, dict) else {}).get('difference') or ''))
    return '; '.join(p for p in parts if p)


def saturation_regions(dataset: dict) -> list[int]:
    block = _available(dataset, 'saturation_distributions')
    return [r['eqlnum'] for r in block['regions']] if block else []


def _saturation_region(dataset: dict, eqlnum: int | None) -> dict | None:
    block = _available(dataset, 'saturation_distributions')
    return next((r for r in block['regions'] if r['eqlnum'] == eqlnum), None) if block else None


def saturation_figure(dataset: dict, eqlnum: int, weight: str = 'cells') -> dict | None:
    """One EQLNUM region (#296): Core's bins of SWAT, SGAS and SOIL side by side, by ``cells`` or ``pore_volume``."""
    region = _saturation_region(dataset, eqlnum)
    if region is None:
        return None
    block = dataset['saturation_distributions']
    edges, quantities = block['edges'], block['quantities']
    if not quantities:
        return None
    label = 'Active cells' if weight == 'cells' else str(block.get('pore_volume') or 'Pore volume')
    gap = 0.06
    span = (1.0 - gap * (len(quantities) - 1)) / len(quantities)
    traces, layout = [], {'title': {'text': f'EQLNUM {eqlnum} — initial saturations by {label.lower()}'
                                    if weight == 'cells' else f'EQLNUM {eqlnum} — initial saturations by {label}'},
                          'yaxis': {'title': {'text': label}}}
    for i, q in enumerate(quantities):
        ax = 'x' if i == 0 else f'x{i + 1}'
        left = i * (span + gap)
        layout[ax.replace('x', 'xaxis')] = {'domain': [left, min(left + span, 1.0)], 'title': {'text': q},
                                            'range': [edges[0], edges[-1]]}
        traces.append({
            'type': 'bar', 'x': [(a + b) / 2 for a, b in zip(edges, edges[1:])],
            'width': [b - a for a, b in zip(edges, edges[1:])], 'y': region['saturations'][q][weight],
            'xaxis': ax, 'yaxis': 'y', 'name': q, 'showlegend': False,
            'marker': {'color': PROFILE_COLORS.get(q, '#9467BD')},
            'meta': {'role': 'saturation_distribution', 'quantity': q, 'weight': weight, 'eqlnum': eqlnum},
        })
    return {'data': traces, 'layout': layout}


def saturation_note(dataset: dict, eqlnum: int | None) -> str:
    """Why a saturation isn't drawn, and the values Core counted outside the bins."""
    status, why = block_state(dataset, 'saturation_distributions')
    if status != 'available':
        return f'Saturation histograms: {status}' + (f' ({why})' if why else '')
    block = dataset['saturation_distributions']
    parts = [f'{q} not available: {why}' for q, why in (block.get('not_available') or {}).items()]
    region = _saturation_region(dataset, eqlnum)
    for q in block['quantities'] if region else []:
        for key, text in APART.items():
            h = region['saturations'][q][key]
            if h['cells']:
                parts.append(f"{q}: {h['cells']} cells {text} (pore volume {h['pore_volume']:.6g}), not in the bins")
    return '; '.join(parts)


def export_saturation_distributions_csv(dataset: dict) -> str:
    """Every region's bins, then the values counted apart, which have no edges."""
    _need(dataset, 'saturation_distributions', 'Saturation histograms')
    block = dataset['saturation_distributions']
    edges, rows = block['edges'], []
    for r in block['regions']:
        for q in block['quantities']:
            h = r['saturations'][q]
            rows += [[r['eqlnum'], q, 'bin', a, b, c, pv]
                     for a, b, c, pv in zip(edges, edges[1:], h['cells'], h['pore_volume'])]
            rows += [[r['eqlnum'], q, key, None, None, h[key]['cells'], h[key]['pore_volume']] for key in APART]
    if not rows:
        raise ValueError('No saturation histogram bins available for CSV export.')
    return _csv(['eqlnum', 'quantity', 'group', 'from', 'to', 'cells', 'pore_volume'], rows)


def depth_profile_note(dataset: dict, eqlnum: int) -> str:
    """What the region's profile can't show: no contacts stored, or why the region has none."""
    region = _depth_region(dataset, eqlnum)
    if region is None:
        return ''
    parts = []
    if region.get('status') != 'available':
        parts.append(f"{region.get('status')}: {region.get('reason') or 'no reason given'}")
    if not region.get('contacts'):
        parts.append(f"no contacts stored ({region.get('contacts_reason') or 'no reason given'})")
    return '; '.join(parts)


def pressure_profile_note(dataset: dict, eqlnum: int) -> str:
    """depth_profile_note, and why the hydrostatic line or a saturation pressure isn't there (#300 D4). An older Core
    that gives neither says no more than it did."""
    region, block = _depth_region(dataset, eqlnum), _available(dataset, 'depth_profiles') or {}
    parts = [depth_profile_note(dataset, eqlnum)]
    if region and 'hydrostatic' in region and not _has_hydrostatic(region):
        parts.append(hydrostatic_note(dataset, eqlnum))
    parts += _reasons(block.get('saturation_pressures_not_available') or {})
    return '; '.join(p for p in parts if p)


def depth_profile_stats(dataset: dict) -> list[tuple[str, str]]:
    """Each quantity Core gives by depth with its statistics; those of one phase (Rs and Rv, #296; densities and
    saturation pressures, #300) with the cells left out; last the hydrostatic profile and the difference."""
    block = _available(dataset, 'depth_profiles') or {}
    stats = ('min', 'max', 'pv_mean', 'non_finite')
    return ([(q, s) for q in block.get('quantities') or [] for s in stats]
            + [(q, s) for names in ('ratio_quantities', 'density_quantities', 'saturation_pressures')
               for q in block.get(names) or [] for s in (*stats, 'phase_absent', 'phase_unknown')]
            + [(q, s) for q in HYDROSTATIC if any(_has_hydrostatic(r) for r in block.get('regions') or [])
               for s in stats])


def depth_profile_rows(dataset: dict) -> list[dict]:
    """Every region's bins, flat: eqlnum, top, bottom, cells, pore volume, then depth_profile_stats."""
    block = _available(dataset, 'depth_profiles')
    if block is None:
        return []
    rows = []
    for r in block.get('regions') or []:
        for b in r.get('bins') or []:
            row = {'eqlnum': r['eqlnum'], 'top': b['top'], 'bottom': b['bottom'], 'cells': b.get('cells'),
                   'pore_volume': b.get('pore_volume')}
            for q, stat in depth_profile_stats(dataset):
                row[f'{q}_{stat}'] = b[q].get(stat) if isinstance(b.get(q), dict) else None
            rows.append(row)
    return rows


def region_reference_kinds(dataset: dict) -> list[str]:
    """Every table kind Core checked for any array, in a stable order."""
    block = _available(dataset, 'region_references')
    kinds: list[str] = []
    for a in (block or {}).get('arrays') or []:
        for v in a.get('values') or []:
            for k in v.get('tables') or {}:
                if k not in kinds:
                    kinds.append(k)
    return kinds


def region_reference_rows(dataset: dict) -> list[dict]:
    """One row per array and value; an array with no values (not evaluated, or no cells) gets one row saying why. A
    not-evaluated array reads "not tested", never passed (#277 D4)."""
    block = _available(dataset, 'region_references')
    if block is None:
        return []
    rows = []
    for a in block.get('arrays') or []:
        note = a.get('note') or ''
        if a.get('status') == 'not_evaluated' or not a.get('values'):
            status = 'not tested' if a.get('status') == 'not_evaluated' else str(a.get('status'))
            rows.append({'array': a['array'], 'value': None, 'cells': None, 'pore_volume': None, 'tables': {},
                         'status': status, 'missing': [], 'note': '; '.join(x for x in (a.get('reason'), note) if x)})
            continue
        for v in a['values']:
            rows.append({'array': a['array'], 'value': v.get('value'), 'cells': v.get('cells'),
                         'pore_volume': v.get('pore_volume'), 'tables': v.get('tables') or {},
                         'status': str(v.get('status')), 'missing': list(v.get('missing') or []), 'note': note})
    return rows


def unused_tables(dataset: dict) -> list[dict]:
    """Stored table numbers no active cell uses, as Core lists them; no status (agugun/arsnt#618)."""
    block = _available(dataset, 'region_references')
    return [{'array': a['array'], **u} for a in (block or {}).get('arrays') or [] for u in a.get('unused') or []]


def _csv(header: list[str], rows: list[list]) -> str:
    import csv
    import io

    def cell(v) -> str:
        if v is None:
            return ''
        if isinstance(v, bool):
            return 'true' if v else 'false'
        if _is_number(v):
            return f'{float(v):.12g}'
        return str(v)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(header)
    writer.writerows([[cell(v) for v in r] for r in rows])
    return buf.getvalue()


def _need(dataset: dict, name: str, what: str) -> None:
    status, why = block_state(dataset, name)
    if status != 'available':
        raise ValueError(f'{what} is not available ({status}: {why or "no reason given"}).')


def export_independent_fip_csv(dataset: dict) -> str:
    _need(dataset, 'independent_fip', 'Fluid in place from the cells')
    keys = ('scope', 'component', 'flow_vector', 'unit', 'core', 'flow', 'abs_delta', 'rel_delta', 'flow_zero',
            'status', 'reason')
    return _csv(list(keys), [[r.get(k) for k in keys] for r in independent_fip_rows(dataset)])


def export_depth_profiles_csv(dataset: dict) -> str:
    _need(dataset, 'depth_profiles', 'Depth profiles')
    rows = depth_profile_rows(dataset)
    if not rows:
        raise ValueError('No depth profile bins available for CSV export.')
    keys = list(rows[0])
    return _csv(keys, [[r.get(k) for k in keys] for r in rows])


def export_region_references_csv(dataset: dict) -> str:
    _need(dataset, 'region_references', 'Region references')
    kinds = region_reference_kinds(dataset)
    out = []
    for r in region_reference_rows(dataset):
        out.append([r['array'], r['value'], r['cells'], r['pore_volume'],
                    *[r['tables'].get(k) for k in kinds], r['status'], ' '.join(r['missing']), r['note'], None])
    for u in unused_tables(dataset):
        out.append([u['array'], u.get('value'), None, None, *[None] * len(kinds), None, '', '', u.get('table')])
    return _csv(['array', 'value', 'cells', 'pore_volume', *kinds, 'status', 'missing', 'note', 'unused_table'], out)


# --- #281: Core's table coverage (agugun/arsnt#638) and well connections (#642), drawn as Core gives them ---

COVERAGE_KEYS = ('table_min', 'table_max', 'cell_min', 'cell_max', 'cells', 'pore_volume', 'below_cells',
                 'below_pore_volume', 'above_cells', 'above_pore_volume', 'non_finite')


def _status_text(status) -> str:
    """Core's status as Studio shows it: what Core didn't evaluate reads "not tested", never covered (#281 D2)."""
    return 'not tested' if status == 'not_evaluated' else str(status or '')


def coverage_rows(dataset: dict) -> list[dict]:
    """One row per array, table and region value; an array or table Core didn't evaluate gets one row saying why."""
    block = _available(dataset, 'table_coverage')
    rows = []
    for a in (block or {}).get('arrays') or []:
        base = {'array': a['array'], 'table': None, 'column': None, 'quantity': None, 'value': None,
                **{k: None for k in COVERAGE_KEYS}}
        if a.get('status') != 'evaluated':
            rows.append({**base, 'status': _status_text(a.get('status')), 'reason': a.get('reason') or ''})
            continue
        for t in a.get('tables') or []:
            tb = {**base, 'table': t['table'], 'column': t['column'], 'quantity': t.get('quantity')}
            if t.get('status') != 'evaluated':
                rows.append({**tb, 'status': _status_text(t.get('status')), 'reason': t.get('reason') or ''})
                continue
            for v in t.get('values') or []:
                rows.append({**tb, 'value': v['value'], **{k: v.get(k) for k in COVERAGE_KEYS},
                             'status': _status_text(v.get('status')), 'reason': v.get('reason') or ''})
    return rows


def coverage_notes(dataset: dict) -> list[str]:
    """End-point scaling as Core read it, a region array missing from the INIT, and the tables with no range (#281
    D2)."""
    block = _available(dataset, 'table_coverage')
    if block is None:
        return []
    eps = block.get('endpoint_scaling') or {}
    on = eps.get('on')
    held = ', '.join(eps.get('arrays') or []) or 'none'
    notes = [f"End-point scaling: {'on' if on else 'off' if on is False else 'cannot be told'} "
             f"(end-point arrays in the INIT: {held})"]
    for a in block.get('arrays') or []:
        if a.get('note'):
            notes.append(f"{a.get('array')}: {a['note']}")
    for n in block.get('not_applicable') or []:
        values = ', '.join(str(v) for v in n.get('values') or [])
        notes.append(f"{n.get('table')} ({n.get('array')} {values}): not applicable, {n.get('reason') or ''}")
    return notes


def coverage_choices(dataset: dict) -> list[tuple[str, str, str]]:
    """(array, table, column) for each evaluated table with at least one evaluated value: what the chart can draw."""
    block = _available(dataset, 'table_coverage')
    out = []
    for a in (block or {}).get('arrays') or []:
        for t in a.get('tables') or []:
            if t.get('status') == 'evaluated' and any(v.get('status') == 'evaluated' for v in t.get('values') or []):
                out.append((a['array'], t['table'], t['column']))
    return out


def coverage_figure(dataset: dict, array: str, table: str, column: str) -> dict | None:
    """For one table and column, each region value's table range and cells' range as two horizontal bars on one
    axis (#281 D2, maintainer's decision). No colour says covered or not: Core gives no status (D4)."""
    block = _available(dataset, 'table_coverage')
    t = next((t for a in (block or {}).get('arrays') or [] if a['array'] == array
              for t in a.get('tables') or [] if t['table'] == table and t['column'] == column), None)
    values = [v for v in (t or {}).get('values') or [] if v.get('status') == 'evaluated'
              and all(_is_number(v.get(k)) for k in ('table_min', 'table_max', 'cell_min', 'cell_max'))]
    if not values:
        return None
    traces = []
    for i, v in enumerate(values):
        for who, lo, hi, dy, color in (('Table range', 'table_min', 'table_max', 0.15, '#7F7F7F'),
                                       ('Cells range', 'cell_min', 'cell_max', -0.15, '#1F77B4')):
            traces.append({
                'type': 'scatter', 'mode': 'lines+markers', 'x': [float(v[lo]), float(v[hi])], 'y': [i + dy, i + dy],
                'name': who, 'showlegend': i == 0, 'line': {'color': color, 'width': 6},
                'meta': {'role': 'table_coverage', 'range': who, 'array': array, 'value': v['value']},
            })
    unit = (block.get('units') or {}).get('pressure') if t.get('quantity') == 'PRESSURE' else None
    return {
        'data': traces,
        'layout': {
            'title': {'text': f'{table} {column} beside the initial {t.get("quantity") or column}, per {array} value '
                              '(reported, not judged)'},
            'xaxis': {'title': {'text': f'{column} ({unit})' if unit else column}},
            'yaxis': {'title': {'text': array}, 'tickvals': list(range(len(values))),
                      'ticktext': [f'{array} {v["value"]}' for v in values],
                      'range': [-0.6, len(values) - 0.4]},
        },
    }


CONNECTION_KEYS = ('i', 'j', 'k', 'state', 'in_schedule', 'active', 'cf', 'connection_depth', 'cell_depth', 'eqlnum',
                   'below_owc_by', 'above_goc_by', 'swat', 'sgas')


def geo_version_id(dataset: dict) -> int | None:
    """Linked geo component version_id for this deck, or None when absent or invalid (#291)."""
    for comp in dataset.get('components') or []:
        if isinstance(comp, dict) and comp.get('kind') == 'geo':
            vid = comp.get('version_id')
            if type(vid) is int and vid > 0:
                return vid
    return None


def connection_rows(dataset: dict, only_flagged: bool = False) -> list[dict]:
    """One row per connection, as Core gives it; only those with a flag when asked (#281 D3)."""
    block = _available(dataset, 'completions')
    rows = []
    for w in (block or {}).get('wells') or []:
        for c in w.get('connections') or []:
            if only_flagged and not c.get('flags'):
                continue
            rows.append({'well': w['well'], **{k: c.get(k) for k in CONNECTION_KEYS},
                         'flags': list(c.get('flags') or [])})
    return rows


def well_rows(dataset: dict) -> list[dict]:
    block = _available(dataset, 'completions')
    return [{'well': w['well'], 'defined_step': w.get('defined_step'), 'defined_date': w.get('defined_date'),
             'connections_step': w.get('connections_step'), 'connections_date': w.get('connections_date'),
             'compdat_step': w.get('compdat_step'), 'connections': len(w.get('connections') or []),
             'note': w.get('note') or ''} for w in (block or {}).get('wells') or []]


def repeated_cell_rows(dataset: dict) -> list[dict]:
    """Cells two COMPDAT records connect, with each record's typed factor (0 meaning computed), as Core lists them."""
    block = _available(dataset, 'completions')
    return [{'well': w['well'], 'i': r.get('i'), 'j': r.get('j'), 'k': r.get('k'),
             'records': '; '.join(f"record {x.get('record')}: CF {x.get('cf_typed')}" for x in r.get('records') or [])}
            for w in (block or {}).get('wells') or [] for r in w.get('repeated_cells') or []]


def unexpanded_records(dataset: dict) -> list[dict]:
    block = _available(dataset, 'completions')
    return [dict(r) for w in (block or {}).get('wells') or [] for r in w.get('not_evaluated_records') or []]


def flag_counts_text(dataset: dict) -> str:
    block = _available(dataset, 'completions')
    if block is None:
        return ''
    flags = block.get('flags') or {}
    units = block.get('units') or {}
    counts = ', '.join(f'{k}: {v}' for k, v in sorted(flags.items())) or 'no connection flagged'
    return (f"Flags (reported, not judged): {counts} · units: depth {units.get('depth') or 'not given'}, "
            f"connection factor {units.get('cf') or 'not given'}")


def export_coverage_csv(dataset: dict) -> str:
    _need(dataset, 'table_coverage', 'Table coverage')
    keys = ['array', 'table', 'column', 'quantity', 'value', *COVERAGE_KEYS, 'status', 'reason']
    return _csv(keys, [[r.get(k) for k in keys] for r in coverage_rows(dataset)])


def export_connections_csv(dataset: dict) -> str:
    _need(dataset, 'completions', 'Well connections')
    keys = ['well', *CONNECTION_KEYS]
    return _csv(keys + ['flags'], [[r.get(k) for k in keys] + [' '.join(r['flags'])] for r in connection_rows(dataset)])
