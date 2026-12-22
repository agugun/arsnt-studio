"""Actual Core #480 recordings; Studio never recalculates endpoint values."""
import gzip
import json
from pathlib import Path

import pytest

from arsnt_studio import rock_simulator_data as sd, rock_data
from arsnt_studio.rock_view import RockStoredView

FIX = Path(__file__).parent / 'fixtures'


def data(name='first'):
    with gzip.open(FIX / f'rock-simulator-v1-{name}.json.gz', 'rt') as f:
        return rock_data.parse_dataset(f.read(), 0, 1)


def row(p, name, satnum=1):
    return next(r for r in p['rows'] if r['name'] == name and r['satnum'] == satnum)


@pytest.mark.parametrize('name,count', [('first',34), ('second',17), ('mixed',0),
                                       ('empty',0), ('water',34), ('water2',17)])
def test_actual_contract_population(name, count):
    p = sd.project(data(name))
    assert len(p['rows']) == count
    if count:
        assert p['shape'] == sd.ALL
        assert row(p, 'SWL')['entry']['unit'] == 'fraction'
        assert row(p, 'KRW')['entry']['unit'] == 'dimensionless'
        assert row(p, 'PCW')['entry']['unit'] == ('bar' if p['system']=='METRIC' else 'psi')


def test_absence_and_intermediate_eight_endpoint_shape():
    old = data()
    old.pop('simulator_endpoints')
    assert sd.project(old) is None
    # Simulate the documented #478 additive subset; not a new Core recording.
    old = data()
    for record in old['simulator_endpoints']:
        record.pop('phase_activity')
        record['values'] = {k:v for k,v in record['values'].items() if k in sd.SAT}
    p = sd.project(old)
    assert len(p['rows']) == 16 and not sd.group_rows(p, 'Relative permeability')


def test_core_states_and_invalid_sources_not_zero():
    p = sd.project(data())
    assert row(p, 'KRWR')['entry']['interpolation']['argument_column'] == 'sw'
    assert row(p, 'KRWR')['refs']
    assert row(p, 'PCW', 2)['entry']['reason'] == 'invalid_input'
    assert row(p, 'PCW', 2)['refs'] and row(p, 'PCW', 2)['number'] is None
    assert row(p, 'PCG', 2)['entry']['reason'] == 'no_gas_table_for_satnum'
    p = sd.project(data('water'))
    assert row(p, 'PCG')['number'] is None
    assert row(p, 'PCG')['entry']['reason'] == 'gas_phase_inactive'
    assert not row(p, 'PCG')['phase_activity']['gas']
    p = sd.project(data('water2'))
    assert row(p, 'KRO')['entry']['reason'] == 'sof2_not_stored'
    assert row(p, 'KRO')['number'] is None
    rows = sd.group_rows(p, 'Relative permeability')
    f = sd.figure(rows, 'Relative permeability', 'FIELD')
    assert 'KRO' not in [t['name'] for t in f['data']]
    assert 'KRG' not in [t['name'] for t in f['data']]


@pytest.mark.parametrize('kind',['cross_region','unit','number','missing','state','family',
                                 'interpolation','invalid_cell','phase','record','duplicate'])
def test_bad_optional_evidence_is_refused(kind):
    d = data()
    records = d['simulator_endpoints']
    r=records[0]; e=r['values']['SWL']
    if kind=='cross_region': e['source_rows'] = records[1]['values']['SWL']['source_rows']
    elif kind=='unit': e['unit']='psi'
    elif kind=='number': e['value']['number']=999
    elif kind=='missing': del r['values']['SWL']
    elif kind=='state': e['state']='not_applicable'
    elif kind=='family': r['family']='SWFN'
    elif kind=='interpolation': r['values']['KRWR']['interpolation']['weight1']=2
    elif kind=='invalid_cell': records[1]['values']['PCW']['invalid_cells'][0]['column']='krw'
    elif kind=='phase': r['phase_activity']['basis']='deck'
    elif kind=='record': records.pop()
    else: records.append(r)
    with pytest.raises(ValueError,match='Invalid simulator endpoint evidence'):
        sd.project(d)


def test_native_plot_navigation_invalidation_and_theme(qtbot, monkeypatch):
    v=RockStoredView();qtbot.addWidget(v);v.show();v._show(data())
    r=v.regional_view;s=r.simulator
    v.tabs.setCurrentWidget(r);r.pages.setCurrentWidget(s)
    s.group.setCurrentText('Relative permeability')
    i=next(i for i,x in enumerate(s.rows) if x['name']=='KRWR' and x['satnum']==1)
    t=next(i for i,x in enumerate(s.figure['data']) if x['name']=='KRWR')
    s._clicked('simulator_endpoint',{'curveNumber':t,'pointNumber':0})
    assert s.table.selectionModel().selectedRows()[0].row()==i
    assert 'interpolation' in s.detail.toPlainText()
    assert s.figure['data'][-1]['customdata']==[i]
    ref=s.refs.currentData();s.inspect.click()
    assert v.tabs.currentIndex()==0 and v.rows_model.rows[v.source_table.selectionModel().selectedRows()[0].row()]['ref']==ref
    v.tabs.setCurrentWidget(r)
    calls=[];monkeypatch.setattr(s.canvas,'reset_view',lambda:calls.append(True))
    v.reset_zoom();assert calls
    v.set_theme('dark');assert s.canvas._theme=='dark'
    v.invalidate();assert s.figure is None and not s.rows and not s.inspect.isEnabled()
    v._finished(v._generation-1,data(),'')
    assert not s.rows


def test_malformed_simulator_does_not_clear_notebook_or_stored(qtbot):
    v=RockStoredView();qtbot.addWidget(v)
    d=data();d['simulator_endpoints'][0]['values']['SWL']['unit']='bogus'
    v._show(d)
    s=v.regional_view.simulator
    assert v._figure and v.regional_view._projection and not s.rows and not s.inspect.isEnabled()
    assert 'Invalid simulator endpoint evidence' in s.status.text()
    d.pop('simulator_endpoints');v._show(d)
    assert 'not supplied' in s.status.text()


@pytest.mark.parametrize('declared',[True,False])
def test_transport_uses_declared_optional_section(workspace, monkeypatch, declared):
    from subprocess import CompletedProcess
    from arsnt_studio import backend
    reader=backend.StudyReader(workspace)
    fields=list(rock_data.FIELDS)
    if declared:
        fields.append('simulator_endpoints')
    reader.contract={'commands': {'res qc-data': {'args':'<version_id> --json',
                     'dataset_schema':rock_data.SCHEMA, 'json':fields}}}
    monkeypatch.setattr(reader,'_verified_cli',lambda:'arsnt-fixture')
    monkeypatch.setattr(backend.subprocess,'run',lambda *a,**k:CompletedProcess(a,0,json.dumps(data()),''))
    result=reader.read_rock_qc_data(1)
    assert ('simulator_endpoints' in result)==declared
