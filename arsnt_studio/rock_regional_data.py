"""Core-derived endpoint and region presentation. Never calculate rock rules."""
from . import fluid_data as fd

GROUPS = {
    'Oil-water endpoints': ('swc','sorw','mobile_oil'),
    'Mobile oil window': ('mobile_oil',),
    'Gas endpoints': ('sgc','sg_max','sorg'),
    'Endpoint relative permeability': ('krw_at_sorw','kro_swof','kro_sgof'),
    'Capillary pressure endpoints': ('pc_max','pc_at_max_sw'),
}
LABELS = {'swc':'Swc','sorw':'Sorw','mobile_oil':'Mobile oil',
          'sgc':'Sgc','sg_max':'Sg max','sorg':'Sorg',
          'krw_at_sorw':'Krw at Sorw','kro_swof':'Kro (SWOF shape)','kro_sgof':'Kro (SGOF shape)',
          'pc_max':'Pcow max','pc_at_max_sw':'Pcow at max Sw'}
COLORS = ('#007DB8','#D97706','#009E73')
SAT = ('swof','sgof','swfn','sgfn','sof3')
BASES = ('stored SWOF/SGOF rows','SWFN/SGFN with krow/krog interpolated from SOF3 (core.satfun.swof_sgof)')


def require(ok, message):
    if not ok: raise ValueError('Invalid regional rock evidence: '+message)


def scalar(c):
    fd._pair(c)
    return c


def typed_id(c):
    k,v=fd._pair(c)
    if k=='integer':
        n=int(v)
        if n>0 and str(n)==v:return n
    return None


def unit(group, system):
    if group=='Capillary pressure endpoints':return 'bar' if system=='METRIC' else 'psi'
    if group=='Endpoint relative permeability':return 'dimensionless'
    return 'fraction'


def state(outcome):
    if outcome is None:return 'Unavailable'
    return outcome['result'].replace('_',' ')


def source_refs(value):
    stack=[value]
    while stack:
        v=stack.pop()
        if isinstance(v,dict):
            if isinstance(v.get('table'),str) and v['table'] in SAT and isinstance(v.get('key'),list):
                yield v
            else:
                stack.extend(reversed(list(v.values())))
        elif isinstance(v,list):
            stack.extend(reversed(v))


def mobile_outcome(row):
    return next((o for o in row['diagnostics'] if o['rule_id']=='rock.notebook.scal.mobile_oil_window'),None)


def mobile_guide(row):
    value=(mobile_outcome(row) or {}).get('evidence',{}).get('constant')
    return value if fd._finite(value) else None


def guide(name,value,count,color='#8993A1'):
    return {'type':'scatter','mode':'lines','name':name,
            'x':[-.5,count-.5],'y':[value,value],'line':{'color':color,'dash':'dash'}}


def projection(data):
    """Validate optional evidence; parent source plots survive a refusal."""
    try:
        sources={t['table']:t for t in data['tables']}
        anchors={fd.row_key(r['ref']):r for t in sources.values() for r in t['rows']}
        system=data['revision']['unit_system']
        require(system in ('METRIC','FIELD'),'unit basis')
        records={}
        identities={typed_id(r['values']['satnum']) for t in SAT for r in sources[t]['rows']}
        identities.discard(None)
        outcomes=data['outcomes']
        scoped={}
        for o in outcomes:
            if o['rule_id'].startswith('rock.notebook.scal.') and 'satnum' in o['scope']:
                n=typed_id(o['scope']['satnum'])
                if n is not None:scoped.setdefault(n,[]).append(o)
        for ep in data['derived_end_points']:
            n=typed_id(ep['satnum'])
            require(n is not None and n not in records and n in identities,'endpoint SATNUM')
            require(ep['basis'] in BASES and ep['derived_by']=='arsnt/notebooks/res_qc_lib.py::end_points'
                    and type(ep['sgof_present']) is bool,'endpoint basis')
            require(set(ep['values'])==set(LABELS) and
                    all(v is None or fd._finite(v) for v in ep['values'].values()),'endpoint coordinates')
            refs=ep['source_rows']
            require(isinstance(refs,list) and bool(refs),'endpoint sources')
            seen=set()
            for ref in refs:
                key=fd.row_key(ref)
                require(key in anchors and key[0] in SAT and key not in seen
                        and typed_id(anchors[key]['values']['satnum'])==n,'endpoint source identity')
                seen.add(key)
            records[n]=ep
        endpoint_rows=[]
        for n in sorted(identities):
            ep=records.get(n)
            diagnostics=scoped.get(n,[])
            refs={}
            for ref in (ep['source_rows'] if ep else []):
                refs[fd.row_key(ref)]=ref
            for o in diagnostics:
                for ref in source_refs(o['evidence']):
                    key=fd.row_key(ref)
                    require(key in anchors and typed_id(anchors[key]['values']['satnum'])==n,
                            'endpoint diagnostic source identity')
                    refs.setdefault(key,ref)
            endpoint_rows.append({'satnum':n,'record':ep,'diagnostics':diagnostics,'source_rows':list(refs.values())})
        region_rows=[]
        for src in data['region_sources']:
            require(src['keyword'] in ('SATNUM','ROCKNUM') and src['source'] in ('absent','file','constant'),'region source')
            arr=src['array']
            require(arr['state'] in ('verified','unavailable','refused','not_read','not_applicable')
                    and isinstance(arr['reason'],str),'region state')
            values=src['distinct_values']
            require(values is None or isinstance(values,list),'region population')
            for v in values or []:
                scalar(v['value'])
                require(type(v['cells']) is int and v['cells']>=0,'region cell count')
            if src['source']=='file':
                require((arr['state']=='verified')==src['values_read'] and
                        (arr['state']=='verified' or values is None),'file population state')
            if src['source']=='absent':require(values is None,'absent population')
            if src['source']=='constant':scalar(src['const_value'])
            region_rows.append(src)
        coverage=[o for o in outcomes if o['rule_id'].startswith(('rock.region.satnum.tables_cover.','rock.region.satnum.tables_used.'))]
        correspondence=data['rocknum_rock_evidence']
        require(correspondence['rule'] is None and isinstance(correspondence['note'],str),'ROCKNUM rule')
        rocknum=next(s for s in region_rows if s['keyword']=='ROCKNUM')
        require(correspondence['rocknum_source']==rocknum['source'] and correspondence['rocknum_array_state']==rocknum['array']['state']
                and correspondence['rocknum_values']==rocknum['distinct_values'],'ROCKNUM evidence mismatch')
        require(correspondence['rock_regions']==[{'kind':r['values']['region']['kind'],'value':r['values']['region']['value']}
                                                for r in sources['rock']['rows']],'ROCK regions')
        cr={}
        for o in outcomes:
            if o['rule_id']!='rock.notebook.rock.cr_range':continue
            e=o['evidence']; key=fd.row_key(e['row'])
            require(key in anchors and key[0]=='rock' and key not in cr,'compressibility source')
            if o['result'] in ('pass','fail'):
                require(all(fd._finite(e[k]) for k in ('cr','low','high')) and e['low']<=e['high']
                        and e['cr']==anchors[key]['values']['cr']['number']
                        and e['unit']==('1/bar' if system=='METRIC' else '1/psi'),'compressibility evidence')
            cr[key]=o
        rock_rows=[{'source':r,'outcome':cr.get(fd.row_key(r['ref']))} for r in sources['rock']['rows']]
        return {'endpoints':endpoint_rows,'regions':region_rows,'coverage':coverage,'rocknum':correspondence,
                'rock':rock_rows,'system':system,'grid_cells':data['grid_cells']}
    except (KeyError,TypeError,OverflowError,AttributeError,StopIteration,RecursionError) as exc:
        raise ValueError('Malformed regional rock evidence.') from exc


def endpoint_figure(rows, group, system, selected=None):
    traces=[]
    for i,key in enumerate(GROUPS[group]):
        points=[(j,r['record']['values'][key]) for j,r in enumerate(rows)
                if r['record'] and r['record']['values'][key] is not None]
        if points:
            traces.append({'type':'scatter','mode':'markers','name':LABELS[key],
                           'x':[j for j,_ in points],'y':[v for _,v in points],
                           'customdata':[rows[j]['satnum'] for j,_ in points],
                           'meta':{'role':'rock_endpoint'},'marker':{'color':COLORS[i],'size':8,
                           'symbol':('circle','diamond','square')[i]}})
    if not traces:return None
    if selected is not None:
        points=[(x,y) for t in traces for x,y,s in zip(t['x'],t['y'],t['customdata']) if s==selected]
        if points:
            traces.append({'type':'scatter','mode':'markers','name':'Selected region',
                           'x':[x for x,y in points],'y':[y for x,y in points],
                           'customdata':[selected]*len(points),'meta':{'role':'rock_endpoint'},
                           'marker':{'color':'#E33C8D','size':12,'symbol':'diamond'},'showlegend':False})
    if group=='Mobile oil window':
        finite_rows=[r for r in rows if r['record'] and r['record']['values']['mobile_oil'] is not None]
        guides={mobile_guide(r) for r in finite_rows}
        if len(guides)==1 and None not in guides:
            traces.append(guide('Core notebook mobile-oil guide',next(iter(guides)),len(rows)))
    return {'data':traces,'layout':{'title':{'text':'Core-derived '+group.lower()},
            'xaxis':{'title':{'text':'SATNUM'},'category_labels':[str(r['satnum']) for r in rows],
                     'range':[-.5,len(rows)-.5]},
            'yaxis':{'title':{'text':unit(group,system)}}}}


def rock_figure(rows, property_name, system, selected=None):
    key=property_name
    points=[(i,r['source']['values'][key]['number']) for i,r in enumerate(rows)
            if typed_id(r['source']['values']['region']) is not None and r['source']['values'][key]['number'] is not None]
    if not points:return None
    u=('bar' if system=='METRIC' else 'psia') if key=='p_ref' else ('1/bar' if system=='METRIC' else '1/psi')
    name='Reference pressure' if key=='p_ref' else 'Rock compressibility'
    traces=[{'type':'scatter','mode':'markers','name':name,'x':[i for i,v in points],'y':[v for i,v in points],
             'customdata':[i for i,v in points],'meta':{'role':'rock_reference'},'marker':{'color':COLORS[0],'size':8},
             'showlegend':False}]
    if selected is not None:
        match=[(i,v) for i,v in points if i==selected]
        if match:
            i,v=match[0]
            traces.append({'type':'scatter','mode':'markers','name':'Selected row','x':[i],'y':[v],
                           'customdata':[i],'meta':{'role':'rock_reference'},
                           'marker':{'color':'#E33C8D','size':12,'symbol':'diamond'},'showlegend':False})
    if key=='cr':
        bounds=set()
        for i,_ in points:
            evidence=(rows[i]['outcome'] or {}).get('evidence',{})
            lo,hi=evidence.get('low'),evidence.get('high')
            bounds.add((lo,hi) if fd._finite(lo) and fd._finite(hi) and evidence.get('unit')==u else None)
        if len(bounds)==1 and None not in bounds:
            lo,hi=next(iter(bounds))
            traces.extend([guide('Core notebook low guide',lo,len(rows)),guide('Core notebook high guide',hi,len(rows),'#D97706')])
    return {'data':traces,'layout':{'title':{'text':f'{name} ({u}) by stored ROCK region'},
            'xaxis':{'title':{'text':'ROCK region (not verified assignment)'},'category_labels':
                     [fd.cell_text(r['source']['values']['region']) for r in rows],'range':[-.5,len(rows)-.5]},
            'yaxis':{'title':{'text':''}}}}
