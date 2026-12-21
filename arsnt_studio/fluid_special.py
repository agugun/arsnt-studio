"""Native depth/reference-property projections of reported Core outcomes (#115).

No physical calculation, inferred bounds or acceptance. Charts use stored
source values; annotations require coherent, exact Core evidence.
"""
from __future__ import annotations

import math
from . import fluid_data as fd

PLOTS = {
    'rsvd': (('rs', 'depth', False),),
    'pbvd': (('pb', 'depth', False),),
    'pvtw': tuple(('pvtnum', c, False) for c in ('bw', 'mu_w', 'p_ref', 'cw', 'viscosibility')),
    'density': tuple(('pvtnum', c, False) for c in ('oil', 'water', 'gas')),
}
DEPTH = ('rsvd', 'pbvd')
NAMES = {'rs': 'Dissolved gas-oil ratio (Rs)', 'pb': 'Bubble-point pressure (Pb)',
         'oil': 'Surface oil density', 'water': 'Surface water density', 'gas': 'Surface gas density',
         'viscosibility': 'Water viscosibility'}
CHECKED = {'pvtw': ('bw', 'mu_w'), 'density': ('oil', 'water', 'gas')}
HEADERS = ('Core evidence state', 'Reference / range', 'Legacy severity', 'Core reason / source')


def title(source, spec):
    table = source['table']
    if table in DEPTH:
        return f'{NAMES[spec[0]]} vs depth'
    return f'{NAMES.get(spec[1], fd.NAMES.get(spec[1], spec[1]))} by PVTNUM'


def axis(source, col):
    unit = next(c['unit'] for c in source['columns'] if c['name'] == col)
    name = NAMES.get(col, fd.NAMES.get(col, col))
    return f'{name} ({unit})' if unit else name


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def key(ref):
    return fd.row_key(ref)


def unit(source, col):
    return next(c['unit'] for c in source['columns'] if c['name'] == col)


def evidence_row(state, limit='—', severity='—', reason='—', payload=None):
    return {'values': (state, limit, severity, reason), 'payload': payload}


def require(ok):
    if not ok:
        raise ValueError('Inconsistent Core annotation evidence')


def outcome_metadata(o, source, column, system):
    require(o['rule_version'] == 1 and type(o['rule_version']) is int
            and o['scope']['table'] == source['table'] and o['scope']['column'] == column
            and o['evidence']['unit_system'] == system)
    return o['evidence']


def depth_annotations(source, rows, spec, outcomes, system, refs):
    table, prop = source['table'], spec[0]
    label = 'Global saturated PVTO Rs' if table == 'rsvd' else 'Global all-PVTO pressure'
    keys = {key(r['ref']): r for r in rows}
    matched = [o for o in outcomes if o['rule_id'] == f'fluid.depth.{table}_range'
               and (o['scope'].get('eqlnum') is None
                    or any(r['values']['eqlnum']['number'] == o['scope'].get('eqlnum') for r in rows))]
    if len(matched) != 1:
        raise ValueError('Missing or ambiguous depth evidence')
    o = matched[0]
    e = outcome_metadata(o, source, prop, system)
    require(e['depth_unit'] == unit(source, 'depth') and e['value_unit'] == unit(source, prop)
            and {key(r) for r in e['row_refs']} >= set(keys))
    severity = o['legacy_severity']
    if o['result'] == 'not_evaluated':
        return ({k:evidence_row('not evaluated', severity=severity, reason=o['reason'], payload=o)
                 for k in keys}, set(), None, f'Core depth comparison not evaluated — {o["reason"]}.')
    require(o['applicability'] == 'applicable' and o['result'] in ('pass', 'fail')
            and finite(e['reference_max']) and finite(e['comparison_limit'])
            and e['reference_rows'] and all(key(r) in refs and r['table'] == 'pvto' for r in e['reference_rows']))
    points = {}
    for p in e['points']:
        k = key(p['row'])
        require(k in keys and k not in points and type(p['exceeds_limit']) is bool
                and finite(p['value']) and finite(p['depth'])
                and p['value'] == keys[k]['values'][prop]['number']
                and p['depth'] == keys[k]['values']['depth']['number'])
        points[k] = p
    require(set(points) == set(keys))
    failed = {k for k,p in points.items() if p['exceeds_limit']}
    require(failed == {key(p['row']) for p in e['violating_points']}
            and bool(failed) == (o['result'] == 'fail'))
    prefix = f'{label}: {e["reference_max"]} {e["value_unit"]}'
    limit = f'{e["comparison_limit"]} {e["value_unit"]}'
    details = {k:evidence_row('above limit' if k in failed else 'within limit', limit, severity,
                             'EQLNUM result: '+o['reason'], o) for k in keys}
    return details, failed, e['comparison_limit'], (
        f'{prefix}; effective comparison limit {limit} · {len(e["reference_rows"])} tied PVTO source rows. '
        'Global legacy comparison only, not local saturation; profile connects stored points.')


def add_exclusivity(details, outcomes, note):
    for o in outcomes:
        if o.get('rule_id') != 'fluid.depth.rsvd_pbvd_exclusive':
            continue
        try:
            overlap = {key(r) for r in o['evidence']['relevant_refs']} if o['result'] == 'fail' else set()
            relevant = details.keys() & overlap
            for k in relevant:
                d = details[k]
                state,lim,sev,reason = d['values']
                d['values'] = (state,lim,sev,reason+'; overlapping RSVD/PBVD EQLNUM (Core error)')
                d['payload'] = [d['payload'],o]
            if relevant:
                note += ' RSVD/PBVD exclusivity violation (Core error; inspect diagnostics).'
            elif o['result'] == 'not_evaluated':
                note += ' RSVD/PBVD exclusivity not evaluated: ' + str(o['reason']) + '.'
        except (KeyError,TypeError,ValueError,AttributeError):
            note += ' Exclusivity evidence unavailable.'
    return note


def region_annotations(source, rows, spec, outcomes, system):
    table, prop = source['table'], spec[1]
    keys = {key(r['ref']):r for r in rows}
    if prop not in CHECKED.get(table, ()):
        return ({k:evidence_row('reference value only', reason='No mapped plausibility range for this property')
                 for k in keys}, set(), None, 'Stored reference property; no pressure-dependent curve or mapped range.')
    matched = [o for o in outcomes if o['rule_id'] == f'fluid.plausibility.{table}.{prop}']
    details, failed, limits = {}, set(), set()
    for o in matched:
        e = o['evidence']
        anchor = e.get('row_ref')
        if anchor is None:
            continue
        k = key(anchor)
        if k not in keys:
            continue
        require(k not in details)
        e = outcome_metadata(o, source, prop, system)
        require(e['unit'] == unit(source, prop) and e['pvtnum'] == keys[k]['values']['pvtnum']['number'])
        lo, hi = e['lower'], e['upper']
        observed = keys[k]['values'][prop]
        require(e['observed'] == {name: observed[name] for name in ('kind', 'value')})
        if o['result'] == 'not_evaluated':
            details[k] = evidence_row('not evaluated', severity=o['legacy_severity'], reason=o['reason'], payload=o)
            continue
        require(o['applicability'] == 'applicable' and o['result'] in ('pass','fail') and
                finite(lo) and finite(hi) and lo <= hi and finite(e['numeric_value']) and
                e['numeric_value'] == observed['number'])
        direction = e['violation_direction']
        require((o['result'] == 'pass' and direction is None) or
                (o['result'] == 'fail' and direction in ('below','above')))
        if direction:
            failed.add(k)
        limits.add((lo, hi))
        details[k] = evidence_row(direction or 'within range', f'{lo} – {hi} {e["unit"]}',
                                  o['legacy_severity'], o['reason'], o)
    require(len(limits) <= 1)
    for k in keys:
        details.setdefault(k,evidence_row('not evaluated',reason='No matching Core row evidence'))
    bounds = next(iter(limits), None)
    status = (f'Indicative inclusive legacy range {bounds[0]} – {bounds[1]} {unit(source,prop)}; not acceptance limits.'
              if bounds else 'Core plausibility range unavailable; stored observations only.')
    return details, failed, bounds, status


def project(source, rows, spec, outcomes, system, tables, selected=None):
    table = source['table']
    depth = table in DEPTH
    xcol,ycol,_ = spec
    refs = {key(row['ref']) for t in tables if depth and t['table'] == 'pvto' for row in t['rows']}
    try:
        if depth:
            details, flagged, guide, note = depth_annotations(source, rows, spec, outcomes, system, refs)
        else:
            details, flagged, guide, note = region_annotations(source, rows, spec, outcomes, system)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        details = {key(r['ref']): evidence_row('not evaluated', reason='Unsupported or inconsistent annotation')
                   for r in rows}
        flagged, guide = set(), None
        note = 'Core annotation unavailable or inconsistent; stored observations only.'
    if depth:
        note = add_exclusivity(details, outcomes, note)
    traces = []
    categories = []
    entries = []
    omitted = 0
    for r in rows:
        v = r['values']
        region = v[fd.region_column(source)]['number']
        if type(region) is not int or region <= 0:
            omitted += 1
            continue
        x,y = v[xcol]['number'],v[ycol]['number']
        if not depth:
            categories.append(str(region))
            x = len(categories)-1
        valid = x is not None and y is not None
        omitted += not valid
        entries.append((x if valid else None, y if valid else None, r['ref'] if valid else None))
    def trace(name, points, color, mode='markers', mark='circle', highlight=False):
        if not any(p[2] is not None for p in points):
            return
        traces.append({'type':'scatter','mode':mode,'name':name,'meta':{'role':'stored_fluid_row'},
                       'x':[p[0] for p in points],'y':[p[1] for p in points],
                       'customdata':[p[2] for p in points],
                       'marker':{'color':color,'symbol':mark,'size':12 if highlight else 8},
                       'line':{'color':color},'showlegend':False})
    trace('Stored observations', entries, '#007DB8', 'lines+markers' if depth else 'markers')
    trace('Core-reported violation', [p for p in entries if p[2] and key(p[2]) in flagged],
          '#D97706', mark='diamond')
    trace('Selected source row',[p for p in entries if p[2] and key(p[2]) == selected],
          '#E33C8D', mark='diamond',highlight=True)
    if not traces:
        return None, omitted, details, note
    layout={'title':{'text':title(source,spec)},'xaxis':{'title':{'text':axis(source,xcol)}},
            'yaxis':{'title':{'text':axis(source,ycol)}}}
    if depth:
        layout['yaxis']['autorange']='reversed'
        if guide is not None:
            ys=[p[1] for p in entries if p[1] is not None]
            lo,hi=min(ys),max(ys)
            if lo==hi: lo,hi=lo-(abs(lo)*.05 or 1),hi+(abs(hi)*.05 or 1)
            traces.append({'type':'scatter','mode':'lines','x':[guide,guide],'y':[lo,hi],
                           'name':'Core global limit','line':{'color':'#64748B','dash':'dash'},
                           'customdata':[None,None],'showlegend':False})
    else:
        layout['xaxis']['category_labels'] = categories
        layout['xaxis']['range'] = [-.5,len(categories)-.5]
        if guide is not None:
            lo,hi=guide
            xr=[-.5,len(categories)-.5]
            layout['shapes']=[{'type':'rect','x0':xr[0],'x1':xr[1],'y0':lo,'y1':hi,
                               'fillcolor':'#C6E2D5'}]
            for y in guide:
                traces.append({'type':'scatter','mode':'lines','x':xr,'y':[y,y],
                               'name':'Core range boundary','line':{'color':'#64748B','dash':'dash'},
                               'customdata':[None,None],'showlegend':False})
    note += ' Blue: stored observations · Amber diamonds: Core-reported violations · Pink: selected row.'
    return {'data':traces,'layout':layout},omitted,details,note
