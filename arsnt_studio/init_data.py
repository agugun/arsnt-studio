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


VIEW_BLOCKS = {                        # agugun/arsnt#608, #609, #618: each optional, its shape checked when available
    'independent_fip': _check_independent_fip,
    'depth_profiles': _check_depth_profiles,
    'region_references': _check_region_references,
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


def depth_profile_figure(dataset: dict, eqlnum: int) -> dict | None:
    """One EQLNUM region (#277 D3): pressure beside SWAT, SGAS and SOIL against depth, depth down. Per bin, at its
    middle, Core's pore-volume-weighted mean (solid) and its min and max (dotted); the region's datum, OWC and GOC as
    stored. None when the region has no bins."""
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
    contacts = region.get('contacts') or {}
    depths = [b['top'] for b in bins] + [b['bottom'] for b in bins]
    shapes, notes = [], []
    for key, label, color in CONTACTS:
        d = contacts.get(key)
        if not _is_number(d):
            continue
        depths.append(d)
        for xref in ('x domain', 'x2 domain'):
            shapes.append({'type': 'line', 'xref': xref, 'x0': 0, 'x1': 1, 'yref': 'y', 'y0': d, 'y1': d,
                           'line': {'color': color, 'dash': 'dash', 'width': 1.2}})
        notes.append({'xref': 'x domain', 'x': 0.01, 'xanchor': 'left', 'yref': 'y', 'y': d,
                      'text': f'{label} {d:.6g}', 'showarrow': False, 'font': {'size': 9, 'color': color}})
    pad = (max(depths) - min(depths)) * 0.03 or 1.0
    unit = ((block.get('units') or {}).get('pressure')) or 'unit not given'
    title = (f"EQLNUM {eqlnum} — bins {float(region.get('bin_thickness') or 0):.6g} thick, "
             f"weighted by {block.get('pore_volume') or 'pore volume'}; hydrostatic profile not computed (Core)")
    return {
        'data': traces,
        'layout': {
            'title': {'text': title},
            'xaxis': {'domain': [0.0, 0.45], 'title': {'text': f'Pressure ({unit})'}},
            'xaxis2': {'domain': [0.55, 1.0], 'title': {'text': 'Saturation'}},
            'yaxis': {'title': {'text': 'Depth (cell centre)'}, 'range': [max(depths) + pad, min(depths) - pad]},
            'shapes': shapes, 'annotations': notes,
        },
    }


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


def depth_profile_rows(dataset: dict) -> list[dict]:
    """Every region's bins, flat: eqlnum, top, bottom, cells, pore volume, then each quantity's min, max, pv_mean
    and non_finite."""
    block = _available(dataset, 'depth_profiles')
    if block is None:
        return []
    rows = []
    for r in block.get('regions') or []:
        for b in r.get('bins') or []:
            row = {'eqlnum': r['eqlnum'], 'top': b['top'], 'bottom': b['bottom'], 'cells': b.get('cells'),
                   'pore_volume': b.get('pore_volume')}
            for q in block.get('quantities') or []:
                stats = b.get(q) if isinstance(b.get(q), dict) else {}
                for stat in ('min', 'max', 'pv_mean', 'non_finite'):
                    row[f'{q}_{stat}'] = stats.get(stat)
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
