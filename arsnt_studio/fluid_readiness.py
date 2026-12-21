"""Presentation-only stored pressure inventory and mapped keyword evidence.

Observed extents describe the loaded rows; they are not continuous coverage,
extrapolation assessments or simulation eligibility.
"""
from __future__ import annotations

from . import fluid_data as fd

PRESSURE_TABLES = ('pvto', 'pvdo', 'pvdg', 'pvtg', 'pvtw')
KEYWORDS = ('pvto', 'pvdo', 'pvdg', 'pvtg', 'pvtw', 'density')
PAGE_SIZE = 10


def pressure_inventory(dataset):
    groups = []
    for source in dataset['tables']:
        table = source['table']
        if table not in PRESSURE_TABLES:
            continue
        col = 'p_ref' if table == 'pvtw' else 'pressure'
        unit = next(c['unit'] for c in source['columns'] if c['name'] == col)
        by_identity = {}
        for r in source['rows']:
            v = r['values']
            region = v['pvtnum']['number']
            branch = v['rs']['number'] if table == 'pvto' else None
            valid = (type(region) is int and region > 0 and
                     (table != 'pvto' or branch is not None) and
                     (table != 'pvtg' or v['rv']['number'] is not None))
            identity = (fd._pair(v['pvtnum']), fd._pair(v['rs']) if table == 'pvto' else None) if valid else None
            g = by_identity.setdefault(identity, {
                'table': table, 'region': region if valid else None,
                'branch': (fd.cell_text(v['rs'])+' '+next(c['unit'] for c in source['columns'] if c['name']=='rs'))
                          if table == 'pvto' and valid else
                          'pressure levels' if table == 'pvtg' and valid else '—',
                'unit': unit, 'column': col, 'rows': [], 'points': [],
                'kind': 'reference pressure' if table == 'pvtw' else 'stored pressure points',
                'identity_valid': valid,
            })
            g['rows'].append(r)
            p = v[col]['number']
            if valid and p is not None:
                # Retain finite source observations, including finite physical
                # bound violations; Studio does not decide which rows are valid.
                g['points'].append((p, r['ref']))
        for g in by_identity.values():
            vals = [p for p,_ in g['points']]
            g['minimum'] = min(vals) if vals else None
            g['maximum'] = max(vals) if vals else None
            g['omitted'] = len(g['rows']) - len(vals)
            g['number'] = len(groups) + 1
            groups.append(g)
    return groups


def keyword_evidence(dataset):
    """Keep only declared mapped outcomes; explicitly represent missing evidence."""
    tables = {s['table']:s for s in dataset['tables']}
    rows = []
    for table in KEYWORDS:
        for rule in (f'fluid.table_presence.{table}', f'fluid.region.{table}.coverage'):
            matches = [o for o in dataset['outcomes'] if o.get('rule_id') == rule]
            expected_scope = table
            result = None
            if len(matches) == 1:
                o = matches[0]
                e = o['evidence']
                if (type(o.get('rule_version')) is int and o['rule_version'] == 1 and
                        o['scope'].get('table') == expected_scope and
                        (rule.startswith('fluid.region.') or
                         (type(e.get('row_count')) is int and e['row_count'] == tables[table]['row_count']))):
                    result = o
            rows.append({'table':table,'rule':rule,'count':tables[table]['row_count'],'outcome':result})
    matches = [o for o in dataset['outcomes'] if o.get('rule_id') == 'fluid.region.contiguous']
    o = matches[0] if len(matches) == 1 and type(matches[0].get('rule_version')) is int and matches[0]['rule_version']==1 and matches[0]['scope'].get('table')=='all' else None
    rows.append({'table':'all','rule':'fluid.region.contiguous','count':None,'outcome':o})
    return rows


def state(row):
    o = row['outcome']
    if o is None:
        return 'Unavailable'
    if o['applicability'] == 'not_applicable':
        return 'Not applicable'
    if o['result'] == 'not_evaluated' or o['applicability'] != 'applicable':
        return 'Not evaluated'
    if row['rule'].startswith('fluid.table_presence.'):
        return 'Present' if o['result'] == 'pass' else 'Required table missing'
    return 'Predicate pass' if o['result'] == 'pass' else 'Predicate fail'


def format_value(value):
    return '—' if value is None else str(value)


def figure(groups, chosen=None):
    """Plot actual pressure points only; no connecting segments or inferred span."""
    if not groups:
        return None
    units = {g['unit'] for g in groups}
    if len(units) != 1:  # no silent mixed unit axis
        return None
    traces = []
    for i,g in enumerate(groups):
        if not g['points']:
            continue
        traces.append({'type':'scatter','mode':'markers','name':str(g['number']),
                       'x':[p for p,_ in g['points']], 'y':[i]*len(g['points']),
                       'customdata':[ref for _,ref in g['points']],
                       'meta':{'role':'pressure_inventory','group':g['number']},
                       'marker':{'color':'#E33C8D' if chosen==g['number'] else
                                 '#D97706' if g['table']=='pvtw' else '#007DB8',
                                 'symbol':'diamond' if g['table']=='pvtw' else 'circle','size':8},
                       'showlegend':False})
    if not traces:
        return None
    return {'data':traces,'layout':{'title':{'text':'Stored pressure observations'},
        'xaxis':{'title':{'text':f"Stored pressure ({next(iter(units))})"}},
        'yaxis':{'title':{'text':'Inventory row'},'category_labels':[str(g['number']) for g in groups],
                 'range':[-.5,len(groups)-.5],'autorange':'reversed'}}}
