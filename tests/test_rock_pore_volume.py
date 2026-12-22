"""Actual Core #484 recordings and illustrative pressure-only display."""
import gzip
import json
import math
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from arsnt_studio import rock_data, rock_pore_volume_data as pv
from arsnt_studio.rock_view import RockStoredView

FIX = Path(__file__).parent / 'fixtures'


def data(name='first'):
    with gzip.open(FIX / f'rock-pore-volume-v1-{name}.json.gz', 'rt') as f:
        return rock_data.parse_dataset(f.read(), 0, 1)


@pytest.mark.parametrize('name,pu,cu',[('first','bar','1/bar'),('second','psia','1/psi')])
def test_actual_coefficients_record_states(name, pu, cu):
    p=pv.project(data(name))
    assert p['units']=={'p_ref':pu,'cr':cu}
    assert [r['entry']['state'] for r in p['records']]==['applied','not_applied','not_evaluated','not_evaluated','applied']
    assert p['selector']['res_version_basis']=='not_determined'
    assert p['selector']['default_selector']=='PVTNUM'
    assert p['formula']['not_exponential'] is True
    assert p['records'][2]['entry']['invalid_cells'][0]['column']=='cr'
    assert p['records'][3]['entry']['invalid_cells'][0]['column']=='p_ref'


def test_exact_second_order_and_unity_no_exponential():
    p=pv.project(data())
    xs,ys=pv.curve(p['records'][0],100,400)
    assert ys[xs.index(200)]==1.0
    # 100 bar above reference pressure: x = .01
    xs,ys=pv.curve(p['records'][0],200,300)
    assert ys[-1]==pytest.approx(1.01005)
    assert ys[-1]!=math.exp(.01)
    assert pv.curve(p['records'][0],100,200)[1][0]==pytest.approx(.99005)
    assert set(pv.curve(p['records'][1],100,400)[1])=={1.0}
    assert pv.curve(p['records'][2],100,400) is None
    assert pv.curve(p['records'][3],100,400) is None
    fig,omitted=pv.figure(p,100,400)
    assert len(fig['data'])==3 and omitted==[2,3]
    assert all(t['name'].startswith('ROCK record') for t in fig['data'])
    assert fig['layout']['xaxis']['range']==[100,400]
    assert pv.figure(p,100,400,record=2)==(None,[2])


def test_field_same_units_and_no_curve_when_absent():
    p=pv.project(data('second'))
    xs,ys=pv.curve(p['records'][0],2500,3500)
    assert ys[-1]==pytest.approx(1.01005)
    assert pv.figure(p,2500,3500)[0]['layout']['xaxis']['title']['text']=='Absolute pressure (psia)'
    assert pv.project(data('empty'))['records']==[]
    d=data();d.pop('rock_pore_volume')
    assert pv.project(d) is None


@pytest.mark.parametrize('low,high',[('',100),('x',100),(0,100),(-1,100),(100,100),
                                     (100,99),('nan',100),(1,'inf'),('5e-324','1e-323'),
                                     (1e308,1.7e308)])
def test_pressure_bounds(low,high):
    with pytest.raises(ValueError):
        pv.pressure_range(low,high)


def test_display_overflow_refused():
    p=pv.project(data())
    p['records'][0]['entry']['cr']['number']=1e308
    assert pv.curve(p['records'][0],100,400) is None


@pytest.mark.parametrize('mutation',['formula','source','selector','reference','unit',
                                     'coefficient','missing','duplicate','state','invalid','ref_pressure'])
def test_optional_evidence_validation(mutation):
    d=data();obj=d['rock_pore_volume'];entry=obj['records'][0]
    if mutation=='formula':obj['formula']['multiplier']='exp(x)'
    elif mutation=='source':obj['formula']['source']['repository']='other'
    elif mutation=='selector':obj['record_selection']['res_version_basis']='ROCKNUM'
    elif mutation=='reference':entry['source_row']=obj['records'][1]['source_row']
    elif mutation=='unit':entry['units']['p_ref']='psia'
    elif mutation=='coefficient': entry['cr']['number']=1
    elif mutation=='missing':obj['records'].pop()
    elif mutation=='duplicate':obj['records'].append(entry)
    elif mutation=='state':entry['state']='not_applied'
    elif mutation=='invalid':obj['records'][2]['invalid_cells']=[]
    else:obj['formula']['reference_pressure']='initial pressure'
    with pytest.raises(ValueError,match='Invalid pore-volume evidence'):
        pv.project(d)


def test_native_view_range_filter_links_and_invalidation(qtbot,monkeypatch):
    v=RockStoredView();qtbot.addWidget(v);v.show();v._show(data())
    r=v.regional_view;s=r.pore_volume
    v.tabs.setCurrentWidget(r);r.pages.setCurrentWidget(s)
    assert s.bounds is None and s.figure is None and not s.low.text() and not s.high.text()
    s.low.setText('100');s.high.setText('400');s.plot.click()
    assert len(s.figure['data'])==3 and '2 omitted' in s.status.text()
    s._clicked('pore_volume',{'curveNumber':1,'pointNumber':0})
    assert s.table.selectionModel().selectedRows()[0].row()==1
    assert 'Illustrative sample: P = ' in s.detail.toPlainText()
    ref=s.projection['records'][1]['ref'];s.inspect.click()
    assert v.tabs.currentIndex()==0
    assert v.rows_model.rows[v.source_table.selectionModel().selectedRows()[0].row()]['ref']==ref
    v.tabs.setCurrentWidget(r);s.record.setCurrentIndex(3)
    assert s.figure is None and '1 omitted' in s.status.text()
    s.record.setCurrentIndex(0);assert s.figure
    s.high.setText('50');assert s.figure is None and s.bounds is None
    s.plot.click();assert 'greater than' in s.status.text()
    s.high.setText('300');s.plot.click();assert s.figure
    calls=[];monkeypatch.setattr(s.canvas,'reset_view',lambda:calls.append(True))
    v.reset_zoom();assert calls
    v.set_theme('dark');assert s.canvas._theme=='dark'
    v.invalidate();assert s.projection is None and not s.low.text() and not s.high.text() and s.figure is None
    v._finished(v._generation-1,data(),'');assert s.projection is None


def test_malformed_optional_section_isolated(qtbot):
    v=RockStoredView();qtbot.addWidget(v)
    d=data();d['rock_pore_volume']['formula']['multiplier']='exp(x)'
    v._show(d)
    r=v.regional_view
    assert r._projection and r.simulator.projection and v._figure
    assert not r.pore_volume.plot.isEnabled() and 'Invalid pore-volume' in r.pore_volume.status.text()
    d.pop('rock_pore_volume');v._show(d)
    assert 'not supplied' in r.pore_volume.status.text()


@pytest.mark.parametrize('declared',[True,False])
def test_transport_requires_declared_field(workspace,monkeypatch,declared):
    from arsnt_studio import backend
    reader=backend.StudyReader(workspace)
    fields=list(rock_data.FIELDS)
    if declared:fields.append('rock_pore_volume')
    reader.contract={'commands':{'res qc-data':{'args':'<version_id> --json','dataset_schema':rock_data.SCHEMA,'json':fields}}}
    monkeypatch.setattr(reader,'_verified_cli',lambda:'arsnt-fixture')
    monkeypatch.setattr(backend.subprocess,'run',lambda *a,**k:CompletedProcess(a,0,json.dumps(data()),''))
    assert ('rock_pore_volume' in reader.read_rock_qc_data(1))==declared


def test_multiplier_axis_preserves_small_distinct_ticks():
    from arsnt_studio.plot_canvas import _tick_labels
    assert _tick_labels([.99,.995,1.,1.005])==['0.99','0.995','1','1.005']
    assert _tick_labels([100.,200.,300.])==['100','200','300']
