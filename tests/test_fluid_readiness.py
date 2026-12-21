"""Native stored inventory and mapped readiness evidence on actual Core v1 recordings."""
import gzip
import json
from pathlib import Path

import pytest
from arsnt_studio import fluid_data as fd, fluid_readiness as fr
from arsnt_studio.fluid_view import FluidStoredView

FIXTURES=Path(__file__).parent/'fixtures'


def data(name='fluid-qc-v1-metric',vid=1):
    with gzip.open(FIXTURES/(name+'.json.gz'),'rt') as f:
        return fd.parse_dataset(f.read(),0,vid)


@pytest.mark.parametrize('name,vid,pressure,rs',[
    ('fluid-qc-v1-metric',1,'bar','sm3/sm3'),('fluid-qc-v1-field',2,'psia','Mscf/stb')])
def test_actual_stored_pressure_populations_separate_branches_and_reference(name,vid,pressure,rs):
    d=data(name,vid)
    g=fr.pressure_inventory(d)
    pvto=[r for r in g if r['table']=='pvto']
    assert len(pvto)==4
    assert all(r['unit']==pressure and r['branch'].endswith(rs) for r in pvto)
    assert [r['region'] for r in pvto]==[1,1,2,2]
    assert pvto[0]['minimum']==100 and pvto[0]['maximum']==200
    assert pvto[1]['minimum']==200 and pvto[1]['maximum']==300
    assert all(len(r['points'])==3 for r in pvto)
    assert len([r for r in g if r['table']=='pvtg'])==2
    gas=next(r for r in g if r['table']=='pvtg')
    assert len(gas['points'])==4 and len({fd.row_key(ref) for _,ref in gas['points']})==4
    water=next(r for r in g if r['table']=='pvtw')
    assert water['kind']=='reference pressure' and len(water['points'])==1
    fig=fr.figure(g[:fr.PAGE_SIZE])
    assert all(t['mode']=='markers' for t in fig['data'])
    assert all(ref['key'][0]['value']==str(vid) for t in fig['data'] for ref in t['customdata'])
    assert fig['layout']['yaxis']['category_labels']==[str(r['number']) for r in g[:fr.PAGE_SIZE]]
    assert fig['layout']['xaxis']['title']['text'].endswith(f'({pressure})')


def test_invalid_identity_and_coordinate_are_not_plotted_but_retained():
    d=data()
    t=next(t for t in d['tables'] if t['table']=='pvto')
    t['rows'][0]['values']['rs']['number']=None
    t['rows'][1]['values']['pressure']['number']=None
    g=fr.pressure_inventory(d)
    invalid=next(r for r in g if not r['identity_valid'])
    assert invalid['omitted']==1 and len(invalid['rows'])==1 and not invalid['points']
    valid=next(r for r in g if r['table']=='pvto' and r['identity_valid'])
    assert valid['omitted']==1 and len(valid['rows'])==2
    assert fr.figure([invalid]) is None
    t=next(t for t in d['tables'] if t['table']=='pvtg')
    t['rows'][0]['values']['rv']['number']=None
    assert any(r['table']=='pvtg' and not r['identity_valid'] for r in fr.pressure_inventory(d))


def test_keyword_and_stored_region_evidence_distinct_states():
    d=data('fluid-special-v1-metric')
    rows=fr.keyword_evidence(d)
    assert len(rows)==13
    by={r['rule']:r for r in rows}
    assert fr.state(by['fluid.table_presence.pvto'])=='Present'
    assert fr.state(by['fluid.table_presence.pvdg'])=='Required table missing'
    assert fr.state(by['fluid.table_presence.pvdo'])=='Not applicable'
    assert fr.state(by['fluid.region.pvdg.coverage'])=='Not evaluated'
    assert fr.state(by['fluid.region.contiguous'])=='Predicate fail'
    assert by['fluid.region.pvto.coverage']['outcome']['evidence']['expected']==[1,3,7]
    assert by['fluid.region.pvto.coverage']['outcome']['evidence']['observed']==[1,3]
    # Inconsistent or absent optional annotation does not create a pass.
    o=by['fluid.table_presence.pvto']['outcome']
    o['evidence']['row_count']=999
    d['outcomes'].remove(by['fluid.region.contiguous']['outcome'])
    by={r['rule']:r for r in fr.keyword_evidence(d)}
    assert fr.state(by['fluid.table_presence.pvto'])=='Unavailable'
    assert fr.state(by['fluid.region.contiguous'])=='Unavailable'


def test_native_page_point_source_keyword_navigation_and_invalidation(qtbot):
    v=FluidStoredView();qtbot.addWidget(v)
    v.resize(1280,900);v.show();v._show(data())
    r=v.readiness_view
    v.tabs.setCurrentWidget(r)
    assert v.canvas.isHidden() and r.pressure_model.rowCount()==fr.PAGE_SIZE
    assert r.page.count()==2 and r.canvas._subplots[0].y_rev
    r.page.setCurrentIndex(1)
    assert r.pressure_model.rows[0]['number']==11
    assert all(t['meta']['group']>10 for t in r._figure['data'])
    r.family.setCurrentIndex(r.family.findData('pvto'))
    r.region.setCurrentIndex(r.region.findData(2))
    assert r.pressure_model.rowCount()==2
    original=r._figure['data'][0]['customdata'][1]
    r._point_clicked('pressure_inventory',{'curveNumber':0,'pointNumber':1})
    assert fd.row_key(r.sources.currentData())==fd.row_key(original)
    r._point_clicked('pressure_inventory',{'curveNumber':0})
    assert fd.row_key(r.sources.currentData())==fd.row_key(original)
    r.open_source.click()
    assert v.tabs.currentWidget() is v.source_table and not v.canvas.isHidden()
    selected=v.rows_model.rows[v.source_table.selectionModel().selectedRows()[0].row()]['ref']
    assert fd.row_key(selected)==fd.row_key(original)
    v.tabs.setCurrentWidget(r)
    r.pages.setCurrentIndex(1)
    r.check_table.selectRow(0);r.open_check.click()
    assert v.tabs.currentIndex()==1 and 'fluid.table_presence.pvto' in v.outcome_detail.toPlainText()
    v.tabs.setCurrentWidget(r)
    v.set_theme('dark')
    assert r.canvas._theme=='dark'
    v.invalidate()
    assert not r._groups and r._figure is None and r.check_model.rowCount()==0
    assert not r.open_source.isEnabled() and not r.open_check.isEnabled()
    assert v.tabs.currentIndex()==0


def test_empty_pressure_tables_have_explicit_empty_inventory(qtbot):
    d=data()
    for t in d['tables']:
        t['rows']=[];t['row_count']=0
    v=FluidStoredView();qtbot.addWidget(v);v._show(d)
    r=v.readiness_view
    assert r.pressure_model.rowCount()==0 and r._figure is None
    assert 'No finite' in r.canvas._empty_text
    assert all(fr.state(x)=='Unavailable' for x in r.check_model.rows if x['rule'].startswith('fluid.table_presence.'))


def test_shared_reset_targets_visible_canvas(qtbot, monkeypatch):
    v = FluidStoredView()
    qtbot.addWidget(v)
    calls = []
    for canvas, name in [(v.canvas, 'stored'), (v.readiness_view.canvas, 'readiness'),
                         (v.lab_view.canvas, 'lab')]:
        monkeypatch.setattr(canvas, 'reset_view', lambda name=name: calls.append(name))
    v.reset_zoom()
    v.tabs.setCurrentWidget(v.readiness_view)
    v.reset_zoom()
    v.view_tabs.setCurrentWidget(v.lab_view)
    v.reset_zoom()
    v.view_tabs.setCurrentIndex(0)
    v.reset_zoom()
    v.tabs.setCurrentWidget(v.source_table)
    v.reset_zoom()
    assert calls == ['stored', 'readiness', 'lab', 'readiness', 'stored']
