"""Presentation-only reader for Core's declared fluid QA/QC dataset v1.

The source cells and rule outcomes are Core's. This module validates the
transport and arranges the original finite points, not engineering rules.
"""
from __future__ import annotations

import json
import math
import re

SCHEMA = {'name': 'arsnt.fluid_qc_dataset', 'version': 1}
KEYS = {
    'pvto': ('version_id', 'pvtnum', 'rs', 'pressure'),
    'pvdo': ('version_id', 'pvtnum', 'pressure'),
    'pvdg': ('version_id', 'pvtnum', 'pressure'),
    'pvtg': ('version_id', 'pvtnum', 'pressure', 'rv'),
    'pvtw': ('version_id', 'pvtnum'),
    'density': ('version_id', 'pvtnum'),
    'rsvd': ('version_id', 'eqlnum', 'depth'),
    'pbvd': ('version_id', 'eqlnum', 'depth'),
}
REQUIRED_COLUMNS = {
    'pvto': ('bo', 'mu_o', 'is_saturated'), 'pvdo': ('bo', 'mu_o'),
    'pvdg': ('bg', 'mu_g'), 'pvtg': ('bg', 'mu_g', 'is_saturated'),
    'pvtw': ('p_ref', 'bw', 'cw', 'mu_w', 'viscosibility'),
    'density': ('oil', 'water', 'gas'), 'rsvd': ('rs',), 'pbvd': ('pb',),
}
REQUIRED_FIELDS = frozenset({
    'schema', 'revision', 'stored_source_fingerprint', 'tables', 'rule_catalog',
    'outcomes', 'counts', 'laboratory_matching', 'scope_gaps', 'engineering_eligibility',
})
KINDS = frozenset({'integer', 'real', 'text', 'null', 'blob', 'boolean'})
RESULTS = ('pass', 'fail', 'not_evaluated')
APPLICABILITY = ('applicable', 'not_applicable', 'unknown')
# x, y, saturated-only; these are display choices, not computed properties.
PLOTS = {
    'pvto': (('pressure', 'bo', False), ('pressure', 'mu_o', False)),
    'pvdo': (('pressure', 'bo', False), ('pressure', 'mu_o', False)),
    'pvdg': (('pressure', 'bg', False), ('pressure', 'mu_g', False)),
    'pvtg': (('rv', 'bg', False), ('rv', 'mu_g', False),
             ('pressure', 'bg', True), ('pressure', 'mu_g', True)),
}
BRANCH = {'pvto': 'rs', 'pvtg': 'pressure'}
NAMES = {
    'pressure': 'Pressure', 'rs': 'Rs', 'rv': 'Rv', 'bo': 'Oil FVF (Bo)',
    'bg': 'Gas FVF (Bg)', 'mu_o': 'Oil viscosity', 'mu_g': 'Gas viscosity',
    'pvtnum': 'PVTNUM', 'eqlnum': 'EQLNUM', 'is_saturated': 'Saturation flag',
    'p_ref': 'Reference pressure', 'bw': 'Water FVF (Bw)', 'cw': 'Water compressibility',
    'mu_w': 'Water viscosity', 'depth': 'Depth', 'pb': 'Bubble-point pressure',
}


def _object(value, what):
    if not isinstance(value, dict):
        raise ValueError(f'Invalid fluid QA/QC {what}.')
    return value


def _array(value, what):
    if not isinstance(value, list):
        raise ValueError(f'Invalid fluid QA/QC {what}.')
    return value


def _positive(value):
    return type(value) is int and value > 0


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _schema_is_v1(value):
    return (isinstance(value, dict) and value.get('name') == SCHEMA['name']
            and type(value.get('version')) is int and value['version'] == 1)


def check_declaration(contract):
    commands = _object(contract.get('commands'), 'command declaration')
    if 'fluid qc-data' not in commands:
        raise ValueError('This ARSNT Core does not declare stored fluid QA/QC data. '
                         'Use Load QC & Visualization for the existing review view, or update Core.')
    command = _object(commands['fluid qc-data'], 'command declaration')
    if not _schema_is_v1(command.get('dataset_schema')):
        raise ValueError('Unsupported fluid QA/QC dataset schema. Update Core or Studio; '
                         'the existing review view remains available.')
    fields = _array(command.get('json'), 'declared JSON fields')
    if (command.get('args') != '<version_id> --json' or not all(isinstance(k, str) for k in fields)
            or not REQUIRED_FIELDS <= set(fields)):
        raise ValueError('Unsupported fluid QA/QC command declaration.')


def _pair(cell):
    cell = _object(cell, 'typed source value')
    if not isinstance(cell.get('kind'), str) or cell['kind'] not in KINDS or not isinstance(cell.get('value'), str):
        raise ValueError('Invalid fluid QA/QC typed source value.')
    return cell['kind'], cell['value']


def row_key(ref):
    """Exact ordered composite identity; never compare rounded plot coordinates."""
    ref = _object(ref, 'row reference')
    return (ref.get('table'), tuple((k.get('column'), *_pair(k))
                                    for k in map(lambda v: _object(v, 'key cell'),
                                                 _array(ref.get('key'), 'row key'))))


def _validate_table(source, version):
    table = source['table']
    keys = KEYS[table]
    if source.get('key_columns') != list(keys):
        raise ValueError(f'Unexpected {table.upper()} source key.')
    cols = _array(source.get('columns'), 'source columns')
    names = []
    for raw in cols:
        col = _object(raw, 'column')
        if not isinstance(col.get('name'), str) or col.get('unit') is not None and not isinstance(col['unit'], str):
            raise ValueError('Invalid fluid QA/QC column metadata.')
        names.append(col['name'])
    if len(set(names)) != len(names) or not set((*keys, *REQUIRED_COLUMNS[table])) <= set(names):
        raise ValueError(f'Missing or duplicate {table.upper()} source columns.')
    # All plotted quantities have explicit source units; do not infer or convert.
    if any(not next(c for c in cols if c['name'] == name).get('unit')
           for x, y, _ in PLOTS.get(table, ()) for name in (x, y)):
        raise ValueError(f'Missing {table.upper()} plot units.')
    rows = _array(source.get('rows'), 'source rows')
    if type(source.get('row_count')) is not int or source['row_count'] != len(rows):
        raise ValueError(f'Inconsistent {table.upper()} row count.')
    seen = set()
    for row in rows:
        row = _object(row, 'source row')
        values = _object(row.get('values'), 'source cells')
        if set(values) != set(names):
            raise ValueError(f'Unexpected {table.upper()} source cells.')
        for cell in values.values():
            kind, _ = _pair(cell)
            if 'number' not in cell or (cell['number'] is not None and
                    (kind not in ('integer', 'real') or not _finite(cell['number']))):
                raise ValueError('Invalid fluid QA/QC plotting number.')
            if cell['number'] is not None:
                typed = int(cell['value']) if kind == 'integer' else float(cell['value'])
                if typed != cell['number']:
                    raise ValueError('Fluid QA/QC plotting number differs from exact stored value.')
        key = row_key(row.get('ref'))
        expected = (table, tuple((k, *_pair(values[k])) for k in keys))
        if key != expected or key in seen or _pair(values['version_id']) != ('integer', str(version)):
            raise ValueError(f'Inconsistent or duplicate {table.upper()} source row identity.')
        seen.add(key)


def _no_constant(value):
    raise ValueError(f'Nonfinite JSON constant: {value}')


def _strict_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError('Nonfinite JSON number.')
    return value


def _unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate JSON object key.')
        result[key] = value
    return result


def parse_dataset(stdout, code, version, stderr=''):
    if code != 0:
        raise ValueError(f'Core refused stored fluid QA/QC (exit {code}): '
                         f'{stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        data = json.loads(stdout, parse_constant=_no_constant, parse_float=_strict_float,
                          object_pairs_hook=_unique_object)
        data = _object(data, 'response')
        if not REQUIRED_FIELDS <= data.keys() or not _schema_is_v1(data.get('schema')):
            raise ValueError('Unsupported or incomplete fluid QA/QC response schema.')
        rev = _object(data['revision'], 'revision')
        if not _positive(version) or not _positive(rev.get('id')) or rev['id'] != version:
            raise ValueError('Core returned another fluid revision.')
        if not _positive(rev.get('version')) or not _positive(rev.get('fluid_model_id')) or any(
                not isinstance(rev.get(k), str) for k in ('model_name', 'status', 'unit_system', 'origin')):
            raise ValueError('Invalid fluid revision metadata.')
        fingerprint = _object(data['stored_source_fingerprint'], 'source fingerprint')
        if (fingerprint.get('algorithm') != 'sha256' or
                fingerprint.get('format') != 'arsnt.fluid_qc_source.v1' or
                not re.fullmatch('[0-9a-f]{64}', str(fingerprint.get('sha256')))):
            raise ValueError('Invalid stored source fingerprint.')
        tables = {}
        for table in _array(data['tables'], 'tables'):
            table = _object(table, 'table')
            name = table.get('table')
            if name not in KEYS or name in tables:
                raise ValueError('Unexpected or duplicate fluid source table.')
            _validate_table(table, version)
            tables[name] = table
        if set(tables) != set(KEYS):
            raise ValueError('Incomplete fluid source tables.')
        catalog = _array(data['rule_catalog'], 'rule catalog')
        ids = set()
        for rule in catalog:
            rule = _object(rule, 'rule')
            if not isinstance(rule.get('rule_id'), str) or rule['rule_id'] in ids:
                raise ValueError('Invalid fluid QA/QC rule identity.')
            ids.add(rule['rule_id'])
        outcomes = _array(data['outcomes'], 'outcomes')
        for outcome in outcomes:
            o = _object(outcome, 'outcome')
            if (o.get('rule_id') not in ids or o.get('result') not in RESULTS or
                    o.get('applicability') not in APPLICABILITY or
                    not isinstance(_object(o.get('scope'), 'outcome scope').get('table'), str) or
                    not isinstance(o.get('evidence'), dict)):
                raise ValueError('Invalid fluid QA/QC outcome.')
        counts = _object(data['counts'], 'counts')
        if type(counts.get('outcome_instances')) is not int or counts['outcome_instances'] != len(outcomes):
            raise ValueError('Inconsistent fluid QA/QC result counts.')
        for group, options, field in [('by_result', RESULTS, 'result'),
                                       ('by_applicability', APPLICABILITY, 'applicability')]:
            actual = _object(counts.get(group), group)
            for option in options:
                if type(actual.get(option)) is not int or actual[option] != sum(o[field] == option for o in outcomes):
                    raise ValueError('Inconsistent fluid QA/QC result counts.')
        selection = _object(_object(data['laboratory_matching'], 'laboratory matching').get(
                            'artifact_selection'), 'artifact selection')
        if selection.get('state') not in ('verified', 'unavailable', 'refused') or not isinstance(
                selection.get('reason'), str):
            raise ValueError('Invalid fluid QA/QC artifact selection.')
        _array(data['scope_gaps'], 'scope gaps')
        if data['engineering_eligibility'] != 'not_evaluated':
            raise ValueError('Unsupported engineering eligibility state; use the established review view.')
    except (TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise ValueError('Malformed fluid QA/QC response.') from exc
    return data


def cell_text(cell):
    kind, value = _pair(cell)
    return value if kind in ('integer', 'real') and cell['number'] is not None else f'{kind}: {value}'


def key_text(pair):
    kind, value = pair
    return value if kind in ('integer', 'real') else f'{kind}: {value}'


def region_column(source):
    return 'eqlnum' if source['table'] in ('rsvd', 'pbvd') else 'pvtnum'


def options(rows, column):
    return list(dict.fromkeys(_pair(r['values'][column]) for r in rows))


def filtered_rows(source, region=None, branch=None):
    region_col = region_column(source)
    branch_col = BRANCH.get(source['table'])
    return [r for r in source['rows']
            if (region is None or _pair(r['values'][region_col]) == region)
            and (branch is None or branch_col is None or _pair(r['values'][branch_col]) == branch)]


def axis_title(source, col):
    meta = next(c for c in source['columns'] if c['name'] == col)
    return f"{NAMES.get(col, col)} ({meta['unit']})" if meta.get('unit') else NAMES.get(col, col)


def plot_title(source, spec):
    x, y, sat = spec
    return f"{NAMES.get(y, y)} vs {NAMES.get(x, x)}" + (' — saturated' if sat else '')


def make_figure(source, rows, spec, selected=None):
    """Plot one region only. Preserve null gaps; no lines between distinct branches."""
    x, y, saturated_only = spec
    table = source['table']
    if len(options(rows, region_column(source))) > 1:
        raise ValueError('Select one region before plotting.')
    groups = {}
    saturated = []
    omitted = 0
    branch_col = BRANCH.get(table)
    for row in rows:
        vs = row['values']
        if saturated_only and vs['is_saturated']['number'] != 1:
            continue
        # A typed but invalid region or branch identity is inspectable in the
        # source table, not a meaningful curve. Invalid plotted cells make gaps.
        valid_identity = vs[region_column(source)]['number'] is not None and (
            not branch_col or vs[branch_col]['number'] is not None)
        flag = vs['is_saturated']['number'] if 'is_saturated' in vs else None
        valid_flag = not branch_col or flag in (0, 1)
        valid = (valid_identity and valid_flag and vs[x]['number'] is not None
                 and vs[y]['number'] is not None)
        if not valid:
            omitted += 1
        if not valid_identity:
            continue
        group = _pair(vs[branch_col]) if branch_col and not saturated_only else None
        groups.setdefault(group, []).append((row, valid))
        if table == 'pvto' and flag == 1 and valid:
            saturated.append((row, True))

    traces = []
    def add(label, entries, *, color=None, dash=None, markers_only=False, highlight=False):
        if not any(valid for _, valid in entries):
            return
        # Source order is numeric composite-key order. Saturated envelope
        # sorting by its pressure is a presentation operation; never interpolate.
        if label == 'Saturated points':
            entries = sorted(entries, key=lambda e: e[0]['values'][x]['number'])
        trace = {'type': 'scatter', 'mode': 'markers' if markers_only else 'lines+markers',
                 'name': label, 'meta': {'role': 'stored_fluid_row'},
                 'x': [r['values'][x]['number'] if valid else None for r, valid in entries],
                 'y': [r['values'][y]['number'] if valid else None for r, valid in entries],
                 'customdata': [r['ref'] if valid else None for r, valid in entries]}
        if color:
            trace['marker'] = {'color': color, 'size': 12 if highlight else 7,
                               'symbol': 'diamond' if label == 'Saturated points' else 'circle'}
            trace['line'] = {'color': color, 'dash': dash or 'solid'}
        if highlight:
            trace['showlegend'] = False
        traces.append(trace)

    for group, entries in groups.items():
        label = axis_title(source, branch_col) + ' = ' + key_text(group) if group else table.upper()
        add(label, entries, markers_only=saturated_only)
    if saturated:
        add('Saturated points', saturated, color='#E07A22', dash='dash', markers_only=True)
    if selected is not None:
        for entries in groups.values():
            hit = next(((row, valid) for row, valid in entries if row_key(row['ref']) == selected and valid), None)
            if hit:
                add('Selected source row', [hit], color='#E33C8D', markers_only=True, highlight=True)
                break
    if not traces:
        return None, omitted
    return {'data': traces, 'layout': {
        'title': {'text': f'{table.upper()} — {NAMES.get(y, y)}'},
        'xaxis': {'title': {'text': axis_title(source, x)}},
        'yaxis': {'title': {'text': axis_title(source, y)}}}}, omitted


def evidence_refs(outcome):
    """Collect exact source anchors, in recorded order, without deriving row IDs."""
    refs = {}
    stack = [outcome.get('evidence')]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if isinstance(value.get('table'), str) and value['table'] in KEYS and isinstance(value.get('key'), list):
                try:
                    key = row_key(value)
                except (TypeError, ValueError):
                    pass
                else:
                    if [k[0] for k in key[1]] == list(KEYS[key[0]]):
                        refs.setdefault(key, value)
            else:
                stack.extend(reversed(list(value.values())))
        elif isinstance(value, list):
            stack.extend(reversed(value))
    return list(refs.values())
