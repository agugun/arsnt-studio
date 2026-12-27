"""Presentation-only reader and figure projection for Core's declared well QA/QC dataset v1 (#158).

All stored well records, counts, fingerprints, and recorded QC findings come from Core's
``arsnt well qc-data <version_id> --json`` transport (agugun/arsnt#512). This module validates
the transport strictly and projects stored rows onto NativePlotCanvas figures without duplicating
engineering calculations or fabricating missing inputs.
"""
from __future__ import annotations

import json
import math

SCHEMA = {'name': 'arsnt.well_qc_dataset', 'version': 1}
REQUIRED_FIELDS = frozenset({
    'schema', 'revision', 'stored_source_fingerprint', 'tables', 'well_summaries',
    'qc_summary', 'counts', 'scope_gaps', 'engineering_eligibility',
})
REQUIRED_TABLES = (
    'well_groups', 'wells', 'well_trajectory', 'well_completions', 'well_events', 'well_econ_limits',
)
EVENT_SERIES = (
    ('oil_rate', 'Oil rate', '#2CA02C'),
    ('water_rate', 'Water rate', '#1F77B4'),
    ('gas_rate', 'Gas rate', '#D62728'),
    ('inj_rate', 'Injection rate', '#9467BD'),
)
STATUS_COLORS = {'OPEN': '#2CA02C', 'SHUT': '#D62728', 'STOP': '#FF7F0E'}


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported well QA/QC: {message}')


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
    """Verify Core declares the supported ``well qc-data`` command and v1 dataset schema."""
    if not isinstance(contract, dict):
        raise ValueError('Invalid or unsupported well QA/QC: contract is not a JSON object')
    command = (contract.get('commands') or {}).get('well qc-data')
    if not isinstance(command, dict):
        raise ValueError(
            'This Core does not declare stored well QA/QC (arsnt well qc-data). '
            'Update Core or use the review workbench.'
        )
    fields = command.get('json')
    _require(
        _is_schema(command.get('dataset_schema'))
        and command.get('args') == '<version_id> --json'
        and isinstance(fields, list)
        and all(isinstance(f, str) for f in fields)
        and REQUIRED_FIELDS <= set(fields),
        'command declaration',
    )


def parse_dataset(stdout: str, code: int, version_id: int, stderr: str = '') -> dict:
    """Validate and return a parsed ``arsnt.well_qc_dataset`` v1 payload from Core stdout."""
    if code != 0:
        diag = stderr.strip()[:1500] or 'no diagnostic returned'
        raise ValueError(f'Core refused stored well QA/QC (exit {code}): {diag}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported well QA/QC: malformed JSON ({exc})') from None

    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    _require(_is_schema(data.get('schema')), 'unsupported schema or version')

    rev = data.get('revision')
    _require(isinstance(rev, dict), 'revision must be an object')
    _require(type(rev.get('version_id')) is int and rev['version_id'] == version_id,
             f'revision version_id mismatch (expected {version_id})')
    _require(isinstance(rev.get('model_name'), str) and bool(rev['model_name'].strip()), 'missing revision model_name')

    fp = data.get('stored_source_fingerprint')
    _require(isinstance(fp, str) and bool(fp.strip()), 'missing stored_source_fingerprint')

    tables = data.get('tables')
    _require(isinstance(tables, dict), 'tables must be an object')
    for name in REQUIRED_TABLES:
        rows = tables.get(name)
        _require(isinstance(rows, list) and all(isinstance(r, dict) for r in rows), f'table {name} must be a list of rows')

    summaries = data.get('well_summaries')
    _require(isinstance(summaries, list) and all(isinstance(s, dict) for s in summaries), 'well_summaries must be a list')

    qc = data.get('qc_summary')
    _require(isinstance(qc, dict) and isinstance(qc.get('status'), str) and isinstance(qc.get('findings'), list),
             'qc_summary must be an object with status and findings')

    _require(isinstance(data.get('counts'), dict), 'counts must be an object')
    _require(isinstance(data.get('scope_gaps'), list), 'scope_gaps must be a list')
    _require(isinstance(data.get('engineering_eligibility'), dict), 'engineering_eligibility must be an object')
    return data


def _length_unit(dataset: dict) -> str:
    us = str((dataset.get('revision') or {}).get('unit_system') or '').upper()
    return 'ft' if us == 'FIELD' else 'm' if us == 'METRIC' else 'unit not recorded'


def well_names(dataset: dict) -> list[str]:
    return [str(s['well_name']) for s in dataset.get('well_summaries') or [] if s.get('well_name')]


def trajectory_figure(dataset: dict, well_name: str) -> dict | None:
    """Build a TVD (reversed) vs MD plot figure for one well's stored trajectory stations, or None if absent."""
    rows = [
        r for r in (dataset.get('tables') or {}).get('well_trajectory') or []
        if r.get('well_name') == well_name and r.get('md') is not None and r.get('tvd') is not None
    ]
    if not rows:
        return None
    unit = _length_unit(dataset)
    mds = [float(r['md']) for r in rows]
    tvds = [float(r['tvd']) for r in rows]
    traces = [{
        'type': 'scatter',
        'x': mds,
        'y': tvds,
        'mode': 'lines+markers',
        'name': f'{well_name} survey',
        'line': {'color': '#1F77B4', 'width': 2.0},
        'marker': {'color': '#1F77B4', 'size': 5},
        'meta': {'role': 'trajectory', 'well': well_name},
    }]

    # Overlay MD-based completion intervals where recorded on the well
    comp_rows = [
        c for c in (dataset.get('tables') or {}).get('well_completions') or []
        if c.get('well_name') == well_name and c.get('top_md') is not None and c.get('bottom_md') is not None
    ]
    shapes = []
    for c in comp_rows:
        top_md, bot_md = float(c['top_md']), float(c['bottom_md'])
        fill = 'rgba(44, 160, 44, 0.25)' if c.get('state') == 'OPEN' else 'rgba(214, 39, 40, 0.20)'
        shapes.append({
            'type': 'rect',
            'x0': top_md,
            'x1': bot_md,
            'yref': 'paper',
            'y0': 0.0,
            'y1': 1.0,
            'fillcolor': fill,
            'line': {'width': 0},
            'layer': 'below',
        })

    return {
        'data': traces,
        'layout': {
            'title': {'text': f'{well_name} trajectory (TVD vs MD)'},
            'xaxis': {'title': {'text': f'MD ({unit})'}},
            'yaxis': {'title': {'text': f'TVD ({unit})'}, 'autorange': 'reversed'},
            'shapes': shapes,
        },
    }


def events_figure(dataset: dict, well_name: str) -> dict | None:
    """Build a rate-vs-date plot for one well's stored well_events, using ISO date x-axis (#155)."""
    rows = [
        r for r in (dataset.get('tables') or {}).get('well_events') or []
        if r.get('well_name') == well_name and isinstance(r.get('event_date'), str) and r['event_date'].strip()
    ]
    if not rows:
        return None
    traces = []
    for key, label, color in EVENT_SERIES:
        xs: list[str] = []
        ys: list[float] = []
        for r in rows:
            val = r.get(key)
            if val is not None:
                xs.append(str(r['event_date']))
                ys.append(float(val))
        if xs:
            traces.append({
                'type': 'scatter',
                'x': xs,
                'y': ys,
                'mode': 'lines+markers',
                'name': label,
                'line': {'color': color, 'width': 1.8},
                'marker': {'color': color, 'size': 5},
                'meta': {'role': 'well_event', 'well': well_name, 'quantity': key},
            })
    if not traces:
        return None
    return {
        'data': traces,
        'layout': {
            'title': {'text': f'{well_name} stored schedule/history rates'},
            'xaxis': {'type': 'date', 'title': {'text': 'Event date'}},
            'yaxis': {'title': {'text': 'Rate (stored unit system)'}},
        },
    }


def schedule_figure(dataset: dict) -> dict | None:
    """Build a field-wide per-well event timeline (ISO date x-axis, categorical well y-axis)."""
    rows = [
        r for r in (dataset.get('tables') or {}).get('well_events') or []
        if r.get('well_name') and isinstance(r.get('event_date'), str) and r['event_date'].strip()
    ]
    if not rows:
        return None
    by_status: dict[str, tuple[list[str], list[str]]] = {}
    for r in rows:
        st = str(r.get('status') or 'OPEN').upper()
        xs, ys = by_status.setdefault(st, ([], []))
        xs.append(str(r['event_date']))
        ys.append(str(r['well_name']))
    traces = []
    for st, (xs, ys) in by_status.items():
        color = STATUS_COLORS.get(st, '#7F7F7F')
        traces.append({
            'type': 'scatter',
            'x': xs,
            'y': ys,
            'mode': 'markers',
            'name': st,
            'marker': {'color': color, 'size': 7},
            'meta': {'role': 'schedule', 'status': st},
        })
    return {
        'data': traces,
        'layout': {
            'title': {'text': 'Stored well event schedule'},
            'xaxis': {'type': 'date', 'title': {'text': 'Event date'}},
            'yaxis': {'title': {'text': 'Well'}},
        },
    }


PRESSURE_SERIES = (
    ('bhp', 'BHP', '#1F77B4'),
    ('thp', 'THP', '#FF7F0E'),
)
WELL_TYPE_COLORS = {'PRODUCER': '#2CA02C', 'INJECTOR': '#1F77B4'}


def _pressure_unit(dataset: dict) -> str:
    us = str((dataset.get('revision') or {}).get('unit_system') or '').upper()
    return 'psia' if us == 'FIELD' else 'bara' if us == 'METRIC' else 'unit not recorded'


def trajectory_plan_figure(dataset: dict, well_name: str) -> dict | None:
    """Build an X–Y plan-view trajectory figure for one well's stored X/Y stations, or None if absent."""
    rows = [
        r for r in (dataset.get('tables') or {}).get('well_trajectory') or []
        if r.get('well_name') == well_name and r.get('x') is not None and r.get('y') is not None
    ]
    if not rows:
        return None
    unit = _length_unit(dataset)
    xs = [float(r['x']) for r in rows]
    ys = [float(r['y']) for r in rows]
    traces = [
        {
            'type': 'scatter',
            'x': xs,
            'y': ys,
            'mode': 'lines+markers',
            'name': f'{well_name} path',
            'line': {'color': '#1F77B4', 'width': 2.0},
            'marker': {'color': '#1F77B4', 'size': 5},
            'meta': {'role': 'trajectory_plan', 'well': well_name},
        },
        {
            'type': 'scatter',
            'x': [xs[0]],
            'y': [ys[0]],
            'mode': 'markers',
            'name': 'Surface / first station',
            'marker': {'color': '#2CA02C', 'size': 9},
            'meta': {'role': 'trajectory_surface', 'well': well_name},
        },
        {
            'type': 'scatter',
            'x': [xs[-1]],
            'y': [ys[-1]],
            'mode': 'markers',
            'name': 'TD / last station',
            'marker': {'color': '#D62728', 'size': 9},
            'meta': {'role': 'trajectory_td', 'well': well_name},
        },
    ]
    return {
        'data': traces,
        'layout': {
            'title': {'text': f'{well_name} trajectory plan view (X–Y)'},
            'xaxis': {'title': {'text': f'X ({unit})'}},
            'yaxis': {'title': {'text': f'Y ({unit})'}, 'scaleanchor': 'x', 'scaleratio': 1},
        },
    }


def pressure_figure(dataset: dict, well_name: str) -> dict | None:
    """Build a BHP / THP vs ISO date figure for one well's stored well_events, or None if absent."""
    rows = [
        r for r in (dataset.get('tables') or {}).get('well_events') or []
        if r.get('well_name') == well_name and isinstance(r.get('event_date'), str) and r['event_date'].strip()
    ]
    if not rows:
        return None
    traces = []
    for key, label, color in PRESSURE_SERIES:
        xs: list[str] = []
        ys: list[float] = []
        for r in rows:
            val = r.get(key)
            if val is not None:
                xs.append(str(r['event_date']))
                ys.append(float(val))
        if xs:
            traces.append({
                'type': 'scatter',
                'x': xs,
                'y': ys,
                'mode': 'lines+markers',
                'name': label,
                'line': {'color': color, 'width': 1.8},
                'marker': {'color': color, 'size': 5},
                'meta': {'role': 'well_pressure', 'well': well_name, 'quantity': key},
            })
    if not traces:
        return None
    unit = _pressure_unit(dataset)
    return {
        'data': traces,
        'layout': {
            'title': {'text': f'{well_name} stored BHP / THP pressures'},
            'xaxis': {'type': 'date', 'title': {'text': 'Event date'}},
            'yaxis': {'title': {'text': f'Pressure ({unit})'}},
        },
    }


def field_map_figure(dataset: dict) -> dict | None:
    """Build a field-wide X–Y well-head & trajectory map from stored trajectory stations, or None if absent."""
    by_well: dict[str, tuple[list[float], list[float]]] = {}
    for r in (dataset.get('tables') or {}).get('well_trajectory') or []:
        wname = r.get('well_name')
        if wname and r.get('x') is not None and r.get('y') is not None:
            xs, ys = by_well.setdefault(str(wname), ([], []))
            xs.append(float(r['x']))
            ys.append(float(r['y']))
    if not by_well:
        return None

    wtypes = {
        str(w['well_name']): str(w.get('well_type') or 'OTHER').upper()
        for w in (dataset.get('tables') or {}).get('wells') or []
        if w.get('well_name')
    }
    unit = _length_unit(dataset)
    traces = []
    annotations = []
    for wname, (xs, ys) in by_well.items():
        wtype = wtypes.get(wname, 'OTHER')
        color = WELL_TYPE_COLORS.get(wtype, '#7F7F7F')
        traces.append({
            'type': 'scatter',
            'x': xs,
            'y': ys,
            'mode': 'lines+markers',
            'name': f'{wname} ({wtype})',
            'line': {'color': color, 'width': 1.8},
            'marker': {'color': color, 'size': 6},
            'meta': {'role': 'field_well', 'well': wname, 'well_type': wtype},
        })
        annotations.append({
            'x': xs[0],
            'y': ys[0],
            'text': wname,
            'showarrow': False,
            'yanchor': 'bottom',
            'font': {'size': 10, 'color': color},
        })
    return {
        'data': traces,
        'layout': {
            'title': {'text': 'Field well-head & trajectory map (X–Y)'},
            'xaxis': {'title': {'text': f'X ({unit})'}},
            'yaxis': {'title': {'text': f'Y ({unit})'}, 'scaleanchor': 'x', 'scaleratio': 1},
            'annotations': annotations,
        },
    }


def _csv_cell(val) -> str:
    if val is None:
        return ''
    if isinstance(val, bool):
        return 'true' if val else 'false'
    if isinstance(val, float):
        return f'{val:.12g}'
    return str(val)


def _write_csv(headers: list[str], rows: list[list[str]]) -> str:
    import csv
    import io

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue()


def export_wells_csv(dataset: dict) -> str:
    """Export stored per-well summaries as deterministic CSV."""
    summaries = [s for s in (dataset.get('well_summaries') or []) if isinstance(s, dict)]
    if not summaries:
        raise ValueError('No stored well summaries available for CSV export.')
    cols = [
        'well_name', 'well_type', 'preferred_phase', 'group_name', 'coordinate_mode',
        'trajectory_station_count', 'completion_count', 'open_completion_count',
        'history_event_count', 'prediction_event_count', 'has_econ_limits',
    ]
    rows = [[_csv_cell(s.get(c)) for c in cols] for s in summaries]
    return _write_csv(cols, rows)


def export_completions_csv(dataset: dict, well_name: str | None = None) -> str:
    """Export stored well completions as deterministic CSV, optionally filtered to one well."""
    all_rows = [c for c in ((dataset.get('tables') or {}).get('well_completions') or []) if isinstance(c, dict)]
    if well_name:
        all_rows = [c for c in all_rows if c.get('well_name') == well_name]
    if not all_rows:
        raise ValueError('No stored well completions available for CSV export.')
    cols = [
        'well_name', 'event_date', 'state', 'i', 'j', 'k1', 'k2',
        'top_md', 'bottom_md', 'diameter', 'skin', 'conn_factor', 'kh',
    ]
    rows = [[_csv_cell(c.get(k)) for k in cols] for c in all_rows]
    return _write_csv(cols, rows)


def export_events_csv(dataset: dict, well_name: str | None = None) -> str:
    """Export stored well events as deterministic CSV, optionally filtered to one well."""
    all_rows = [e for e in ((dataset.get('tables') or {}).get('well_events') or []) if isinstance(e, dict)]
    if well_name:
        all_rows = [e for e in all_rows if e.get('well_name') == well_name]
    if not all_rows:
        raise ValueError('No stored well events available for CSV export.')
    cols = [
        'well_name', 'event_date', 'mode', 'status', 'control',
        'oil_rate', 'water_rate', 'gas_rate', 'liquid_rate', 'inj_rate', 'bhp', 'thp',
    ]
    rows = [[_csv_cell(e.get(k)) for k in cols] for e in all_rows]
    return _write_csv(cols, rows)


def export_well_checks_csv(dataset: dict) -> str:
    """Export Core's additive deterministic well consistency checks as CSV."""
    wc = dataset.get('well_checks')
    if not isinstance(wc, dict):
        raise ValueError('Well consistency checks are not provided by this Core version.')
    status = str(wc.get('status') or 'not_available')
    if status != 'available':
        reason = wc.get('reason') or 'unavailable'
        raise ValueError(f'Well consistency checks are not available ({status}: {reason}).')
    checks = [c for c in (wc.get('checks') or []) if isinstance(c, dict)]
    if not checks:
        raise ValueError('No well consistency checks available for CSV export.')
    cols = ['area', 'check', 'well_name', 'status', 'detail']
    rows = [[_csv_cell(c.get(k)) for k in cols] for c in checks]
    return _write_csv(cols, rows)


