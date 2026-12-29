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
    assert cells[1][3:5] == ['v2 (qc_ready, ID 102)', 'v1 (approved, ID 101)'] and cells[0][5] == '—'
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
