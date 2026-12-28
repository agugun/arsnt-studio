"""Presentation-only reader and figure projection for Core's declared simulation QA/QC dataset v1 (#167).

All run metadata, deck provenance, summary vectors, log diagnostics, and lazy output artifacts
come from Core's ``arsnt results qc-data <run_id> --json`` transport (agugun/arsnt#518). This
module validates the transport strictly and projects stored series onto NativePlotCanvas figures
without duplicating engineering calculations or conflating execution success with QC approval.
"""
from __future__ import annotations

import json
import math

SCHEMA = {'name': 'arsnt.sim_qc_dataset', 'version': 1}
REQUIRED_FIELDS = frozenset({
    'schema', 'run', 'deck', 'stored_source_fingerprint', 'summary_vectors',
    'series', 'log_diagnostics', 'output_artifacts', 'counts', 'scope_gaps', 'execution_vs_qc',
})
TRACE_PALETTE = ('#1F77B4', '#2CA02C', '#D62728', '#FF7F0E', '#9467BD', '#8C564B')


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f'Invalid or unsupported simulation QA/QC: {message}')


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
    """Verify Core declares the supported ``results qc-data`` command and v1 dataset schema."""
    if not isinstance(contract, dict):
        raise ValueError('Invalid or unsupported simulation QA/QC: contract is not a JSON object')
    command = (contract.get('commands') or {}).get('results qc-data')
    if not isinstance(command, dict):
        raise ValueError(
            'This Core does not declare stored simulation QA/QC (arsnt results qc-data). '
            'Update Core to inspect simulation run datasets natively.'
        )
    fields = command.get('json')
    _require(
        _is_schema(command.get('dataset_schema'))
        and command.get('args') == '<run_id> --json'
        and isinstance(fields, list)
        and all(isinstance(f, str) for f in fields)
        and REQUIRED_FIELDS <= set(fields),
        'command declaration',
    )


def parse_dataset(stdout: str, code: int, run_id: int, stderr: str = '') -> dict:
    """Validate and return a parsed ``arsnt.sim_qc_dataset`` v1 payload from Core stdout."""
    if code != 0:
        diag = stderr.strip()[:1500] or 'no diagnostic returned'
        raise ValueError(f'Core refused simulation QA/QC (exit {code}): {diag}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float)
    except ValueError as exc:
        raise ValueError(f'Invalid or unsupported simulation QA/QC: malformed JSON ({exc})') from None

    _require(isinstance(data, dict), 'top-level JSON must be an object')
    missing = sorted(REQUIRED_FIELDS - set(data))
    _require(not missing, f'missing top-level fields: {", ".join(missing)}')
    _require(_is_schema(data.get('schema')), 'unsupported schema or version')

    run = data.get('run')
    _require(isinstance(run, dict), 'run must be an object')
    _require(type(run.get('id')) is int and run['id'] == run_id,
             f'run id mismatch (expected {run_id})')
    _require(isinstance(run.get('status'), str) and bool(run['status'].strip()), 'missing run status')

    deck = data.get('deck')
    _require(isinstance(deck, dict) and isinstance(deck.get('name'), str) and bool(deck['name'].strip()),
             'deck must be an object with name')

    fp = data.get('stored_source_fingerprint')
    _require(isinstance(fp, str) and bool(fp.strip()), 'missing stored_source_fingerprint')

    vecs = data.get('summary_vectors')
    _require(isinstance(vecs, list) and all(isinstance(v, dict) for v in vecs),
             'summary_vectors must be a list of objects')

    series = data.get('series')
    _require(isinstance(series, dict), 'series must be an object')
    for k, s in series.items():
        _require(
            isinstance(k, str)
            and isinstance(s, dict)
            and isinstance(s.get('time_days'), list)
            and isinstance(s.get('values'), list)
            and len(s['time_days']) == len(s['values']),
            f'series {k!r} must have equal-length time_days and values lists',
        )

    log_diag = data.get('log_diagnostics')
    _require(isinstance(log_diag, dict) and isinstance(log_diag.get('status'), str),
             'log_diagnostics must be an object with status')

    artifacts = data.get('output_artifacts')
    _require(isinstance(artifacts, dict) and isinstance(artifacts.get('status'), str)
             and isinstance(artifacts.get('files'), list),
             'output_artifacts must be an object with status and files')

    _require(isinstance(data.get('counts'), dict), 'counts must be an object')
    _require(isinstance(data.get('scope_gaps'), list), 'scope_gaps must be a list')
    _require(isinstance(data.get('execution_vs_qc'), dict), 'execution_vs_qc must be an object')
    return data


def vector_names(dataset: dict, scope: str | None = None) -> list[str]:
    """Return stored summary vector names, optionally filtered by scope ('field'|'well'|'group'|'other')."""
    out = []
    for v in dataset.get('summary_vectors') or []:
        name = v.get('vector')
        if not name:
            continue
        if scope and scope != 'all' and v.get('scope') != scope:
            continue
        out.append(str(name))
    return out


def summary_figure(dataset: dict, vectors: list[str], *, title: str | None = None) -> dict | None:
    """Build a time-series figure (value vs time_days) for one or more stored summary vectors."""
    series = dataset.get('series') or {}
    traces = []
    for idx, vec in enumerate(vectors):
        s = series.get(vec)
        if not isinstance(s, dict):
            continue
        xs = [float(t) for t in s.get('time_days') or []]
        ys = [float(v) for v in s.get('values') or []]
        if not xs:
            continue
        color = TRACE_PALETTE[idx % len(TRACE_PALETTE)]
        traces.append({
            'type': 'scatter',
            'x': xs,
            'y': ys,
            'mode': 'lines+markers' if len(xs) <= 60 else 'lines',
            'name': vec,
            'line': {'color': color, 'width': 2.0},
            'marker': {'color': color, 'size': 4},
            'meta': {'role': 'sim_summary', 'vector': vec},
        })
    if not traces:
        return None
    run_id = (dataset.get('run') or {}).get('id', '')
    fig_title = title or (f'Run #{run_id} — {traces[0]["name"]}' if len(traces) == 1 else f'Run #{run_id} summary vectors')
    y_title = traces[0]['name'] if len(traces) == 1 else 'Stored summary value'
    return {
        'data': traces,
        'layout': {
            'title': {'text': fig_title},
            'xaxis': {'title': {'text': 'Simulation time (days)'}},
            'yaxis': {'title': {'text': y_title}},
        },
    }


def field_overview_figure(dataset: dict, *, max_vectors: int = 6) -> dict | None:
    """Build an overview figure of up to ``max_vectors`` stored field-level vectors."""
    fvecs = vector_names(dataset, scope='field')[:max_vectors]
    if not fvecs:
        return None
    run_id = (dataset.get('run') or {}).get('id', '')
    return summary_figure(dataset, fvecs, title=f'Run #{run_id} field summary overview')


def export_vectors_csv(dataset: dict, vectors: list[str]) -> str:
    """Export one or more stored summary vectors as deterministic CSV (no interpolation).

    Rows are ordered by the sorted union of stored ``time_days`` across the selected vectors;
    missing timestamps for a vector are written as empty cells.
    """
    import csv
    import io

    series = dataset.get('series') or {}
    valid: list[tuple[str, dict[float, float]]] = []
    all_times: set[float] = set()
    seen: set[str] = set()
    for vec in vectors:
        if vec in seen:
            continue
        seen.add(vec)
        s = series.get(vec)
        if not isinstance(s, dict):
            continue
        ts = s.get('time_days') or []
        vs = s.get('values') or []
        if not ts:
            continue
        mapping = {float(t): float(v) for t, v in zip(ts, vs)}
        valid.append((vec, mapping))
        all_times.update(mapping.keys())

    if not valid:
        raise ValueError('No stored summary vectors with data points selected for CSV export.')

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['time_days', *[v for v, _ in valid]])
    for t in sorted(all_times):
        row = [f'{t:.12g}']
        for _, mapping in valid:
            val = mapping.get(t)
            row.append('' if val is None else f'{val:.12g}')
        writer.writerow(row)
    return buf.getvalue()


def export_numerical_csv(dataset: dict) -> str:
    """Export Core's additive numerical_diagnostics section as deterministic CSV."""
    import csv
    import io

    num_diag = dataset.get('numerical_diagnostics')
    if not isinstance(num_diag, dict):
        raise ValueError('Numerical convergence diagnostics are not provided by this Core version.')
    status = str(num_diag.get('status') or 'not_available')
    if status == 'not_available':
        reason = num_diag.get('reason') or 'unavailable'
        raise ValueError(f'Numerical convergence diagnostics are not available ({reason}).')

    def _csv_val(val) -> str:
        if val is None:
            return ''
        if isinstance(val, bool):
            return 'true' if val else 'false'
        if isinstance(val, float):
            return f'{val:.12g}'
        return str(val)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['metric', 'value'])
    writer.writerow(['status', status])
    writer.writerow(['reason', _csv_val(num_diag.get('reason'))])
    for key in (
        'total_time_steps',
        'nonlinear_iterations',
        'linear_iterations',
        'failed_time_steps',
        'timestep_cuts',
        'solver_time_s',
        'cnv_max',
        'mb_max',
    ):
        if key in ('cnv_max', 'mb_max') and num_diag.get(key) is None:
            continue
        writer.writerow([key, _csv_val(num_diag.get(key))])
    for i, warn in enumerate(num_diag.get('convergence_warnings') or [], 1):
        writer.writerow([f'warning_{i}', str(warn)])
    return buf.getvalue()


def timestep_size_figure(dataset: dict) -> dict | None:
    """Build a report-step size figure (dt_days vs day) from Core's numerical_diagnostics.step_series."""
    num_diag = dataset.get('numerical_diagnostics')
    if not isinstance(num_diag, dict):
        return None
    steps = [s for s in (num_diag.get('step_series') or []) if isinstance(s, dict)]
    xs: list[float] = []
    ys: list[float] = []
    for s in steps:
        day = s.get('day')
        dt = s.get('dt_days')
        if isinstance(day, (int, float)) and isinstance(dt, (int, float)) and not isinstance(day, bool) and not isinstance(dt, bool):
            fd, fdt = float(day), float(dt)
            if math.isfinite(fd) and math.isfinite(fdt):
                xs.append(fd)
                ys.append(fdt)
    if not xs:
        return None
    run_id = (dataset.get('run') or {}).get('id', '')
    return {
        'data': [{
            'type': 'scatter',
            'x': xs,
            'y': ys,
            'mode': 'lines+markers' if len(xs) <= 80 else 'lines',
            'name': 'Report-step dt (days)',
            'line': {'color': TRACE_PALETTE[0], 'width': 2.0},
            'marker': {'color': TRACE_PALETTE[0], 'size': 4},
            'meta': {'role': 'sim_step_size'},
        }],
        'layout': {
            'title': {'text': f'Run #{run_id} — Report-step sizes'},
            'xaxis': {'title': {'text': 'Simulation time (days)'}},
            'yaxis': {'title': {'text': 'Step size dt (days)'}},
        },
    }


def export_material_balance_csv(dataset: dict) -> str:
    """Export Core's additive material_balance reconciliation table as deterministic CSV."""
    import csv
    import io

    mb = dataset.get('material_balance')
    if not isinstance(mb, dict):
        raise ValueError('Material balance reconciliation is not provided by this Core version.')
    status = str(mb.get('status') or 'not_available')
    if status == 'not_available':
        reason = mb.get('reason') or 'unavailable'
        raise ValueError(f'Material balance reconciliation is not available ({reason}).')
    phases = [p for p in (mb.get('phases') or []) if isinstance(p, dict)]
    if not phases:
        raise ValueError('No material balance phases available for CSV export.')

    def _csv_val(val) -> str:
        if val is None:
            return ''
        if isinstance(val, float):
            return f'{val:.12g}'
        return str(val)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'phase', 'status', 'inventory_vector', 'production_vector',
        'injection_vector', 'influx_vector', 'point_count',
        'initial_in_place', 'final_in_place', 'net_produced',
        'cumulative_injected', 'cumulative_influx',
        'max_abs_residual', 'max_rel_residual_pct', 'worst_time_days', 'reason',
    ])
    for p in phases:
        rel = p.get('max_rel_residual')
        rel_pct = f'{float(rel) * 100.0:.6g}' if isinstance(rel, (int, float)) and not isinstance(rel, bool) else ''
        writer.writerow([
            _csv_val(p.get('phase')),
            _csv_val(p.get('status')),
            _csv_val(p.get('inventory_vector')),
            _csv_val(p.get('production_vector')),
            _csv_val(p.get('injection_vector')),
            _csv_val(p.get('influx_vector')),
            _csv_val(p.get('point_count')),
            _csv_val(p.get('initial_in_place')),
            _csv_val(p.get('final_in_place')),
            _csv_val(p.get('net_produced')),
            _csv_val(p.get('cumulative_injected')),
            _csv_val(p.get('cumulative_influx')),
            _csv_val(p.get('max_abs_residual')),
            rel_pct,
            _csv_val(p.get('worst_time_days')),
            _csv_val(p.get('reason')),
        ])
    return buf.getvalue()


def export_summary_checks_csv(dataset: dict) -> str:
    """Export Core's additive summary_checks section as deterministic CSV."""
    import csv
    import io

    sc = dataset.get('summary_checks')
    if not isinstance(sc, dict):
        raise ValueError('Summary consistency checks are not provided by this Core version.')
    status = str(sc.get('status') or 'not_available')
    if status != 'available':
        reason = sc.get('reason') or 'unavailable'
        raise ValueError(f'Summary consistency checks are not available ({status}: {reason}).')
    checks = [c for c in (sc.get('checks') or []) if isinstance(c, dict)]
    if not checks:
        raise ValueError('No summary consistency checks available for CSV export.')

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(['vector', 'check', 'status', 'detail'])
    for c in checks:
        writer.writerow([
            str(c.get('vector') or ''),
            str(c.get('check') or ''),
            str(c.get('status') or ''),
            str(c.get('detail') or ''),
        ])
    return buf.getvalue()


def export_operational_controls_csv(dataset: dict) -> str:
    """Export Core's additive operational_controls comparison table as deterministic CSV."""
    import csv
    import io

    oc = dataset.get('operational_controls')
    if not isinstance(oc, dict):
        raise ValueError('Operational controls comparison is not provided by this Core version.')
    status = str(oc.get('status') or 'not_available')
    if status == 'not_available':
        reason = oc.get('reason') or 'unavailable'
        raise ValueError(f'Operational controls comparison is not available ({reason}).')
    wells = [w for w in (oc.get('wells') or []) if isinstance(w, dict)]
    if not wells:
        raise ValueError('No operational control rows available for CSV export.')

    def _v(val) -> str:
        if val is None:
            return ''
        if isinstance(val, float):
            return f'{val:.12g}'
        return str(val)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'well_name', 'control', 'target_vector', 'scheduled_target',
        'achieved_peak', 'achieved_last', 'shortfall_pct',
        'bhp_limit', 'min_bhp', 'status', 'detail',
    ])
    for w in wells:
        writer.writerow([
            _v(w.get('well_name')), _v(w.get('control')), _v(w.get('target_vector')),
            _v(w.get('scheduled_target')), _v(w.get('achieved_peak')), _v(w.get('achieved_last')),
            _v(w.get('shortfall_pct')), _v(w.get('bhp_limit')), _v(w.get('min_bhp')),
            _v(w.get('status')), _v(w.get('detail')),
        ])
    return buf.getvalue()


def export_history_alignment_csv(dataset: dict) -> str:
    """Export Core's additive history_alignment metrics table as deterministic CSV."""
    import csv
    import io

    ha = dataset.get('history_alignment')
    if not isinstance(ha, dict):
        raise ValueError('History alignment diagnostics are not provided by this Core version.')
    status = str(ha.get('status') or 'not_available')
    if status != 'available':
        reason = ha.get('reason') or 'unavailable'
        raise ValueError(f'History alignment diagnostics are not available ({reason}).')
    pairs = [p for p in (ha.get('pairs') or []) if isinstance(p, dict)]
    if not pairs:
        raise ValueError('No history alignment pairs available for CSV export.')

    def _v(val) -> str:
        if val is None:
            return ''
        if isinstance(val, float):
            return f'{val:.12g}'
        return str(val)

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'observed_vector', 'simulated_vector', 'entity', 'role',
        'n_points', 'observed_points', 'coverage_pct', 'rmse', 'mae', 'bias',
    ])
    for p in pairs:
        writer.writerow([
            _v(p.get('observed_vector')), _v(p.get('simulated_vector')), _v(p.get('entity')),
            _v(p.get('role')), _v(p.get('n_points')), _v(p.get('observed_points')),
            _v(p.get('coverage_pct')), _v(p.get('rmse')), _v(p.get('mae')), _v(p.get('bias')),
        ])
    return buf.getvalue()

