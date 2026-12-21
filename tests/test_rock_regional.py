"""Actual Core #476 endpoint and region presentation fixtures."""
import gzip
import json
from pathlib import Path

import pytest
from arsnt_studio import rock_regional_data as rd, fluid_data as fd
from arsnt_studio.rock_regional_view import RegionalRockView

FIX=Path(__file__).parent/'fixtures'


def data(name='regional'):
    path=FIX/'rock-regional-v1-field.json.gz' if name=='regional' else FIX/f'rock-qc-v1-{name}.json.gz'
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


def test_integrated_rock_view_source_navigation_and_invalidation(qtbot, monkeypatch):
    from arsnt_studio import rock_data
    from arsnt_studio.rock_view import RockStoredView
    v=RockStoredView();qtbot.addWidget(v);v.show()
    snapshot=rock_data.parse_dataset(json.dumps(data()),0,1)
    v._show(snapshot)
    r=v.regional_view
    v.tabs.setCurrentWidget(r)
    r.ep_table.selectRow(1)
    ref=r.ep_refs.currentData()
    r.ep_inspect.click()
    assert v.tabs.currentIndex()==0 and v.table_combo.currentData()==ref['table']
    i=v.source_table.selectionModel().selectedRows()[0].row()
    assert fd.row_key(v.rows_model.rows[i]['ref'])==fd.row_key(ref)
    v.tabs.setCurrentWidget(r);r.pages.setCurrentIndex(2)
    r.rock_table.selectRow(1);r.rock_inspect.click()
    assert v.table_combo.currentData()=='rock'
    i=v.source_table.selectionModel().selectedRows()[0].row()
    assert v.rows_model.rows[i]['values']['region']['number']==2
    v.tabs.setCurrentWidget(r)
    calls=[];monkeypatch.setattr(r.rock_canvas,'reset_view',lambda:calls.append('regional'))
    v.reset_zoom();assert calls==['regional']
    v.set_theme('dark');assert r.rock_canvas._theme=='dark'
    v.invalidate()
    assert r._projection is None and v._dataset is None and not r.rock_inspect.isEnabled()
    v._finished(v._generation-1,snapshot,'')
    assert r._projection is None


def test_malformed_optional_endpoint_only_clears_regional_view(qtbot):
    from arsnt_studio.rock_view import RockStoredView
    v=RockStoredView();qtbot.addWidget(v)
    snapshot=data()
    snapshot['derived_end_points'][0]['values']['swc']='invalid'
    v._show(snapshot)
    assert v._figure and v.rows_model.rowCount()>0
    assert v.regional_view._projection is None
    assert 'Stored source view remains available' in v.regional_view.context.text()


def test_notebook_guides_are_core_evidence_and_invalid_group_has_source_links(qtbot):
    p=rd.projection(data())
    f=rd.endpoint_figure(p['endpoints'],'Mobile oil window','FIELD')
    assert f['data'][-1]['name']=='Core notebook mobile-oil guide'
    assert f['data'][-1]['y']==[.2,.2]
    f=rd.rock_figure(p['rock'],'cr','FIELD')
    assert f['data'][-1]['y']==[7e-5,7e-5]
    assert all('customdata' not in trace for trace in f['data'][-2:])
    v=RegionalRockView();qtbot.addWidget(v);v.set_dataset(data('first'))
    v.ep_table.selectRow(1)
    assert v.ep_inspect.isEnabled() and v.ep_refs.currentData()['key'][1]['value']=='2'
