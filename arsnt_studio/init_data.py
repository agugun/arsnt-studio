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
    return data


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


