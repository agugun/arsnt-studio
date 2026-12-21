"""Read-only presentation of Core's captured fluid laboratory match evidence.

No pressure matching, EOS calculation, unit conversion or fit calculation.
Pointer and population checks below validate the transport, not engineering.
"""
from __future__ import annotations

import math
import re

from .fluid_data import KINDS

# Declared v1 property identities, units and source series. Not tolerance rules.
PROPERTIES = {
    'fluid.lab_match.cce.relative_volume': ('CCE relative volume', 'cce', 'relative_volume', 'cce', 'relative_volume',
                                           'V/Vsat', 'CCE relative to saturation volume'),
    'fluid.lab_match.dl.bo': ('DL oil FVF (Bo_D)', 'dl', 'bo', 'dl_lab_steps', 'bo_d',
                              'rm3/sm3', 'DL relative to residual oil'),
    'fluid.lab_match.dl.rs': ('DL solution GOR (Rs_D)', 'dl', 'rs', 'dl_lab_steps', 'rs_d',
                              'sm3/sm3', 'DL ideal gas at standard conditions, relative to residual oil'),
    'fluid.lab_match.dl.oil_density': ('DL oil density', 'dl', 'oil_density', 'dl_lab_steps', 'oil_density',
                                       'kg/m3', 'DL oil at the experiment pressure'),
    'fluid.lab_match.viscosity.mu_o': ('Oil viscosity', 'viscosity', 'mu_o', 'viscosity', 'mu_o',
                                       'cP', 'reservoir-fluid oil viscosity'),
}
MODES = ('Pressure overlay', 'Lab vs model', 'Signed residual', 'Percentage residual')
STATS = ('aare_pct', 'rmse', 'max_absolute_error', 'mean_signed_error')


def require(ok, field):
    if not ok:
        raise ValueError(f'Invalid or unsupported laboratory evidence: {field}.')


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def scalar(v):
    require(isinstance(v, dict) and isinstance(v.get('kind'), str) and v['kind'] in KINDS
            and isinstance(v.get('value'), str), 'typed source value')


def observation(o, prefix):
    require(isinstance(o, dict), 'observation')
    require(isinstance(o.get('pointer'), str) and re.fullmatch(re.escape(prefix) + r'/(0|[1-9][0-9]*)',
                                                               o['pointer']), 'source pointer')
    for raw, key, issue in (('pressure', 'pressure_bar', 'pressure_issue'), ('value', 'numeric_value', 'value_issue')):
        scalar(o[raw])
        v, reason = o[key], o[issue]
        require((number(v) and reason is None and o[raw]['kind'] in ('integer', 'real'))
                or (v is None and isinstance(reason, str) and bool(reason)), 'display observation')
        if v is not None:
            require(float(o[raw]['value']) == v, 'typed observation coordinate')


def plottable(o):
    return o['pressure_bar'] is not None and o['numeric_value'] is not None


def validate(evidence, version):
    """Validate the optional lab section separately from the stored PVT envelope."""
    try:
        require(isinstance(evidence, dict), 'section')
        e = evidence
        require(type(e['version_id']) is int and e['version_id'] == version, 'revision')
        require(e['unit_system'] == 'METRIC' and e['pressure_unit'] == 'bar absolute'
                and type(e['pressure_round_decimals']) is int and e['pressure_round_decimals'] == 3, 'basis')
        sel = e['artifact_selection']
        require(isinstance(sel, dict) and sel['state'] in ('verified', 'refused', 'unavailable')
                and isinstance(sel['reason'], str), 'artifact selection')
        captured = sel['state'] == 'verified'
        if captured:
            require(e['source_state'] == 'captured_payload' and e['artifact_trust'] == 'registry_bytes_verified'
                    and type(e['payload_schema']) is int and e['payload_schema'] == 1
                    and isinstance(e['payload_sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', e['payload_sha256'])
                    and e['payload_sha256'] == sel['registered_sha256']
                    and all(type(sel[k]) is int and sel[k] > 0 for k in
                            ('report_file_id', 'payload_file_id', 'registered_size_bytes')), 'artifact identity')
        else:
            require(e['source_state'] == 'payload_unavailable' and e['artifact_trust'] == 'unavailable'
                    and all(e[k] is None for k in ('payload_schema', 'payload_sha256', 'sample')), 'unavailable source')
        if e['sample'] is not None:
            scalar(e['sample'])
        require(isinstance(e['series'], list), 'series list')
        series = {}
        for s in e['series']:
            r = s['rule']
            rid = r['rule_id']
            require(rid in PROPERTIES and rid not in series, 'property identity')
            _, ls, lc, ms, mc, unit, basis = PROPERTIES[rid]
            require(type(r['version']) is int and r['version'] == 1 and
                    tuple(r[k] for k in ('lab_series', 'lab_column', 'model_series', 'model_column', 'unit', 'basis'))
                    == (ls, lc, ms, mc, unit, basis), 'property basis')
            models, pairs, invalid = s['model_observations'], s['pairs'], s['invalid_model_pressures']
            require(all(isinstance(a, list) for a in (models, pairs, invalid)), 'source populations')
            require(type(s['model_count']) is int and s['model_count'] == len(models), 'model count')
            model_by_ref = {}
            for o in models:
                observation(o, '/model/' + ms)
                require(o['pointer'] not in model_by_ref, 'duplicate model pointer')
                model_by_ref[o['pointer']] = o
            require(invalid == [o for o in models if o['pressure_issue'] is not None], 'invalid model population')
            seen, matched, relative = set(), 0, 0
            for p in pairs:
                lab, candidates = p['lab'], p['model_candidates']
                observation(lab, '/lab/' + ls)
                require(lab['pointer'] not in seen, 'duplicate lab pointer')
                seen.add(lab['pointer'])
                require(isinstance(candidates, list), 'model candidates')
                refs = set()
                for o in candidates:
                    observation(o, '/model/' + ms)
                    ref = o['pointer']
                    require(ref not in refs and model_by_ref.get(ref) == o, 'candidate identity')
                    refs.add(ref)
                require(p['state'] in ('matched', 'invalid', 'ambiguous', 'unmatched')
                        and isinstance(p['reason'], str) and bool(p['reason']), 'pair state')
                require(p['rounded_pressure_bar'] is None or number(p['rounded_pressure_bar']), 'pair pressure key')
                if p['state'] == 'matched':
                    require(len(candidates) == 1 and plottable(lab) and plottable(candidates[0])
                            and number(p['residual']) and number(p['rounded_pressure_bar']), 'matched pair')
                    matched += 1
                    if p['residual_pct'] is None:
                        require(isinstance(p['relative_reason'], str) and bool(p['relative_reason']),
                                'undefined relative residual')
                    else:
                        require(number(p['residual_pct']) and p['relative_reason'] is None, 'relative residual')
                        relative += 1
                else:
                    require(all(p[k] is None for k in ('residual', 'residual_pct', 'relative_reason')),
                            'excluded residual')
            st = s['statistics']
            for k, count in (('lab_count', len(pairs)), ('matched_count', matched),
                             ('excluded_count', len(pairs)-matched), ('relative_count', relative),
                             ('relative_excluded_count', matched-relative)):
                require(type(st[k]) is int and st[k] == count, 'coverage count')
            for k in STATS:
                require(number(st[k]) if (relative if k == 'aare_pct' else matched) else st[k] is None,
                        'statistics availability')
            # Cross-check only the published population state, never re-pair or compute fit.
            expected = ('payload_unavailable' if not captured else 'no_lab_rows' if not pairs else
                        'model_unavailable' if not models else 'no_matches' if not matched else
                        'partial' if matched != len(pairs) else 'complete')
            require(s['state'] == expected and (captured or not (models or pairs)), 'series state')
            series[rid] = s
        require(set(series) == set(PROPERTIES), 'complete property identities')
        return series
    except (KeyError, TypeError, OverflowError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed laboratory evidence.') from exc


def raw(cell):
    return cell['value'] if cell['kind'] in ('integer', 'real') else f"{cell['kind']}: {cell['value']}"


def display(v):
    return '—' if v is None else str(v)


def make_figure(series, mode, selected=None):
    """Native canvas specification; anchor each point to exact scoped JSON reference."""
    prop = PROPERTIES[series['rule']['rule_id']]
    title, unit = prop[0], prop[5]
    pairs = series['pairs']
    matched = [p for p in pairs if p['state'] == 'matched']
    model_pairs = {}
    for p in matched:
        model_pairs.setdefault(p['model_candidates'][0]['pointer'], []).append(p['lab']['pointer'])
    traces = []

    def add(name, entries, color, symbol='circle', highlight=False):
        if not entries:
            return
        traces.append({'type': 'scatter', 'mode': 'markers', 'name': name,
                       'meta': {'role': 'fluid_lab_point'},
                       'x': [k[0] for k in entries], 'y': [k[1] for k in entries],
                       'customdata': [k[2] for k in entries],
                       'marker': {'color': color, 'symbol': symbol, 'size': 12 if highlight else 7},
                       'showlegend': not highlight})

    if mode == MODES[0]:
        for is_matched, label, color in ((True, 'Lab (paired)', '#007DB8'), (False, 'Lab (excluded)', '#D97706')):
            add(label, [(p['lab']['pressure_bar'], p['lab']['numeric_value'], ('lab', p['lab']['pointer']))
                        for p in pairs if (p['state'] == 'matched') == is_matched and plottable(p['lab'])], color)
        add('EOS observations', [(o['pressure_bar'], o['numeric_value'], ('model', o['pointer']))
                                 for o in series['model_observations'] if plottable(o)], '#009E73', 'diamond')
        x_label, y_label = 'Pressure (bar absolute)', f'{title} ({unit})'
    else:
        x_key = 'numeric_value' if mode == MODES[1] else 'pressure_bar'
        add('Matched pairs', [(p['lab'][x_key],
                               p['model_candidates'][0]['numeric_value'] if mode == MODES[1] else
                               p['residual'] if mode == MODES[2] else p['residual_pct'],
                               ('lab', p['lab']['pointer']))
                              for p in matched if mode != MODES[3] or p['residual_pct'] is not None], '#007DB8')
        if mode == MODES[1]:
            x_label, y_label = f'Lab ({unit})', f'EOS ({unit})'
        else:
            x_label = 'Lab pressure (bar absolute)'
            y_label = f'Model − lab ({unit})' if mode == MODES[2] else 'Signed relative residual (%)'
    if not traces:
        return None
    # Reference lines are visual guides, not fabricated observations or selectable anchors.
    layout = {'title': {'text': f'{title} — {mode}'},
              'xaxis': {'title': {'text': x_label}}, 'yaxis': {'title': {'text': y_label}}}
    if mode != MODES[0]:
        xs = list(traces[0]['x'])
        ys = list(traces[0]['y'])
        if mode == MODES[1]:
            ends = [min(xs + ys), max(xs + ys)]
            if ends[0] == ends[1]:
                pad = abs(ends[0]) * .1 or 1.
                ends = [ends[0]-pad, ends[1]+pad]
            xx, yy, label = ends, ends, 'Identity: y = x'
        else:
            xx, yy, label = [min(xs), max(xs)], [0., 0.], 'Zero residual'
            if xx[0] == xx[1]:
                pad = abs(xx[0]) * .1 or 1.
                xx = [xx[0]-pad, xx[1]+pad]
        traces.append({'type': 'scatter', 'mode': 'lines', 'name': label,
                       'x': xx, 'y': yy, 'line': {'color': '#8993A1', 'dash': 'dash'}})
    if selected:
        anchors = {selected}
        if mode == MODES[0] and selected[0] == 'lab':
            for p in matched:
                if selected[1] == p['lab']['pointer']:
                    anchors.add(('model', p['model_candidates'][0]['pointer']))
        elif mode != MODES[0] and selected[0] == 'model':
            anchors.update(('lab', ref) for ref in model_pairs.get(selected[1], ()))
        points = [(x, y, ref) for t in traces if 'customdata' in t
                  for x, y, ref in zip(t['x'], t['y'], t['customdata']) if ref in anchors]
        add('Selected evidence', points, '#E33C8D', 'diamond', highlight=True)
    return {'data': traces, 'layout': layout}
