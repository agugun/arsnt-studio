"""#284: a study's readiness by engineering component, as Core gives it (agugun/arsnt#660). Studio shows Core's
status, reason and next action, adds no rule, and runs no action. Payloads are synthetic, in the shape Core's
arsnt/core/readiness.py writes."""
from __future__ import annotations

import json
import subprocess

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from arsnt_studio import backend
from arsnt_studio import study_readiness as sr
from arsnt_studio.app import Studio
from arsnt_studio.backend import StudyReader
from tests.test_overview import connect

LABELS = {'not_started': 'Not started', 'in_progress': 'In progress', 'ready_for_review': 'Ready for review',
          'accepted': 'Accepted', 'needs_attention': 'Needs attention'}
NAMES = {'geo': 'Geological', 'fluid': 'Fluid', 'res': 'Rock', 'well': 'Well'}


def _row(component, status, reason, next_action=None, **extra):
    return {'component': component, 'name': NAMES.get(component, 'Reservoir'), 'status': status,
            'label': LABELS[status], 'reason': reason, 'next_action': next_action,
            'detail': {'model_status': None}, **extra}


def payload(study='SPE1') -> dict:
    comps = [
        _row('geo', 'accepted', 'SPE1_Geo v1 is approved', latest={'version_id': 1, 'version': 1,
                                                                  'status': 'approved'},
             latest_approved={'version_id': 1, 'version': 1, 'status': 'approved'}),
        _row('fluid', 'needs_attention', 'SPE1_Oil v2 has open change comments (#1)',
             'answer them (arsnt review thread <feedback_id> --reply <text>), or reject the version',
             latest={'version_id': 102, 'version': 2, 'status': 'qc_ready'},
             latest_approved={'version_id': 101, 'version': 1, 'status': 'approved'}),
        _row('res', 'in_progress', 'SPE1_Res v1 is a draft, not yet submitted for review',
             'the res-modeler finishes it and submits it for review',
             latest={'version_id': 7, 'version': 1, 'status': 'draft'}, latest_approved=None),
        _row('well', 'not_started', 'SPE1_Wells has no version yet', 'build it: arsnt study build well SPE1 --complete',
             latest=None, latest_approved=None),
    ]
    res = _row('reservoir', 'ready_for_review', "deck 12's initialization waits for a decision",
               'look at it (arsnt results open --deck 12 --init), then arsnt review accept-init 12 or reject it with '
               'a comment', deck={'id': 12, 'name': 'SPE1', 'status': 'validated'})
    res['detail'] = {'deck_status': 'validated', 'initialization': 'waiting', 'view_current': True}
    rows = [*comps, res]
    return {'schema': {'name': 'arsnt.study_readiness', 'version': 1}, 'study': study,
            'statuses': [{'status': s, 'label': LABELS[s], 'count': sum(r['status'] == s for r in rows)}
                         for s in sr.STATUSES],
            'components': comps, 'reservoir': res,
            'engineering_acceptance': {'state': 'not_evaluated', 'reason': 'versioned_policy_unavailable',
                                       'message': 'Accepted means the decision recorded today; engineering '
                                                  'acceptance under the versioned policy (#439) is not evaluated.'},
            'spoken_summary': 'Study SPE1: Geological accepted; Fluid needs attention; Rock in progress; '
                              'Well not started; Reservoir ready for review.'}


CONTRACT = {'commands': {'study readiness': {'args': '<study> --json', 'json': list(payload())}}}


# --- reader ---

def test_parse_takes_core_s_payload():
    data = sr.parse(json.dumps(payload()), 0, 'SPE1')
    assert [r['component'] for r in sr.rows(data)] == ['geo', 'fluid', 'res', 'well', 'reservoir']


@pytest.mark.parametrize('break_it,what', [
    (lambda d: d.update(schema={'name': 'arsnt.study_readiness', 'version': 2}), 'schema'),
    (lambda d: d.update(study='Other'), 'study mismatch'),
    (lambda d: d.pop('reservoir'), 'missing fields'),
    (lambda d: d['components'].reverse(), 'in that order'),
    (lambda d: d['components'][0].update(status='done'), 'unknown status'),
    (lambda d: d['components'][1].update(latest={'version_id': '102', 'status': 'qc_ready'}), 'latest'),
    (lambda d: d['components'][2].update(next_action=3), 'next_action'),
    (lambda d: d['components'][2].update(detail=None), 'detail'),
    (lambda d: d['reservoir'].update(deck={'id': '12'}), 'deck'),
    (lambda d: d['statuses'][0].update(count='1'), 'statuses'),
    (lambda d: d.update(engineering_acceptance='not_evaluated'), 'engineering_acceptance'),
])
def test_parse_refuses_a_wrong_shape(break_it, what):
    d = payload()
    break_it(d)
    with pytest.raises(ValueError, match='Invalid or unsupported study readiness') as err:
        sr.parse(json.dumps(d), 0, 'SPE1')
    assert what in str(err.value)


def test_parse_refuses_core_s_refusal_and_bad_json():
    with pytest.raises(ValueError, match=r'Core refused study readiness \(exit 1\): no study Nope'):
        sr.parse('', 1, 'Nope', 'no study Nope')
    with pytest.raises(ValueError, match='malformed JSON'):
        sr.parse('{', 0, 'SPE1')


def test_declared_and_the_row_texts():
    assert sr.declared(CONTRACT) and not sr.declared({'commands': {}}) and not sr.declared(None)
    data = payload()
    fluid, res, well, reservoir = data['components'][1], data['components'][2], data['components'][3], \
        data['reservoir']
    assert sr.latest_text(fluid) == ('v2 (qc_ready, ID 102)', 'v1 (approved, ID 101)')
    assert sr.latest_text(well) == ('—', '—')
    assert sr.latest_text(reservoir) == ('deck 12 (validated)', 'initialization: waiting')
    assert sr.counts_text(data).startswith('Not started: 1 · In progress: 1 · Ready for review: 1')
    assert sr.evidence_target(fluid) == ('fluid', 102) and sr.evidence_target(res) == ('res', 7)
    assert sr.evidence_target(well) is None and sr.evidence_target(reservoir) == ('init', 12)


def test_the_backend_runs_only_the_declared_read(monkeypatch, tmp_path):
    conn = backend.Connection(config=tmp_path / 'c.toml', database=tmp_path / 'db', file_store=tmp_path,
                              working_dir=tmp_path)
    reader = StudyReader(conn)
    calls = []
    monkeypatch.setattr(backend.Connection, 'load', classmethod(lambda cls, _p: conn))

    def verified():
        reader.contract = CONTRACT
        return '/usr/bin/arsnt'
    monkeypatch.setattr(reader, '_verified_cli', verified)
    monkeypatch.setattr(subprocess, 'run', lambda args, **kw: calls.append(args) or
                        subprocess.CompletedProcess(args, 0, json.dumps(payload()), ''))
    assert reader.read_study_readiness('SPE1')['study'] == 'SPE1'
    assert calls == [['/usr/bin/arsnt', '--config', str(conn.config), 'study', 'readiness', 'SPE1', '--json']]

    def older():
        reader.contract = {'commands': {}}
        return '/usr/bin/arsnt'
    monkeypatch.setattr(reader, '_verified_cli', older)
    with pytest.raises(ValueError, match='Core does not declare study readiness.'):
        reader.read_study_readiness('SPE1')
    assert len(calls) == 1
    with pytest.raises(ValueError, match='Invalid study'):
        reader.read_study_readiness(' ')


# --- the page ---

def test_the_page_shows_core_s_rows_with_icons_and_no_colour(qtbot):
    page = sr.StudyReadinessPage()
    qtbot.addWidget(page)
    page.set_data(payload())
    t = page.tree
    cells = [[t.topLevelItem(i).text(c) for c in range(t.columnCount())] for i in range(t.topLevelItemCount())]
    assert [c[:2] for c in cells] == [['Geological', 'Accepted'], ['Fluid', 'Needs attention'],
                                      ['Rock', 'In progress'], ['Well', 'Not started'],
                                      ['Reservoir', 'Ready for review']]
    assert cells[1][3:5] == ['v2 (qc_ready, ID 102)', 'v1 (approved, ID 101)'] and cells[0][6] == '—'
    for i in range(t.topLevelItemCount()):
        item = t.topLevelItem(i)
        assert not item.icon(1).isNull()                            # D5: an icon per status
        for c in range(t.columnCount()):
            assert item.background(c).style() == Qt.NoBrush and item.foreground(c).style() == Qt.NoBrush
    assert page.counts_label.text().startswith('Not started: 1')
    assert 'not evaluated' in page.note_label.text() and page.state_label.text().startswith('Study SPE1')


def test_copy_command_and_show_evidence(qtbot):
    page = sr.StudyReadinessPage()
    qtbot.addWidget(page)
    page.set_data(payload())
    shown = []
    page.evidence_requested.connect(shown.append)
    assert page.selected_row()['component'] == 'geo'
    assert not page.copy_btn.isEnabled() and page.evidence_btn.isEnabled()     # no next action for accepted
    page.select_component('fluid')
    page.copy_command()
    assert QApplication.clipboard().text().startswith('answer them (arsnt review thread')
    page.show_evidence()
    page.select_component('well')
    assert page.copy_btn.isEnabled() and not page.evidence_btn.isEnabled()     # nothing built yet
    page.show_evidence()
    page.select_component('reservoir')
    page.show_evidence()
    assert shown == [('fluid', 102), ('init', 12)]


def test_the_page_s_other_states(qtbot):
    page = sr.StudyReadinessPage()
    qtbot.addWidget(page)
    page.set_not_provided()
    assert sr.NOT_PROVIDED in page.state_label.text() and page.tree.topLevelItemCount() == 0
    page.set_error('Core refused study readiness (exit 1): boom')
    assert page.state_label.text() == 'Readiness unavailable: Core refused study readiness (exit 1): boom'
    assert not page.copy_btn.isEnabled() and not page.evidence_btn.isEnabled()


# --- in Studio ---

@pytest.fixture
def studio(qtbot, collaboration_workspace, monkeypatch):
    calls = []
    answer = {'data': payload(), 'error': None}

    def read(self, study):
        calls.append(study)
        if answer['error']:
            raise ValueError(answer['error'])
        return answer['data']
    monkeypatch.setattr(StudyReader, 'read_study_readiness', read)
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    return type('S', (), {'w': window, 'ws': collaboration_workspace, 'calls': calls, 'answer': answer})


def test_a_study_opens_on_readiness_and_the_read_writes_nothing(qtbot, studio):
    before = studio.ws.database.read_bytes()
    connect(studio)
    w = studio.w
    assert w.tabs.currentWidget() is w.readiness_page
    root = w.project_tree.topLevelItem(0)
    assert root.child(0).text(0) == 'Readiness'                         # the first node under the study
    qtbot.waitUntil(lambda: w.readiness_page.tree.topLevelItemCount() == 5)
    assert studio.calls == ['SPE1']
    w.refresh()                                                         # the board didn't change: Core isn't asked
    qtbot.wait(50)
    assert studio.calls == ['SPE1']
    assert studio.ws.database.read_bytes() == before


def test_entering_the_page_asks_again_and_other_pages_don_t(qtbot, studio):
    connect(studio)
    w = studio.w
    qtbot.waitUntil(lambda: len(studio.calls) == 1)
    w.tabs.setCurrentWidget(w.workflow_page)
    w.refresh()
    qtbot.wait(50)
    assert len(studio.calls) == 1
    w.tabs.setCurrentWidget(w.readiness_page)
    qtbot.waitUntil(lambda: len(studio.calls) == 2)


def test_an_older_core_and_a_failed_read(qtbot, studio):
    studio.answer['error'] = 'Core does not declare study readiness.'
    connect(studio)
    w = studio.w
    qtbot.waitUntil(lambda: sr.NOT_PROVIDED in w.readiness_page.state_label.text())
    studio.answer['error'] = 'Core refused study readiness (exit 1): boom'
    w.study_readiness_key = None
    w.load_study_readiness()
    qtbot.waitUntil(lambda: 'Readiness unavailable' in w.readiness_page.state_label.text())
    assert w.study_readiness_key is None                                # asked again on the next refresh


def test_show_evidence_opens_the_page_that_holds_it(qtbot, studio, monkeypatch):
    connect(studio)
    w = studio.w
    qtbot.waitUntil(lambda: w.readiness_page.tree.topLevelItemCount() == 5)
    opened = []
    monkeypatch.setattr(w, 'launch_stored_init', lambda deck: opened.append(('init', deck)))
    monkeypatch.setattr(w, 'launch_stored_fluid', lambda vid: opened.append(('fluid', vid)))
    monkeypatch.setattr(w.workbench_page, 'select_model_version', lambda kind, vid: (kind, vid) == ('fluid', 102))
    w.readiness_page.select_component('reservoir')
    w.readiness_page.show_evidence()
    w.tabs.setCurrentWidget(w.readiness_page)
    w.readiness_page.select_component('fluid')
    w.readiness_page.show_evidence()
    assert w.tabs.currentWidget() is w.workbench_page
    w.tabs.setCurrentWidget(w.readiness_page)
    w.readiness_page.select_component('res')                            # not in the workbench list: says so
    w.readiness_page.show_evidence()
    assert opened == [('init', 12), ('fluid', 102)]
    assert 'res version 7 is not in the QC workbench list' in w.statusBar().currentMessage()


# --- what the study uses (#288) ---

def _adopted(data):
    """Core's `adopted` (agugun/arsnt#680): geo's first version adopted; fluid's v2 approved since, the study still on
    v1 (fluid's latest is v2 qc_ready here, so the reason and next action are about it); res reopened, its v1 kept as
    the baseline; well with nothing adopted; the deck and run in use."""
    c = {r['component']: r for r in data['components']}
    c['geo']['adopted'] = {'version_id': 1, 'model': 'SPE1_Geo', 'version': 1, 'current': True, 'task_status': 'done'}
    c['fluid']['adopted'] = {'version_id': 101, 'model': 'SPE1_Oil', 'version': 1, 'current': True,
                             'task_status': 'done'}
    c['res']['adopted'] = {'version_id': 6, 'model': 'SPE1_Res', 'version': 0, 'current': False,
                           'task_status': 'ready'}
    c['well']['adopted'] = None
    data['reservoir']['adopted'] = {'deck_id': 11, 'run_id': 4, 'current': True}
    return data


def test_in_use_shows_what_the_study_uses_and_a_baseline():
    data = sr.parse(json.dumps(_adopted(payload())), 0, 'SPE1')
    geo, fluid, res, well = data['components']
    assert sr.in_use_text(geo) == ('v1 (ID 1)', 'What the study uses.')
    assert sr.in_use_text(fluid)[0] == 'v1 (ID 101)'              # not the newer approved one, until adopted
    assert sr.in_use_text(res) == ('v0 (ID 6) (baseline)', sr.BASELINE_TIP)
    assert sr.in_use_text(well)[0] == '—' and 'Nothing adopted yet' in sr.in_use_text(well)[1]
    assert sr.in_use_text(data['reservoir']) == ('deck 11, run 4', 'What the study uses.')
    data['reservoir']['adopted'] = {'deck_id': 11, 'run_id': None, 'current': False}
    assert sr.in_use_text(data['reservoir']) == ('deck 11 (baseline)', sr.BASELINE_TIP)


def test_an_older_core_reports_nothing_in_use_and_still_reads():
    data = sr.parse(json.dumps(payload()), 0, 'SPE1')              # no `adopted`: Core before agugun/arsnt#680
    assert all(sr.in_use_text(r)[0] == sr.NOT_REPORTED for r in sr.rows(data))
    assert sr.REQUIRED_FIELDS == {'schema', 'study', 'statuses', 'components', 'reservoir', 'engineering_acceptance'}


@pytest.mark.parametrize('break_it,what', [
    (lambda d: d['components'][0].update(adopted={'version_id': '1'}), 'geo adopted'),
    (lambda d: d['components'][0].update(adopted={'version_id': 1, 'current': 'yes'}), 'geo adopted'),
    (lambda d: d['components'][0].update(adopted=[1]), 'geo adopted'),
    (lambda d: d['reservoir'].update(adopted={'run_id': 4}), 'reservoir adopted'),
    (lambda d: d['reservoir'].update(adopted={'deck_id': 11, 'run_id': '4'}), 'run_id'),
])
def test_parse_refuses_a_wrong_adopted(break_it, what):
    d = _adopted(payload())
    break_it(d)
    with pytest.raises(ValueError, match='Invalid or unsupported study readiness') as err:
        sr.parse(json.dumps(d), 0, 'SPE1')
    assert what in str(err.value)


def test_the_page_s_in_use_column_and_copying_the_adopt_command(qtbot):
    data = _adopted(payload())
    adopt = 'adopt it when you want the study to use it: arsnt study adopt SPE1 fluid 102'
    data['components'][1].update(status='accepted', label='Accepted', next_action=adopt,
                                 reason='SPE1_Oil v2 is approved, not yet adopted: the study still uses v1 (version '
                                        '101)')
    page = sr.StudyReadinessPage()
    qtbot.addWidget(page)
    page.set_data(data)
    t = page.tree
    assert sr.COLUMNS[sr.IN_USE] == 'In use' and sr.IN_USE == sr.COLUMNS.index('Next action') - 1
    assert [t.topLevelItem(i).text(sr.IN_USE) for i in range(5)] == [
        'v1 (ID 1)', 'v1 (ID 101)', 'v0 (ID 6) (baseline)', '—', 'deck 11, run 4']
    assert t.topLevelItem(2).toolTip(sr.IN_USE) == sr.BASELINE_TIP
    assert t.topLevelItem(1).text(sr.IN_USE + 1) == adopt
    page.select_component('fluid')
    page.copy_command()
    assert QApplication.clipboard().text() == adopt               # copied as given; Studio runs nothing


# --- #328: explicit, guarded adoption ---
def _replacement():
    data = _adopted(payload())
    row = data['components'][1]
    row.update(status='accepted', label='Accepted',
               latest={'version_id': 102, 'version': 2, 'status': 'approved'},
               latest_approved={'version_id': 102, 'version': 2, 'status': 'approved'})
    return data


def test_guarded_action_only_enabled_for_compatible_current_replacement(qtbot):
    page = sr.StudyReadinessPage()
    qtbot.addWidget(page)
    page.set_data(_replacement())
    page.select_component('fluid')
    page.set_adoption_active(True)
    assert not page.adopt_btn.isEnabled()  # older Core
    page.set_adoption_capability(True)
    assert page.adopt_btn.isEnabled()
    with qtbot.waitSignal(page.adoption_requested):
        page.adopt_btn.click()
    page.select_component('geo')
    assert not page.adopt_btn.isEnabled()
    page.select_component('fluid')
    page.set_loading('SPE1')
    assert not page.adopt_btn.isEnabled()
    page.set_adoption_capability(True)
    assert not page.adopt_btn.isEnabled()
    page.set_data(_replacement())
    page.select_component('fluid')
    page.set_adoption_active(False)
    assert not page.adopt_btn.isEnabled()


def test_adoption_adapter_requires_all_guard_flags(monkeypatch, tmp_path):
    from arsnt_studio.adoption import Target, OPTIONS
    conn = backend.Connection(tmp_path / 'c.toml', tmp_path / 'db', tmp_path, tmp_path)
    reader = StudyReader(conn)
    target = Target(5, 'SPE1', 'fluid', 101, 102, 'done')
    monkeypatch.setattr(reader, '_verified_cli', lambda: '/bin/arsnt')
    for missing in OPTIONS:
        reader.contract = {'commands': {'study adopt': {'args': ' '.join(o for o in OPTIONS if o != missing)}}}
        with pytest.raises(ValueError, match='does not declare guarded adoption'):
            reader.guarded_adoption_command(target)
    reader.contract = {'commands': {'study adopt': {'args': ' '.join(OPTIONS)}}}
    assert reader.guarded_adoption_command(target) == ('/bin/arsnt', target.args(conn.config))


def test_explicit_adoption_cancel_stale_and_confirmed(qtbot, studio, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from arsnt_studio.adoption import Target
    connect(studio)
    w = studio.w
    qtbot.waitUntil(lambda: w.readiness_page.tree.topLevelItemCount() == 5)
    target = Target(5, 'SPE1', 'fluid', 101, 102, 'done')
    context = (w.connection, 7, target)
    current = [context]
    calls, refreshes = [], []
    monkeypatch.setattr(w, '_adoption_context', lambda: current[0])
    monkeypatch.setattr(w, '_refresh_after_adoption', lambda: refreshes.append(True))
    monkeypatch.setattr(w.reader, 'guarded_adoption_command', lambda target: ('/bin/arsnt', target.args(w.connection.config)))
    monkeypatch.setattr(w, '_run_review_cli', lambda *args, **kwargs: calls.append((args, kwargs)))
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: None)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.No)
    w.update_study_baseline()
    assert not calls and not refreshes

    def change(*args):
        current[0] = None
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, 'question', change)
    w.update_study_baseline()
    assert not calls and len(refreshes) == 1
    current[0] = context
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    w.update_study_baseline()
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args[:2] == ('/bin/arsnt', target.args(w.connection.config))
    assert callable(kwargs['on_result'])


def test_adoption_result_never_retries_and_always_refreshes(qtbot, studio, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from arsnt_studio.adoption import Target
    w = studio.w
    target = Target(5, 'SPE1', 'fluid', 101, 102, 'done')
    warnings, infos, refreshes = [], [], []
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: warnings.append(args))
    monkeypatch.setattr(QMessageBox, 'information', lambda *args: infos.append(args))
    monkeypatch.setattr(w, '_refresh_after_adoption', lambda: refreshes.append(True))
    w._adoption_finished(target, '', 'baseline changed', 1, True)
    w._adoption_finished(target, '', '', -1, False)
    w._adoption_finished(target, '{}', '', 0, True)
    assert len(warnings) == len(refreshes) == 3 and not infos
    data = dict(schema=dict(name='arsnt.study_adoption', version=1), study='SPE1', kind='fluid',
                adopted=dict(version_id=102), waiting_again=['deck', 'run'])
    w._adoption_finished(target, json.dumps(data), '', 0, True)
    assert len(infos) == 1 and 'deck, run' in infos[0][2] and len(refreshes) == 4
