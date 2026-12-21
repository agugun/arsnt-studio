"""Actual Core #476 endpoint and region presentation fixtures."""
import gzip
import json
import os
from pathlib import Path

import pytest
from arsnt_studio import rock_regional_data as rd, fluid_data as fd
from arsnt_studio.rock_regional_view import RegionalRockView

FIX=Path(__file__).parent/'fixtures'
BASE=Path(os.environ.get('ARSNT_STUDIO_ROCK_FIXTURES',FIX))


def data(name='regional'):
    path=FIX/'rock-regional-v1-field.json.gz' if name=='regional' else BASE/f'rock-qc-v1-{name}.json.gz'
    with gzip.open(path,'rt') as f:return json.load(f)


def test_derived_endpoints_and_missing_gas_not_inferred():
    p=rd.projection(data())
    a,b=p['endpoints']
    assert [a['satnum'],b['satnum']]==[1,2]
    assert a['record']['values']['mobile_oil']==pytest.approx(.6)
    assert b['record']['values']['mobile_oil']==pytest.approx(.15)
    assert b['record']['values']['sgc'] is None
    assert [o['result'] for o in b['diagnostics'] if o['rule_id'].endswith('kro_connate')]==['not_applicable']
    f=rd.endpoint_figure(p['endpoints'],'Gas endpoints','FIELD')
    assert all(t['customdata']==[1] for t in f['data'])
    f=rd.endpoint_figure(p['endpoints'],'Capillary pressure endpoints','FIELD')
    assert f['data'][1]['y']==[-.5,-.3] and f['layout']['yaxis']['title']['text']=='psi'


@pytest.mark.parametrize('name', ['first','second','mixed','empty'])
def test_actual_source_basis_and_unavailable_states(name):
    p=rd.projection(data(name))
    if name=='first':
        assert p['endpoints'][1]['record'] is None
        assert p['endpoints'][1]['diagnostics'][0]['reason']=='invalid_input'
        assert p['regions'][1]['distinct_values'] is None
    elif name=='second':
        assert 'SOF3' in p['endpoints'][0]['record']['basis']
    elif name=='mixed':
        assert p['regions'][0]['array']['state']=='refused'
        assert p['regions'][0]['distinct_values'] is None
    else:
        assert not p['endpoints'] and not p['rock']


def test_region_population_and_compressibility_are_core_evidence_only():
    p=rd.projection(data())
    assert p['rocknum']['rule'] is None
    assert [v['cells'] for v in p['rocknum']['rocknum_values']]==[4,4]
    assert len(p['rocknum']['rock_regions'])==3
    assert [r['outcome']['result'] for r in p['rock']]==['pass','fail','pass']
    assert p['rock'][1]['outcome']['evidence']['high']==7e-5
    f=rd.rock_figure(p['rock'],'cr','FIELD')
    assert f['data'][0]['y']==[4.5e-5,.001,.00001]
    assert '(1/psi)' in f['layout']['title']['text']
    assert 'psia' in rd.rock_figure(p['rock'],'p_ref','FIELD')['layout']['title']['text']
    assert any(o['reason']=='missing_tables' for o in p['coverage'])


@pytest.mark.parametrize('kind',['basis','coordinate','anchor','rocknum_rule','cr_unit','region_state'])
def test_invalid_optional_evidence_refused(kind):
    d=data()
    if kind=='basis':d['derived_end_points'][0]['basis']='unknown'
    elif kind=='coordinate':d['derived_end_points'][0]['values']['swc']='unknown'
    elif kind=='anchor':d['derived_end_points'][0]['source_rows'][0]['key'][1]['value']='99'
    elif kind=='rocknum_rule':d['rocknum_rock_evidence']['rule']='invented'
    elif kind=='cr_unit':next(o for o in d['outcomes'] if o['rule_id']=='rock.notebook.rock.cr_range')['evidence']['unit']='1/bar'
    elif kind=='region_state':d['region_sources'][0]['array']['state']='refused'
    with pytest.raises(ValueError):rd.projection(d)


def test_native_links_and_stale_clear(qtbot,monkeypatch):
    v=RegionalRockView();qtbot.addWidget(v);v.show();v.set_dataset(data())
    v._endpoint_clicked('rock_endpoint',{'curveNumber':0,'pointNumber':1})
    assert v.ep_table.selectionModel().selectedRows()[0].row()==1
    refs=[];v.inspect_ref.connect(refs.append)
    v.ep_inspect.click()
    assert fd.row_key(refs[0])[1][1][2]=='2'
    v.pages.setCurrentIndex(1);v.cover_table.selectRow(0)
    assert 'max_satnum' in v.region_detail.toPlainText()
    v.pages.setCurrentIndex(2);v.rock_property.setCurrentIndex(1)
    v._rock_clicked('rock_reference',{'curveNumber':0,'pointNumber':1});v.rock_inspect.click()
    assert refs[-1]['table']=='rock' and refs[-1]['key'][1]['value']=='2'
    assert 'outside_range' in v.rock_detail.toPlainText()
    calls=[];monkeypatch.setattr(v.rock_canvas,'reset_view',lambda:calls.append('rock'))
    v.reset_zoom();assert calls==['rock']
    v.set_theme('dark');assert v.endpoint_canvas._theme=='dark' and v.rock_canvas._theme=='dark'
    v.clear();assert v._endpoint_figure is None and v._rock_figure is None and not v.ep_inspect.isEnabled()
    malformed=data();malformed['derived_end_points'][0]['values']['swc']='bad';v.set_dataset(malformed)
    assert 'Stored source view remains available' in v.context.text()
