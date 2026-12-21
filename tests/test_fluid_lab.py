"""Native captured lab data; no Core runtime needed for Studio CI."""
import gzip
import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import QApplication

from arsnt_studio import fluid_data as fd, fluid_lab_data as ld, backend
from arsnt_studio.fluid_view import FluidStoredView
from arsnt_studio.workbench import NativeQCWorkbench

FIXTURES = Path(__file__).parent / 'fixtures'
CCE, BO, RS, DENSITY, VISCOSITY = ld.PROPERTIES


def data(name='captured'):
    with gzip.open(FIXTURES / f'fluid-lab-v1-{name}.json.gz', 'rt') as f:
        return fd.parse_dataset(f.read(), 0, 1)


def series():
    return ld.validate(data()['laboratory_matching'], 1)


def anchors(figure, name):
    return next(t for t in figure['data'] if t['name'] == name)


def test_real_core_cce_partial_overlay_keeps_actual_pressure_and_unmatched_points():
    s = series()[CCE]
    assert s['state'] == 'partial'
    assert [p['state'] for p in s['pairs']] == ['matched', 'ambiguous', 'unmatched', 'invalid', 'unmatched']
    f = ld.make_figure(s, ld.MODES[0])
    assert anchors(f, 'Lab (paired)')['x'] == [100.0001]
    assert anchors(f, 'Lab (excluded)')['x'] == [200., 300., 500.]
    assert anchors(f, 'EOS observations')['x'] == [100.0002, 200., 200.0001, 400., 600.]
    assert len(s['pairs'][1]['model_candidates']) == 2
    assert s['pairs'][3]['lab']['value'] == {'kind': 'text', 'value': 'invalid'}
    assert f['layout']['xaxis']['title']['text'] == 'Pressure (bar absolute)'
    assert s['statistics']['matched_count'] == 1


@pytest.mark.parametrize('rid', [BO, RS, DENSITY])
def test_dl_uses_lab_steps_not_dense_dl_or_field_deck(rid):
    s = series()[rid]
    f = ld.make_figure(s, ld.MODES[0])
    t = anchors(f, 'EOS observations')
    assert all('/model/dl_lab_steps/' in anchor[1] for anchor in t['customdata'])
    assert len(t['y']) == 3 and 99 not in t['y']
    assert s['state'] == 'complete'


def test_crossplot_reference_and_residuals_use_core_numbers_verbatim():
    s = series()[RS]
    f = ld.make_figure(s, ld.MODES[1])
    assert anchors(f, 'Matched pairs')['x'] == [0., 80., 100.]
    assert anchors(f, 'Matched pairs')['y'] == [2., 77., 102.]
    identity = anchors(f, 'Identity: y = x')
    assert identity['x'] == identity['y'] and 'customdata' not in identity and 'meta' not in identity
    signed = ld.make_figure(s, ld.MODES[2])
    assert anchors(signed, 'Matched pairs')['y'] == [p['residual'] for p in s['pairs']]
    assert anchors(signed, 'Zero residual')['y'] == [0., 0.]
    pct = ld.make_figure(s, ld.MODES[3])
    assert anchors(pct, 'Matched pairs')['x'] == [200., 300.]
    assert anchors(pct, 'Matched pairs')['y'] == [p['residual_pct'] for p in s['pairs'][1:]]
    assert s['pairs'][0]['relative_reason'] == 'zero_lab_denominator'
    assert s['statistics']['relative_count'] == 2 and s['statistics']['relative_excluded_count'] == 1


def test_invalid_model_pressure_no_matches_but_observations_remain():
    s = series()[VISCOSITY]
    assert s['state'] == 'no_matches'
    assert s['invalid_model_pressures'][0]['pointer'] == '/model/viscosity/0'
    assert all(s['statistics'][k] is None for k in ld.STATS)
    assert ld.make_figure(s, ld.MODES[1]) is None
    assert ld.make_figure(s, ld.MODES[2]) is None
    assert anchors(ld.make_figure(s, ld.MODES[0]), 'EOS observations')['x'] == [100.]


@pytest.mark.parametrize('problem', ['selection', 'section', 'revision', 'units', 'schema', 'digest', 'rule',
                                     'pointer', 'candidate', 'stats', 'state', 'residual', 'typed_number',
                                     'duplicate', 'inconsistent_exclusion'])
def test_bad_optional_lab_is_refused_but_stored_pvt_retained(qtbot, problem):
    d = data()
    e = d['laboratory_matching']
    s = e['series'][0]
    p = s['pairs'][0]
    if problem == 'selection': e['artifact_selection'] = {}
    elif problem == 'section': d['laboratory_matching'] = None
    elif problem == 'revision': e['version_id'] = 5
    elif problem == 'units': e['unit_system'] = 'FIELD'
    elif problem == 'schema': e['payload_schema'] = True
    elif problem == 'digest': e['payload_sha256'] = '1'*64
    elif problem == 'rule': s['rule']['model_series'] = 'dl'
    elif problem == 'pointer': p['lab']['pointer'] = '/lab/other/0'
    elif problem == 'candidate': p['model_candidates'][0]['numeric_value'] = 42
    elif problem == 'stats': s['statistics']['matched_count'] = 999
    elif problem == 'state': s['state'] = 'complete'
    elif problem == 'residual': p['residual'] = None
    elif problem == 'typed_number': p['lab']['numeric_value'] = 99
    elif problem == 'duplicate': s['pairs'][1]['lab']['pointer'] = p['lab']['pointer']
    elif problem == 'inconsistent_exclusion': s['pairs'][1]['residual_pct'] = 0.
    parsed = fd.parse_dataset(json.dumps(d), 0, 1)
    v = FluidStoredView()
    qtbot.addWidget(v)
    v._show(data())
    assert v.lab_view._figure is not None
    v._show(parsed)
    assert v._figure is not None and v.rows_model.rowCount() == 2
    assert v.lab_view._figure is None and not v.lab_view.series
    assert v.lab_view.pairs.rowCount() == 0 and v.lab_view.models.rowCount() == 0
    assert 'Invalid laboratory evidence' in v.lab.text()


def test_real_refused_artifact_is_empty_and_stored_pvt_usable(qtbot):
    v = FluidStoredView()
    qtbot.addWidget(v)
    v._show(data('refused'))
    assert v._figure is not None
    assert v.lab_view._figure is None and not v.lab_view.property_combo.isEnabled()
    assert 'payload_size_mismatch' in v.lab_view.context.text()
    assert v.lab_view.statistics.text() == ''


def test_native_navigation_selection_mode_and_reset_zoom(qtbot):
    v = FluidStoredView()
    qtbot.addWidget(v)
    v.resize(1280, 900)
    v.show()
    v._show(data())
    l = v.lab_view
    v.view_tabs.setCurrentWidget(l)
    assert 'stored PVT: FIELD' in l.warning.text()
    assert l.pairs.rowCount() == l.models.rowCount() == 5
    assert all(not t['showlegend'] for t in l._figure['data'])
    assert not l.legend_entries[0][1].isHidden() and l.legend_entries[3][1].isHidden()
    assert '1/5 absolute' in l.coverage.text()
    l._point_clicked('fluid_lab_point', {'curveNumber': 0, 'pointNumber': 0})
    assert l.pair_table.selectionModel().selectedRows()[0].row() == 0
    assert set(anchors(l._figure, 'Selected evidence')['customdata']) == {
        ('lab', '/lab/cce/0'), ('model', '/model/cce/0')}
    l._point_clicked('fluid_lab_point', {'curveNumber': 2, 'pointNumber': 4})
    assert l.tables.currentWidget() is l.model_table
    assert l.model_table.selectionModel().selectedRows()[0].row() == 4
    assert '/model/cce/4' in l.detail.toPlainText()
    l.mode_combo.setCurrentIndex(1)
    assert 'no point' in l.note.text()
    l._point_clicked('fluid_lab_point', {'curveNumber': 1, 'pointNumber': 0})
    assert l.tables.currentWidget() is l.model_table  # unselectable identity guide
    l.pair_table.selectRow(0)
    assert anchors(l._figure, 'Selected evidence')['customdata'] == [('lab', '/lab/cce/0')]
    l._point_clicked('fluid_lab_point', {'curveNumber': 0})
    assert l.pair_table.selectionModel().selectedRows()[0].row() == 0
    l.property_combo.setCurrentIndex(2)
    assert l._selected is None and l.pairs.rowCount() == 3
    l.mode_combo.setCurrentIndex(3)
    l.pair_table.selectRow(0)
    assert 'no point' in l.note.text() and 'zero_lab_denominator' in l.detail.toPlainText()
    ranges = l.canvas.view_ranges()
    lo, hi, bottom, top = ranges[0]
    l.canvas.restore_ranges([(lo, (lo+hi)/2, bottom, top)])
    assert l.canvas.view_ranges() != ranges
    v.reset_zoom()
    assert l.canvas.view_ranges() == ranges
    v.invalidate()
    assert l._figure is None and not l.series and l.detail.toPlainText() == ''
    assert 'FIELD' not in l.warning.text() and v.view_tabs.currentIndex() == 0


def test_workbench_lab_evidence_does_not_enable_decision(qtbot, workspace, monkeypatch):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.set_model_versions([{'kind': 'fluid', 'model_name': 'Synthetic', 'version_id': 1,
                           'version': 1, 'status': 'draft'}])
    w.set_active(True)
    monkeypatch.setattr(backend.StudyReader, 'read_fluid_qc_data', lambda *_: data())
    w.open_stored_fluid(workspace, 1)
    qtbot.waitUntil(lambda: not w.stored_fluid.loading, timeout=5000)
    l = w.stored_fluid.lab_view
    w.stored_fluid.view_tabs.setCurrentWidget(l)
    assert l._figure is not None and w.decision_bar.isHidden() and not w.approve_btn.isEnabled()
    assert w.loaded_version() is None and not w.server.is_running
    w.set_active(False)
    assert not l.series and l.pairs.rowCount() == 0
    w.stop_workbench()
    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()
