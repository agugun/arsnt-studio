"""Core rock dataset v1 transport validation and native source plot projection."""
from collections import Counter
import json
import re

from . import fluid_data as fd, rock_origin_data as origin

SCHEMA = {'name': 'arsnt.rock_qc_dataset', 'version': 1}
KEYS = {t: ('version_id', 'satnum', x) for t, x in
        [('swof','sw'), ('sgof','sg'), ('swfn','sw'), ('sgfn','sg'), ('sof3','so')]}
KEYS['rock'] = ('version_id', 'region')
PLOTS = {'swof': [('krw','krow'), ('pcow',)], 'sgof': [('krg','krog'), ('pcog',)],
         'swfn': [('krw',), ('pcow',)], 'sgfn': [('krg',), ('pcog',)], 'sof3': [('krow','krog')]}
FIELDS = set(('schema revision saturation_family grid_cells region_sources rocknum_rock_evidence '
              'derived_end_points stored_source_fingerprint tables rule_catalog outcomes counts scope_gaps '
              'engineering_eligibility').split())
NAMES = {'sw':'Water saturation (Sw)', 'sg':'Gas saturation (Sg)', 'so':'Oil saturation (So)',
         'pcow':'Pcow = Po − Pw', 'pcog':'Pcog = Pg − Po', 'krw':'Krw', 'krow':'Krow',
         'krg':'Krg', 'krog':'Krog'}
COLORS = ['#007DB8', '#D97706', '#009E73', '#9A65C7', '#C64949', '#557F21']


def require(ok, message):
    if not ok:
        raise ValueError('Invalid or unsupported rock QA/QC: ' + message)


def schema(value):
    return isinstance(value, dict) and value == SCHEMA and type(value['version']) is int


def check_declaration(contract):
    command = contract.get('commands', {}).get('res qc-data')
    if not isinstance(command, dict):
        raise ValueError('This Core does not declare stored rock QA/QC. Use Load QC & Visualization or update Core.')
    fields = command.get('json')
    require(schema(command.get('dataset_schema')) and command.get('args') == '<version_id> --json'
            and isinstance(fields, list) and all(isinstance(f,str) for f in fields)
            and FIELDS <= set(fields), 'command declaration')


def refs(value):
    """Exact row references only, including from nested Core evidence."""
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            if isinstance(v.get('table'),str) and v['table'] in KEYS and isinstance(v.get('key'), list):
                yield v
            else:
                stack.extend(reversed(list(v.values())))
        elif isinstance(v, list):
            stack.extend(reversed(v))


def parse_dataset(stdout, code, version, stderr=''):
    if code != 0:
        raise ValueError(f'Core refused stored rock QA/QC (exit {code}): {stderr.strip()[:1500] or "no diagnostic returned"}')
    try:
        d = json.loads(stdout, parse_constant=fd._no_constant, parse_float=fd._strict_float,
                       object_pairs_hook=fd._unique_object)
        require(isinstance(d,dict) and FIELDS <= d.keys() and schema(d['schema']), 'response schema')
        rev = d['revision']
        require(fd._positive(version) and type(rev['id']) is int and rev['id']==version
                and fd._positive(rev['res_model_id']) and fd._positive(rev['version'])
                and rev['unit_system'] in ('METRIC','FIELD')
                and all(isinstance(rev[k],str) for k in ('model_name','origin','status')), 'revision')
        require(d['engineering_eligibility']=='not_evaluated' and d['saturation_family'] in
                ('SWOF','SWFN','mixed','none'), 'family or eligibility')
        f=d['stored_source_fingerprint']
        require(f['algorithm']=='sha256' and f['format'] in ('arsnt.rock_qc_source.v1', 'arsnt.rock_qc_source.v2') and re.fullmatch('[0-9a-f]{64}',f['sha256']), 'fingerprint')
        if f['format'] == 'arsnt.rock_qc_source.v2':
            require(rev.get('rock_selector') in ('PVTNUM', 'ROCKNUM'), 'stored selector')
        tables, anchors = {}, set()
        for t in d['tables']:
            name=t['table']; keys=KEYS[name]
            require(name not in tables and t['key_columns']==list(keys), 'table identity')
            quantities = tuple(c for group in PLOTS[name] for c in group) if name!='rock' else ('p_ref','cr')
            names=[c['name'] for c in t['columns']]
            require(len(names)==len(set(names)) and set(names)==set((*keys,*quantities)), 'column population')
            system=rev['unit_system']
            for c in t['columns']:
                col=c['name']
                if col in ('sw','sg','so'): unit='fraction'
                elif col.startswith('kr'): unit='dimensionless'
                elif col in ('pcow','pcog'): unit='bar' if system=='METRIC' else 'psi'
                elif col=='p_ref': unit='bar' if system=='METRIC' else 'psia'
                elif col=='cr': unit='1/bar' if system=='METRIC' else '1/psi'
                else: continue
                require(c['unit']==unit, 'declared source units')
            require(isinstance(t['rows'],list) and type(t['row_count']) is int and t['row_count']==len(t['rows']), 'row count')
            for row in t['rows']:
                cells=row['values']
                require(set(cells)==set(names), 'row cells')
                for cell in cells.values():
                    kind, raw=fd._pair(cell); n=cell['number']
                    require(n is None or (fd._finite(n) and kind in ('real','integer') and
                            n==(int(raw) if kind=='integer' else float(raw))), 'coordinate')
                anchor=fd.row_key(row['ref'])
                require(anchor==(name,tuple((k,*fd._pair(cells[k])) for k in keys)) and anchor not in anchors
                        and fd._pair(cells['version_id'])==('integer',str(version)), 'exact source identity')
                anchors.add(anchor)
            tables[name]=t
        require(set(tables)==set(KEYS), 'source tables')
        catalog={}
        for rule in d['rule_catalog']:
            rid=rule['rule_id']
            require(isinstance(rid,str) and rid not in catalog and type(rule['rule_version']) is int, 'rule identity')
            catalog[rid]=rule['rule_version']
        for o in d['outcomes']:
            require(o['rule_id'] in catalog and o['rule_version']==catalog[o['rule_id']]
                    and o['result'] in (*fd.RESULTS,'not_applicable') and o['applicability'] in fd.APPLICABILITY
                    and (o['scope']['table'] is None or o['scope']['table'] in KEYS) and isinstance(o['evidence'],dict)
                    and isinstance(o['reason'],str), 'outcome')
            require(all(fd.row_key(r) in anchors for r in refs(o['evidence'])), 'unresolved evidence reference')
        require(d['counts']['outcome_instances']==len(d['outcomes']), 'outcome count')
        for field, categories in [('result', (*fd.RESULTS,'not_applicable')), ('applicability',fd.APPLICABILITY)]:
            count=Counter(o[field] for o in d['outcomes'])
            require(d['counts']['by_'+field]=={k:count[k] for k in categories}, 'outcome totals')
        regions=d['region_sources']
        require(isinstance(regions,list) and {r['keyword'] for r in regions}=={'SATNUM','ROCKNUM'}
                and len(regions)==2 and all(isinstance(r['array']['state'],str) and
                isinstance(r['array']['reason'],str) for r in regions), 'region evidence')
        require(isinstance(d['scope_gaps'],list) and all(isinstance(g,str) for g in d['scope_gaps']), 'scope gaps')
        return d
    except (KeyError, TypeError, OverflowError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed rock QA/QC response.') from exc


def valid_region(row, key):
    n=row['values'][key]['number']
    return n if type(n) is int and n>0 else None


def figure(source, rows, quantities, selected=None, provenance=None):
    x=KEYS[source['table']][-1]
    traces=[]
    groups={}
    for row in rows:
        n=valid_region(row,'satnum')
        if n is not None: groups.setdefault(n,[]).append(row)
    for i,(region, group) in enumerate(groups.items()):
        for j,y in enumerate(quantities):
            points=[r for r in group if r['values'][x]['number'] is not None and r['values'][y]['number'] is not None]
            # Partition only Pc traces by declared row provenance. Do not draw a
            # connecting line through a blank-Pc stand-in, or call it measured.
            subsets = {}
            for row in points:
                item = origin.item_for_row(provenance, row) if provenance is not None else None
                basis = origin.pc_basis(item, row) if provenance is not None and y.startswith('pc') else ''
                subsets.setdefault(basis, []).append(row)
            for basis, subset in subsets.items():
                blank = basis == 'Pc not given — stored zero'
                item = origin.item_for_row(provenance, subset[0]) if provenance is not None else None
                suffix = (' · ' + basis) if basis else (
                    ' · ' + origin.ORIGINS.get(item['state'], item['state']) if item else '')
                traces.append({'type':'scatter','mode':'lines+markers' if len(subset)==len(group) and not blank else 'markers',
                    'name':f'SATNUM {region} · {NAMES[y]}'+suffix,
                    'x':[r['values'][x]['number'] for r in subset],'y':[r['values'][y]['number'] for r in subset],
                    'customdata':[r['ref'] for r in subset],'meta':{'role':'rock_row'},
                    'marker':{'color':'#D97706' if blank else COLORS[(2*i+j)%len(COLORS)],
                              'symbol':'diamond' if blank or j else 'circle','size':10 if blank else 7}})
    if not traces: return None
    # Keep blank-Pc symbols visible when other SATNUMs share the same zero.
    traces.sort(key=lambda t: "Pc not given — stored zero" in t["name"])
    if selected is not None:
        key=fd.row_key(selected)
        markers=[(x,y,ref) for t in traces for x,y,ref in zip(t['x'],t['y'],t['customdata']) if fd.row_key(ref)==key]
        if markers:
            traces.append({'type':'scatter','mode':'markers','name':'Selected row','x':[m[0] for m in markers],
                           'y':[m[1] for m in markers],'customdata':[m[2] for m in markers],
                           'meta':{'role':'rock_row'},'marker':{'color':'#E33C8D','symbol':'diamond','size':12},
                           'showlegend':False})
    unit=next(c['unit'] for c in source['columns'] if c['name']==quantities[0])
    return {'data':traces,'layout':{'title':{'text':source['table'].upper()+' — stored values'},
           'xaxis':{'title':{'text':NAMES[x]+' (fraction)'}},
           'yaxis':{'title':{'text':' / '.join(NAMES[y] for y in quantities)+f' ({unit})'}}}}
