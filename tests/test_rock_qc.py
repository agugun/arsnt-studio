"""Actual merged Core #476 source recordings and native Rock QA/QC."""
import gzip
import json
from pathlib import Path

import pytest

from arsnt_studio import rock_data as rd, fluid_data as fd
from arsnt_studio.rock_view import RockStoredView
from arsnt_studio.workbench import NativeQCWorkbench

FIX=Path(__file__).parent/'fixtures'


def raw(name='first'):
    with gzip.open(FIX/f'rock-qc-v1-{name}.json.gz','rt') as f:return f.read()


def data(name='first'):
    return rd.parse_dataset(raw(name),0,1)


def table(d,name):
    return next(t for t in d['tables'] if t['table']==name)


@pytest.mark.parametrize('name,family,unit',[('first','SWOF','bar'),('second','SWFN','psi'),
                                           ('mixed','mixed','psi'),('empty','none','bar')])
def test_real_core_envelope(name,family,unit):
    d=data(name)
    assert d['saturation_family']==family
    assert d['engineering_eligibility']=='not_evaluated'
    assert next(c['unit'] for c in table(d,'swof')['columns'] if c['name']=='pcow')==unit
    if name=='mixed':assert d['region_sources'][0]['array']['state']=='refused'


def test_source_coordinates_and_region_groups():
    t=table(data(),'swof')
    f=rd.figure(t,t['rows'],('krw','krow'))
    assert len(f['data'])==4 and f['data'][0]['x']==[.2,.5,.8]
    assert all('SATNUM' in x['name'] for x in f['data'])
    assert f['data'][2]['x']==[.2,.6]
    p=rd.figure(t,t['rows'],('pcow',))
    assert p['data'][0]['y']==[3.,1.,-.5] and p['data'][1]['y']==[2.]
    assert p['data'][1]['mode']=='markers'
    assert len(t['rows'])==5
    assert p['layout']['yaxis']['title']['text']=='Pcow = Po − Pw (bar)'
    sf=table(data('second'),'sof3')
    assert rd.figure(sf,sf['rows'],('krow','krog'))['layout']['xaxis']['title']['text']=='Oil saturation (So) (fraction)'


@pytest.mark.parametrize('mutation', ['revision','schema','reference','numeric','unit','scope','eligibility','count'])
def test_invalid_transport_rejected(mutation):
    d=json.loads(raw())
    if mutation=='revision':d['revision']['id']=99
    elif mutation=='schema':d['schema']['version']=True
    elif mutation=='reference':d['tables'][0]['rows'][0]['ref']['key'][0]['value']='99'
    elif mutation=='numeric':d['tables'][0]['rows'][0]['values']['sw']['number']=100
    elif mutation=='unit':next(c for c in d['tables'][0]['columns'] if c['name']=='pcow')['unit']='psia'
    elif mutation=='scope':d['outcomes'][0]['scope']['table']='bad'
    elif mutation=='eligibility':d['engineering_eligibility']='pass'
    elif mutation=='count':d['counts']['outcome_instances']=-1
    with pytest.raises(ValueError):rd.parse_dataset(json.dumps(d),0,1)


def test_contract_and_refusal():
    command={'args':'<version_id> --json','dataset_schema':rd.SCHEMA,'json':list(rd.FIELDS)}
    rd.check_declaration({'commands':{'res qc-data':command}})
    with pytest.raises(ValueError,match='does not declare'):rd.check_declaration({'commands':{}})
    with pytest.raises(ValueError,match='refused'):rd.parse_dataset(raw(),1,1,'read refused')
    with pytest.raises(ValueError):rd.parse_dataset('{"a": NaN}',0,1)
    with pytest.raises(ValueError):rd.parse_dataset('{"a": 1, "a": 2}',0,1)


def test_native_view_and_exact_navigation(qtbot):
    v=RockStoredView();qtbot.addWidget(v);v.show();v._show(data())
    assert v.region_combo.currentData()==1 and v.rows_model.rowCount()==3
    v.region_combo.setCurrentIndex(0);assert v.rows_model.rowCount()==5
    v.property_combo.setCurrentIndex(1)
    v._clicked('rock_row',{'curveNumber':0,'pointNumber':2})
    idx=v.source_table.selectionModel().selectedRows()[0].row()
    assert v.rows_model.rows[idx]['values']['pcow']['number']==-.5
    assert v._figure['data'][-1]['name']=='Selected row'
    v.tabs.setCurrentIndex(1)
    i=next(i for i,o in enumerate(v.outcomes_model.rows)
           if o['result']=='fail' and list(rd.refs(o['evidence'])))
    v.outcomes_table.selectRow(i)
    ref=v.refs_combo.currentData();assert ref
    v._inspect()
    idx=v.source_table.selectionModel().selectedRows()[0].row()
    assert fd.row_key(v.rows_model.rows[idx]['ref'])==fd.row_key(ref)
    v.set_theme('dark');assert v.canvas._theme=='dark'
    v.invalidate();assert v._dataset is None and v.rows_model.rowCount()==0 and not v.inspect.isEnabled()
    # A stale worker cannot repopulate.
    v._finished(v._generation-1,data(),'')
    assert v._dataset is None


def test_workbench_selection_and_stale_clear(qtbot, monkeypatch):
    w=NativeQCWorkbench();qtbot.addWidget(w)
    w.set_model_versions([{'kind':'res','model_name':'R','version_id':1,'version':1,'status':'draft'},
                          {'kind':'fluid','model_name':'F','version_id':1,'version':1,'status':'draft'}])
    w.set_active(True)
    assert w.stored_rock_btn.isEnabled() and not w.stored_fluid_btn.isEnabled()
    monkeypatch.setattr(w.stored_rock,'load',lambda c,v:w.stored_rock._show(data()))
    w.open_stored_rock(None,1)
    assert w._stored_visible and w._active_stored() is w.stored_rock and not w.approve_btn.isEnabled()
    w.select_model_version('fluid',1)
    assert not w._stored_visible and w.stored_rock._dataset is None
