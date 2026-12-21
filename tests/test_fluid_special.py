"""Studio projection of actual Core #468 depth/plausibility evidence."""
import gzip
import json
from pathlib import Path
import pytest
from PySide6.QtCore import Qt

from arsnt_studio import fluid_special as fs, fluid_data as fd
from arsnt_studio.fluid_view import FluidStoredView

FIXTURES=Path(__file__).parent/'fixtures'


def data(name='fluid-special-v1-metric', vid=1):
    with gzip.open(FIXTURES/(name+'.json.gz'),'rt') as f:
        return fd.parse_dataset(f.read(),0,vid)


def plot(d,table,col,region=None,selected=None):
    src=next(s for s in d['tables'] if s['table']==table)
    rows=fd.filtered_rows(src,region)
    spec=next(p for p in fs.PLOTS[table] if col in p[:2] and col!='pvtnum')
    return fs.project(src,rows,spec,d['outcomes'],d['revision']['unit_system'],d['tables'],selected)


@pytest.mark.parametrize('table,prop,limit,values,severity',[
    ('rsvd','rs',40.00000004,[20,50,35],'warning'),
    ('pbvd','pb',300.0000003,[100,350,280],'error')])
def test_depth_profiles_exact_limit_downward_and_violations(table,prop,limit,values,severity):
    f,n,e,note=plot(data(),table,prop,('integer','1'))
    assert n==0 and f['layout']['yaxis']['autorange']=='reversed'
    assert f['data'][0]['x']==values and f['data'][0]['y']==[1000,1100,1200]
    assert f['data'][1]['x']==[values[1]]
    assert f['data'][-1]['x']==[limit,limit] and f['data'][-1]['customdata']==[None,None]
    assert len(e)==3 and 'Global' in note and 'exclusivity violation' in note
    assert list(e.values())[1]['values'][0]=='above limit'
    assert list(e.values())[1]['values'][2]==severity
    assert len(list(e.values())[1]['payload'][0]['evidence']['reference_rows'])==2


def test_invalid_depth_no_guide_or_false_pass():
    f,n,e,note=plot(data(),'rsvd','rs',('integer','2'))
    assert n==1 and len(f['data'])==1 and 'not evaluated' in note
    assert f['data'][0]['x']==[25,None]
    assert all(v['values'][0]=='not evaluated' for v in e.values())


@pytest.mark.parametrize('table,prop,lo,hi,states',[
    ('pvtw','bw',.9,1.2,['within range','below','not evaluated']),
    ('pvtw','mu_w',.1,2.0,['within range','above','within range']),
    ('density','oil',600,1100,['within range','below','above']),
    ('density','water',950,1250,['within range','below','above']),
    ('density','gas',.5,5.,['within range','below','above'])])
def test_plausibility_actual_core_ranges_and_categorical_points(table,prop,lo,hi,states):
    f,n,e,note=plot(data(),table,prop)
    assert f['layout']['xaxis']['category_labels']==['1','3','7']
    assert f['layout']['shapes'][0]['y0']==lo and f['layout']['shapes'][0]['y1']==hi
    assert list(v['values'][0] for v in e.values())==states
    assert len(f['data'][1]['x'])==sum(s in ('below','above') for s in states)
    assert 'not acceptance limits' in note
    assert all(t['mode']=='markers' for t in f['data'] if t.get('meta'))


@pytest.mark.parametrize('prop', ['cw','viscosibility','p_ref'])
def test_water_reference_properties_no_presssure_curve_or_unmapped_limit(prop):
    f,n,e,note=plot(data(),'pvtw',prop)
    assert 'shapes' not in f['layout'] and len(f['data'])==1
    assert all(v['values'][0]=='reference value only' for v in e.values())
    assert 'no pressure-dependent curve' in note


def test_field_bounds_are_reported_field_not_converted():
    f,n,e,note=plot(data('fluid-qc-v1-field',2),'density','oil')
    assert f['layout']['shapes'][0]['y0']==37 and f['layout']['shapes'][0]['y1']==69
    assert 'lb/ft3' in f['layout']['yaxis']['title']['text']
    assert all(v['values'][0]=='above' for v in e.values())
    f,*_=plot(data('fluid-qc-v1-field',2),'rsvd','rs',('integer','1'))
    assert 'ft' in f['layout']['yaxis']['title']['text'] and 'Mscf/stb' in f['layout']['xaxis']['title']['text']


@pytest.mark.parametrize('problem',['unit','reference','point','result','wrong_row'])
def test_malformed_annotation_preserves_source_points(problem):
    d=data()
    o=next(o for o in d['outcomes'] if o['rule_id']=='fluid.depth.rsvd_range' and o['scope']['eqlnum']==1)
    if problem=='unit': o['evidence']['value_unit']='wrong'
    elif problem=='reference': o['evidence']['reference_rows'][0]['key'][0]['value']='999'
    elif problem=='point': o['evidence']['points'][0]['value']=999
    elif problem=='result': o['result']='pass'
    else: o['evidence']['points'][0]['row']['key'][0]['value']='999'
    f,n,e,note=plot(d,'rsvd','rs',('integer','1'))
    assert len(f['data'])==1 and f['data'][0]['x']==[20,50,35]
    assert all(v['values'][0]=='not evaluated' for v in e.values())
    assert 'inconsistent' in note


def test_conflicting_ranges_suppress_annotations():
    d=data()
    o=next(o for o in d['outcomes'] if o['rule_id']=='fluid.plausibility.density.oil')
    o['evidence']['lower']=601
    f,n,e,note=plot(d,'density','oil')
    assert 'shapes' not in f['layout'] and len(f['data'])==1
    assert all(v['values'][0]=='not evaluated' for v in e.values())


def test_native_selection_category_depth_and_stale(qtbot):
    v=FluidStoredView()
    qtbot.addWidget(v)
    v.resize(1250,900)
    v.show()
    v._show(data())
    v.table_combo.setCurrentIndex(5)  # density
    assert v.region_combo.currentText()=='All PVTNUMs'
    assert v.rows_model.rowCount()==3
    assert v.canvas._subplots[0].x_categories==['1','3','7']
    v._point_clicked('stored_fluid_row',{'curveNumber':0,'pointNumber':1})
    assert v.source_table.selectionModel().selectedRows()[0].row()==1
    assert v.rows_model.data(v.rows_model.index(1,len(v.rows_model.columns)),Qt.DisplayRole)=='below'
    assert v._figure['data'][2]['name']=='Selected source row'
    v._point_clicked('stored_fluid_row',{'curveNumber':3,'pointNumber':0})
    assert v.source_table.selectionModel().selectedRows()[0].row()==1
    v.region_combo.setCurrentIndex(3)
    assert v.rows_model.rowCount()==1 and v.canvas._subplots[0].x_categories==['7']
    v.table_combo.setCurrentIndex(6)  # RSVD
    assert v.canvas._subplots[0].y_rev and v.rows_model.rowCount()==3
    v.source_table.selectRow(1)
    assert v.rows_model.data(v.rows_model.index(1,len(v.rows_model.columns)),Qt.DisplayRole)=='above limit'
    assert 'reference_rows' in v.rows_model.data(v.rows_model.index(1,len(v.rows_model.columns)),Qt.ToolTipRole)
    v._inspect_special_evidence(v.rows_model.index(1,len(v.rows_model.columns)))
    assert v.tabs.currentIndex()==1 and 'fluid.depth.rsvd_range' in v.outcome_detail.toPlainText()
    assert any(v.finding_refs.itemData(i)['table']=='pvto' for i in range(v.finding_refs.count()))
    v.region_combo.setCurrentIndex(1)
    assert 'not evaluated' in v.plot_note.text()
    assert v._figure['data'][0]['x']==[25,None]
    v.invalidate()
    assert v.rows_model.rowCount()==0 and not v.rows_model.evidence and v._figure is None
