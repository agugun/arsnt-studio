"""Studio #111: real Core-v1 fixture transport, presentation and lifecycle."""
import gzip
import json
from pathlib import Path
import subprocess
import threading

import pytest
from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtWidgets import QApplication

from arsnt_studio import backend, fluid_data as fd
from arsnt_studio.fluid_view import FluidStoredView
from arsnt_studio.workbench import NativeQCWorkbench

FIXTURES = Path(__file__).parent / 'fixtures'


def fixture_text(unit='metric'):
    with gzip.open(FIXTURES / f'fluid-qc-v1-{unit}.json.gz', 'rt') as f:
        return f.read()


def data(unit='metric'):
    return fd.parse_dataset(fixture_text(unit), 0, 1 if unit == 'metric' else 2)


def source(dataset, name):
    return next(t for t in dataset['tables'] if t['table'] == name)


def declaration(workspace):
    # Contract revision and schema from the existing fixture; only add the
    # documented command (#468). Core runtime is not required by Studio CI.
    contract = json.loads((FIXTURES / 'contract-1-schema-25.json').read_text())
    contract['workspace']['database'] = str(workspace.database)
    contract['workspace']['state'] = 'current'
    contract['commands']['fluid qc-data'] = {
        'args': '<version_id> --json', 'dataset_schema': dict(fd.SCHEMA),
        'json': sorted(fd.REQUIRED_FIELDS), 'exit': {'0': 'dataset', '1': 'refusal'},
    }
    return contract


@pytest.mark.parametrize('unit,axis', [('metric', 'bar'), ('field', 'psia')])
def test_actual_core_envelope_units_regions_and_counts(unit, axis):
    d = data(unit)
    assert len(d['rule_catalog']) == 60 and len(d['tables']) == 8
    assert d['counts']['by_result']['fail'] > 0
    assert d['counts']['by_result']['not_evaluated'] > 0
    assert d['engineering_eligibility'] == 'not_evaluated'
    assert d['laboratory_matching']['artifact_selection']['reason'] == 'no_linked_report'
    t = source(d, 'pvto')
    assert fd.axis_title(t, 'pressure') == f'Pressure ({axis})'
    rows = fd.filtered_rows(t, ('integer', '2'))
    assert len(rows) == 6 and len(fd.options(rows, 'rs')) == 2
    f, omitted = fd.make_figure(t, rows, ('pressure', 'bo', False))
    assert not omitted and len(f['data']) == 3
    assert f['data'][0]['x'] == [100., 150., 200.]
    assert f['data'][1]['x'] == [200., 250., 300.]
    assert f['data'][2]['name'] == 'Saturated points' and f['data'][2]['x'] == [100., 200.]
    for trace in f['data']:
        assert all(ref['key'][1]['value'] == '2' for ref in trace['customdata'])
    with pytest.raises(ValueError, match='one region'):
        fd.make_figure(t, t['rows'], ('pressure', 'bo', False))


@pytest.mark.parametrize('table,plot,x', [('pvdo', ('pressure','bo',False), [100.,200.]),
                                         ('pvdg', ('pressure','mu_g',False), [100.,200.]),
                                         ('pvtg', ('rv','bg',False), [.001,.002])])
def test_table_family_native_plot_bases(table, plot, x):
    t = source(data(), table)
    rows = fd.filtered_rows(t, ('integer','1'))
    figure, omitted = fd.make_figure(t, rows, plot)
    assert not omitted and figure['data'][0]['x'] == x
    if table == 'pvtg':
        assert len(figure['data']) == 2  # fixed pressure branches, not constant-Rv interpolation
        assert figure['data'][0]['customdata'][0]['key'][2]['value'] == '100.0'
        assert figure['data'][1]['customdata'][0]['key'][2]['value'] == '200.0'
        fig, _ = fd.make_figure(t, rows, ('pressure','mu_g',True))
        assert fig['data'][0]['mode'] == 'markers'
        assert fig['data'][0]['x'] == [100.,200.]


def test_exact_typed_filter_and_invalid_values_keep_gaps():
    t = source(data(), 'pvto')
    rows = fd.filtered_rows(t, ('integer','1'), ('real','20.0'))
    assert len(rows) == 3
    rows[1]['values']['bo'] = {'kind':'text','value':'bad','number':None}
    f, omitted = fd.make_figure(t, rows, ('pressure','bo',False))
    assert f['data'][0]['y'] == [1.25,None,1.1] and omitted == 1
    assert f['data'][0]['customdata'][1] is None and len(rows) == 3
    assert fd.cell_text(rows[1]['values']['bo']) == 'text: bad'
    assert not fd.filtered_rows(t, ('integer','1'), ('text','20.0'))
    # Finite invalid physical values remain visible; Studio does not evaluate rules.
    rows[1]['values']['bo'] = {'kind':'real','value':'-1.0','number':-1.0}
    f, _ = fd.make_figure(t, rows, ('pressure','bo',False))
    assert f['data'][0]['y'][1] == -1.0


@pytest.mark.parametrize('problem', ['wrong_revision','wrong_schema','bool_schema','missing_table','bad_count',
                                    'duplicate_row','wrong_ref','bad_cell','missing_unit','malformed_scope',
                                    'wrong_key','bad_stats','bad_lab','eligibility'])
def test_malformed_response_refuses_not_partial(problem):
    d = data()
    t = source(d,'pvto')
    if problem == 'wrong_revision': d['revision']['id'] = 2
    elif problem == 'wrong_schema': d['schema']['version'] = 99
    elif problem == 'bool_schema': d['schema']['version'] = True
    elif problem == 'missing_table': d['tables'].pop()
    elif problem == 'bad_count': t['row_count'] += 1
    elif problem == 'duplicate_row':
        t['rows'].append(t['rows'][0]); t['row_count'] += 1
    elif problem == 'wrong_ref': t['rows'][0]['ref']['key'][1]['value'] = '999'
    elif problem == 'bad_cell': t['rows'][0]['values']['bo']['number'] = 7.
    elif problem == 'missing_unit': next(c for c in t['columns'] if c['name']=='bo')['unit'] = None
    elif problem == 'malformed_scope': d['outcomes'][0]['scope'] = None
    elif problem == 'wrong_key': t['key_columns'] = ['version_id']
    elif problem == 'bad_stats': d['counts']['by_result']['pass'] += 1
    elif problem == 'bad_lab': d['laboratory_matching']['artifact_selection'] = {}
    else: d['engineering_eligibility'] = 'accepted'
    with pytest.raises(ValueError):
        fd.parse_dataset(json.dumps(d),0,1)


@pytest.mark.parametrize('raw', ['{}','{"x":NaN}','{"x":1e999}','{"x":1,"x":2}', 'not json'])
def test_strict_json(raw):
    with pytest.raises(ValueError):
        fd.parse_dataset(raw,0,1)


def test_cli_verified_declaration_and_explicit_refusals(workspace, monkeypatch):
    c = declaration(workspace)
    calls = []
    monkeypatch.setattr(backend.shutil, 'which', lambda n: '/test/arsnt')
    state = {'code':0, 'stderr':'', 'data':fixture_text()}
    def run(command, **kwargs):
        calls.append((command, kwargs))
        if command[-2:] == ['contract','--json']:
            return subprocess.CompletedProcess(command, 0, json.dumps(c), '')
        return subprocess.CompletedProcess(command, state['code'], state['data'], state['stderr'])
    monkeypatch.setattr(backend.subprocess,'run',run)
    before = workspace.database.read_bytes()
    assert backend.StudyReader(workspace).read_fluid_qc_data(1)['revision']['id'] == 1
    assert calls[-1][0] == ['/test/arsnt','--config',str(workspace.config),'fluid','qc-data','1','--json']
    assert calls[-1][1]['cwd'] == workspace.working_dir
    assert workspace.database.read_bytes() == before
    old = c['commands'].pop('fluid qc-data')
    with pytest.raises(ValueError, match='does not declare'):
        backend.StudyReader(workspace).read_fluid_qc_data(1)
    assert calls[-1][0][-2:] == ['contract','--json']
    c['commands']['fluid qc-data'] = old
    old['dataset_schema']['version'] = 2
    with pytest.raises(ValueError, match='Unsupported fluid QA/QC dataset schema'):
        backend.StudyReader(workspace).read_fluid_qc_data(1)
    assert calls[-1][0][-2:] == ['contract','--json']
    old['dataset_schema']['version'] = 1
    state.update(code=1, stderr='workspace refused')
    with pytest.raises(ValueError, match='workspace refused'):
        backend.StudyReader(workspace).read_fluid_qc_data(1)
    assert workspace.database.read_bytes() == before


def test_native_combo_source_table_point_and_row_selection(qtbot):
    view = FluidStoredView()
    qtbot.addWidget(view)
    view._show(data())
    assert view.rows_model.rowCount() == 6 and view.table_combo.currentText() == 'PVTO (12)'
    assert 'not evaluated' in view.message.text()
    assert 'no_linked_report' in view.lab.text()
    view.region_combo.setCurrentIndex(1)
    view.branch_combo.setCurrentIndex(2)
    assert view.rows_model.rowCount() == 3
    assert view.rows_model.rows[0]['values']['rs']['value'] == '40.0'
    # An exact point index selects the original composite key, not coincident x/y.
    view._point_clicked('stored_fluid_row', {'curveNumber':0,'pointNumber':1})
    assert view.source_table.selectionModel().selectedRows()[0].row() == 1
    assert view._figure['data'][-1]['name'] == 'Selected source row'
    assert fd.row_key(view._figure['data'][-1]['customdata'][0]) == fd.row_key(view.rows_model.rows[1]['ref'])
    view.source_table.selectRow(2)
    assert fd.row_key(view._figure['data'][-1]['customdata'][0]) == fd.row_key(view.rows_model.rows[2]['ref'])
    view._point_clicked('stored_fluid_row', {'curveNumber':0})  # background click
    assert view.source_table.selectionModel().selectedRows()[0].row() == 2
    view.table_combo.setCurrentIndex(4)  # PVTW: actual reference rows only
    assert view._figure is not None and view.rows_model.rowCount() == 2
    assert view._figure['layout']['xaxis']['category_labels'] == ['1','2']
    view.outcomes.selectRow(0)
    assert 'rule_id' in view.outcome_detail.toPlainText()


def test_empty_invalid_and_table_only_are_not_good_plots(qtbot):
    view = FluidStoredView()
    qtbot.addWidget(view)
    d = data()
    t = source(d,'pvto')
    for r in t['rows']:
        r['values']['bo'] = {'kind':'null','value':'NULL','number':None}
    view._show(d)
    assert view.rows_model.rowCount() == 6 and view._figure is None
    assert 'No finite' in view.canvas._empty_text
    assert view.rows_model.data(view.rows_model.index(0,4),Qt.DisplayRole)=='null: NULL'
    t['rows'].clear()
    t['row_count']=0
    view._show(d)
    view.table_combo.setCurrentIndex(0)
    assert view.rows_model.rowCount()==0 and view._figure is None


def test_background_request_generation_refresh_and_disconnect(qtbot, workspace, monkeypatch):
    view = FluidStoredView()
    qtbot.addWidget(view)
    started = threading.Event()
    release = threading.Event()
    main = threading.get_ident()
    def read(self, vid):
        assert threading.get_ident()!=main
        if vid==1:
            started.set()
            assert release.wait(5)
        return data('metric' if vid==1 else 'field')
    monkeypatch.setattr(backend.StudyReader,'read_fluid_qc_data',read)
    try:
        view.load(workspace,1)
        qtbot.waitUntil(started.is_set, timeout=3000)
        assert view.loading and view.rows_model.rowCount()==0
        view.load(workspace,2)
        qtbot.waitUntil(lambda: not view.loading, timeout=5000)
        assert 'FIELD' in view.context.text()
        release.set()
        assert QThreadPool.globalInstance().waitForDone(5000)
        QApplication.processEvents()
        assert 'FIELD' in view.context.text() and view.target[1]==2
        view.refresh()
        qtbot.waitUntil(lambda:not view.loading,timeout=5000)
        assert 'FIELD' in view.context.text()
        view.invalidate()
        assert view.target is None and view.rows_model.rowCount()==0
    finally:
        release.set()
        QThreadPool.globalInstance().waitForDone(5000)


def test_workbench_native_mode_no_decision_and_selection_invalidation(qtbot, workspace, monkeypatch):
    wb=NativeQCWorkbench()
    qtbot.addWidget(wb)
    wb.set_model_versions([
        {'kind':'fluid','model_name':'Synthetic METRIC','version_id':1,'version':1,'status':'draft'},
        {'kind':'fluid','model_name':'Synthetic FIELD','version_id':2,'version':1,'status':'draft'},
        {'kind':'geo','model_name':'G','version_id':10,'version':1,'status':'draft'},
    ])
    wb.set_active(True)
    monkeypatch.setattr(backend.StudyReader,'read_fluid_qc_data',lambda s,v:data())
    wb.open_stored_fluid(workspace,1)
    qtbot.waitUntil(lambda:not wb.stored_fluid.loading,timeout=5000)
    assert wb.session_stack.currentWidget() is wb.stored_fluid
    assert wb.decision_bar.isHidden() and not wb.approve_btn.isEnabled()
    assert wb.loaded_version() is None and not wb.server.is_running
    wb.select_model_version('fluid',2)
    assert wb.stored_fluid.target is None and wb.stored_fluid.rows_model.rowCount()==0
    wb.select_model_version('geo',10)
    assert wb.session_stack.currentWidget() is not wb.stored_fluid and not wb.stored_fluid_btn.isEnabled()
    wb.stop_workbench()


def test_diagnostic_reference_opens_exact_source_row(qtbot):
    view = FluidStoredView()
    qtbot.addWidget(view)
    view._show(data())
    # Use actual nested Core evidence references, including shared limiting
    # rows from the depth predicate. Never match a rule by rounded coordinates.
    index = next(i for i,o in enumerate(view.outcomes_model.rows) if fd.evidence_refs(o))
    view.outcomes.selectRow(index)
    assert view.inspect_ref.isEnabled()
    ref = view.finding_refs.currentData()
    view.inspect_ref.click()
    assert view.tabs.currentWidget() is view.source_table
    row = view.source_table.selectionModel().selectedRows()[0].row()
    assert fd.row_key(view.rows_model.rows[row]['ref']) == fd.row_key(ref)


def test_unrepresentable_axis_keeps_finite_raw_source(qtbot):
    view = FluidStoredView()
    qtbot.addWidget(view)
    d = data()
    rows = source(d,'pvto')['rows']
    rows[0]['values']['bo'] = {'kind':'real','value':'-1e+308','number':-1e308}
    rows[1]['values']['bo'] = {'kind':'real','value':'1e+308','number':1e308}
    view._show(d)
    assert view._figure is None and 'representable' in view.canvas._empty_text
    assert view.rows_model.rowCount()==6 and view.rows_model.data(view.rows_model.index(0,4))=='-1e+308'


def test_background_refusal_and_disconnect_while_loading(qtbot,workspace,monkeypatch):
    view=FluidStoredView()
    qtbot.addWidget(view)
    started=threading.Event()
    finish=threading.Event()
    def fail(self,v):
        raise ValueError('This Core does not declare stored fluid QA/QC data.')
    monkeypatch.setattr(backend.StudyReader,'read_fluid_qc_data',fail)
    view.load(workspace,1)
    qtbot.waitUntil(lambda:not view.loading,timeout=5000)
    assert 'does not declare' in view.message.text() and view.rows_model.rowCount()==0
    def delay(self,v):
        started.set()
        assert finish.wait(5)
        return data()
    monkeypatch.setattr(backend.StudyReader,'read_fluid_qc_data',delay)
    try:
        view.refresh()
        qtbot.waitUntil(started.is_set,timeout=3000)
        view.invalidate()
        finish.set()
        assert QThreadPool.globalInstance().waitForDone(5000)
        QApplication.processEvents()
        assert view.target is None and view.rows_model.rowCount()==0 and view._figure is None
    finally:
        finish.set()
        QThreadPool.globalInstance().waitForDone(5000)


def test_studio_button_opens_native_fluid_without_legacy_server(qtbot, workspace, monkeypatch):
    import sqlite3
    from arsnt_studio.app import Studio

    with sqlite3.connect(workspace.database) as con:
        spec=json.loads(con.execute('SELECT spec_json FROM studies WHERE id=1').fetchone()[0])
        spec['models']['fluid']='Synthetic METRIC'
        con.execute('UPDATE studies SET spec_json=? WHERE id=1',(json.dumps(spec),))
        con.execute("INSERT INTO fluid_models VALUES (1,'Synthetic METRIC')")
        con.execute("INSERT INTO fluid_model_versions(id,fluid_model_id,version,status) VALUES (1,1,1,'draft')")
    calls=[]
    def read(self,v):
        calls.append((self.connection,v))
        return data()
    monkeypatch.setattr(backend.StudyReader,'read_fluid_qc_data',read)
    window=Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(workspace.config))
    window.tabs.setCurrentWidget(window.workbench_page)
    wb=window.workbench_page
    assert wb.select_model_version('fluid',1)
    assert wb.stored_fluid_btn.isEnabled()
    wb.stored_fluid_btn.click()
    qtbot.waitUntil(lambda: not wb.stored_fluid.loading,timeout=5000)
    assert calls==[(workspace,1)]
    assert wb.stored_fluid.rows_model.rowCount()==6 and not wb.server.is_running
    assert wb.decision_bar.isHidden()
    wb.stop_btn.click()
    assert wb.stored_fluid.target is None and wb.stored_fluid.rows_model.rowCount()==0
