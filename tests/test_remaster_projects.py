"""A Remaster in Studio (#75, agugun/arsnt#355): listed through Core beside the Studies, read through Core, shown in
the existing overview, graph and AI preview; never confused with a Study of the same name; an older Core, a missing
CLI, a failing Core, missing outputs and a late answer each handled. The record is a real `arsnt remaster status
SPE1 --json` from Core 11311c8, and the contract a real recording of the same Core."""
import json
import subprocess
from pathlib import Path

import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from arsnt_studio import backend
from arsnt_studio import evidence as ev
from arsnt_studio import remaster_view as rv
from arsnt_studio.app import Studio
from arsnt_studio.backend import StudyReader

from test_backend import core_contract

FIXTURES = Path(__file__).parent / 'fixtures'
REMASTER_CONTRACT = 'contract-1-schema-25-remaster.json'


def spe1_remaster(ws, *, report=True, raw=True) -> dict:
    """The real SPE1 record, in this workspace's Remasters' home, with the folders it names."""
    root = ws.file_store / 'remaster' / 'SPE1'
    record = json.loads((FIXTURES / 'remaster-status-spe1.json').read_text().replace('{root}', str(root)))
    (root / 'reports').mkdir(parents=True, exist_ok=True)
    (root / 'remaster.json').write_text(json.dumps(record))
    if raw:
        (root / 'raw' / 'SPE1.deck-extract').mkdir(parents=True, exist_ok=True)
    if report:
        (root / 'reports' / 'report.md').write_text('# Remaster SPE1\n')
    return record


def fake_core(monkeypatch, ws, record, *, contract=REMASTER_CONTRACT, fail=None, status_code=0, hook=None):
    """Core answering the commands Studio uses: its contract, `projects`, `remaster status` and `review list`. fail:
    a command name answered with exit 2 and a reason on stderr."""
    calls = []
    monkeypatch.setattr(backend.shutil, 'which', lambda name, *a, **k: '/test/arsnt' if name == 'arsnt' else None)
    answers = {
        'contract': (0, core_contract(ws, contract)),
        'projects': (0, {'projects': [{'type': 'study', 'id': 'study-1', 'name': 'SPE1', 'root': 'x',
                                       'status': 'active'}] + ([{k: record[k] for k in
                                                                 ('type', 'id', 'name', 'root', 'status')}]
                                                               if record else [])}),
        'remaster': (status_code, record),
        'review': (0, {'decks': []}),
    }

    def run(command, **kwargs):
        verb = command[3]
        calls.append(command[3:])
        if hook:
            hook(command[3:])
        if verb == fail:
            return subprocess.CompletedProcess(command, 2, stdout='', stderr=f'{verb}: Core refused')
        code, payload = answers[verb]
        return subprocess.CompletedProcess(command, code, stdout=json.dumps(payload), stderr='')
    monkeypatch.setattr(backend.subprocess, 'run', run)
    return calls


# ---------------------------------------------------------------- the adapter
def test_a_study_and_a_remaster_of_the_same_name_are_both_listed(workspace, monkeypatch):
    record = spe1_remaster(workspace)
    calls = fake_core(monkeypatch, workspace, record)
    projects = StudyReader(workspace).list_projects()
    assert [(p['type'], p['name']) for p in projects] == [('study', 'SPE1'), ('remaster', 'SPE1')]
    assert projects[0]['id'] == 1 and projects[1]['id'] == record['id']
    assert calls == [['contract', '--json'], ['projects', '--json']]


def test_core_is_asked_again_only_when_a_remaster_changes(workspace, monkeypatch):
    record = spe1_remaster(workspace)
    calls = fake_core(monkeypatch, workspace, record)
    reader = StudyReader(workspace)
    reader.remasters()
    reader.remaster('SPE1')
    reader.remasters()
    reader.remaster('SPE1')
    assert [c[0] for c in calls].count('projects') == 1 and [c[0] for c in calls].count('remaster') == 1
    path = workspace.file_store / 'remaster' / 'SPE1' / 'remaster.json'
    path.write_text(path.read_text() + ' ')          # run again: its record changed
    reader.remasters()
    reader.remaster('SPE1')
    assert [c[0] for c in calls].count('projects') == 2 and [c[0] for c in calls].count('remaster') == 2


def test_an_older_core_lists_studies_only(workspace, monkeypatch):
    """A Core whose contract doesn't declare `projects` (the schema-25 recording of 543ef82): Studies, as before."""
    record = spe1_remaster(workspace)
    calls = fake_core(monkeypatch, workspace, record, contract='contract-1-schema-25.json')
    reader = StudyReader(workspace)
    assert [p['type'] for p in reader.list_projects()] == ['study']
    assert reader.remaster_support == 'older-core' and calls == [['contract', '--json']]
    with pytest.raises(ValueError, match='no Remasters'):
        reader.remaster('SPE1')


def test_no_cli_on_path_lists_studies_only(workspace):
    spe1_remaster(workspace)
    reader = StudyReader(workspace)
    assert [p['type'] for p in reader.list_projects()] == ['study'] and reader.remaster_support == 'no-core'
    with pytest.raises(ValueError, match='not found on PATH'):
        reader.remaster('SPE1')


def test_a_failing_core_is_an_error_not_an_empty_list(workspace, monkeypatch):
    record = spe1_remaster(workspace)
    calls = fake_core(monkeypatch, workspace, record, fail='projects')
    reader = StudyReader(workspace)
    with pytest.raises(ValueError, match='Core refused'):
        reader.remasters()
    with pytest.raises(ValueError, match='Core refused'):     # remembered: Core isn't asked again at once
        reader.remasters()
    assert [c[0] for c in calls].count('projects') == 1


def test_a_failed_stage_is_a_record_and_a_refusal_is_an_error(workspace, monkeypatch):
    record = spe1_remaster(workspace)
    record['status'] = 'failed'
    record['stages'][1].update(status='failed', reason='Core could not read the deck')
    fake_core(monkeypatch, workspace, record, status_code=2)
    assert StudyReader(workspace).remaster('SPE1')['status'] == 'failed'
    fake_core(monkeypatch, workspace, record, fail='remaster')
    with pytest.raises(ValueError, match='Core refused'):
        StudyReader(workspace).remaster('SPE1')


@pytest.mark.parametrize('change, message', [
    (lambda r: r.update(root='/elsewhere/SPE1'), 'status or folder'),
    (lambda r: r.update(name='OTHER'), 'another project'),
    (lambda r: r['stages'][0].update(status='great'), 'stages are out of form'),
    (lambda r: r['outputs'].update(report='/etc/passwd'), 'report is outside'),
])
def test_an_answer_out_of_form_is_refused(workspace, monkeypatch, change, message):
    record = spe1_remaster(workspace)
    change(record)
    fake_core(monkeypatch, workspace, record)
    with pytest.raises(ValueError, match=message):
        StudyReader(workspace).remaster('SPE1')


# ---------------------------------------------------------------- the words
def test_the_view_says_what_core_recorded():
    record = json.loads((FIXTURES / 'remaster-status-spe1.json').read_text().replace('{root}', '/ws/SPE1'))
    g = rv.graph(record)
    assert {n: (g.nodes[n].column, g.nodes[n].state) for n in g.nodes} == {
        'inspect': (0, 'complete'), 'extract': (1, 'complete'), 'package': (2, 'complete'),
        'rebuild': (3, 'skipped'), 'compare': (4, 'skipped'), 'report': (0, 'complete')}
    text = '\n'.join(line.text for line in rv.details(record, g, 'compare'))
    assert "Core's reason: rebuild did not finish" in text and 'rebuild did not finish (skipped)' in text
    guide = '\n'.join(line.text for line in rv.copy_guidance(record))
    assert 'The whole package, intact' in guide and 'Dataset controls' in guide and 'with wells beside it' in guide
    assert 'Not alone: history' in guide and 'Not alone: pvt' in guide and 'not original measurements' in guide


def test_an_older_record_without_datasets_offers_the_package_only():
    record = json.loads((FIXTURES / 'remaster-status-spe1.json').read_text().replace('{root}', '/ws/SPE1'))
    record['outputs']['datasets'] = []
    guide = '\n'.join(line.text for line in rv.copy_guidance(record))
    assert 'only the whole package can be copied' in guide and 'Dataset' not in guide


# ---------------------------------------------------------------- the window
@pytest.fixture
def studio(qtbot, workspace, monkeypatch):
    record = spe1_remaster(workspace)
    calls = fake_core(monkeypatch, workspace, record)
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()) or True)
    w = Studio(None)
    qtbot.addWidget(w)
    w.timer.stop()
    w.resize(1400, 900)
    w.connect_config(str(workspace.config))
    w.show()
    return type('S', (), {'w': w, 'ws': workspace, 'record': record, 'calls': calls, 'opened': opened})


def select(w, data):
    w.selector.setCurrentIndex(w.selector.findData(data))


def overview(w) -> list[str]:
    return [w.overview_list.item(i).text().strip() for i in range(w.overview_list.count())]


def test_the_selector_keeps_a_study_and_a_remaster_of_the_same_name_apart(studio):
    w, key = studio.w, f"remaster:{studio.record['id']}"
    assert [w.selector.itemText(i) for i in range(w.selector.count())] == ['SPE1', 'SPE1 · Remaster']
    assert w.selector.findData(1) == 0 and w.selector.findData(key) == 1
    select(w, key)
    assert w.remaster['id'] == studio.record['id'] and w.current is None and not w.board_fresh
    assert 'SPE1 · Remaster · done · 4 of 6 stages done' in w.overview_progress.text()
    assert 'compare — ⤼ skipped: rebuild did not finish' in overview(w)
    assert set(w.graph_page._items) == {'inspect', 'extract', 'package', 'rebuild', 'compare', 'report'}
    assert 'Remaster' in w.summary.text() and 'SPE1CASE1.DATA' in w.summary.text()
    assert not w.workflow.rowCount() and not w.open_folder.isEnabled()      # Study actions are off
    select(w, 1)
    assert w.remaster is None and w.current['study']['name'] == 'SPE1' and w.board_fresh
    assert 'inspect' not in w.graph_page._items and w.workflow.rowCount()


def test_the_outputs_open_and_missing_ones_say_so(studio):
    w = studio.w
    select(w, f"remaster:{studio.record['id']}")
    w.open_target(('remaster-folder',), w.overview_study)
    w.open_target(('remaster-report',), w.overview_study)
    root = studio.ws.file_store / 'remaster' / 'SPE1'
    assert studio.opened == [f'{root}/raw/', str(root / 'reports' / 'report.md')]
    (root / 'reports' / 'report.md').unlink()
    w.open_target(('remaster-report',), w.overview_study)
    assert len(studio.opened) == 2 and 'The report of Remaster SPE1 is missing' in w.statusBar().currentMessage() + \
        ' '.join(overview(w))
    w.open_target(('remaster-file', '../../studies/SPE1'), w.overview_study)     # never outside its folder
    assert len(studio.opened) == 2


def test_a_link_from_another_project_does_nothing(studio):
    w = studio.w
    select(w, f"remaster:{studio.record['id']}")
    key = w.overview_study
    select(w, 1)
    w.open_target(('remaster-folder',), key)
    assert studio.opened == []


def test_an_answer_for_a_remaster_left_behind_is_discarded(studio, monkeypatch):
    w, key = studio.w, f"remaster:{studio.record['id']}"
    real = w.reader.remaster

    def late(name, **kw):                       # the engineer goes back to the Study while Core answers
        w.selector.blockSignals(True)
        select(w, 1)
        w.selector.blockSignals(False)
        return real(name, **kw)
    monkeypatch.setattr(w.reader, 'remaster', late)
    select(w, key)
    assert w.remaster is None and 'inspect' not in w.graph_page._items


def test_a_failing_core_marks_it_stale_and_keeps_the_projects(studio, monkeypatch):
    w = studio.w
    fake_core(monkeypatch, studio.ws, studio.record, fail='projects')
    w.reader._projects = None                   # what changes next: Core is asked again
    w.reload()
    assert [w.selector.itemText(i) for i in range(w.selector.count())] == ['SPE1', 'SPE1 · Remaster']
    assert not w.board_fresh and 'Remasters not listed' in w.statusBar().currentMessage()


def test_an_older_core_shows_studies_only(qtbot, workspace, monkeypatch):
    spe1_remaster(workspace)
    fake_core(monkeypatch, workspace, None, contract='contract-1-schema-25.json')
    w = Studio(None)
    qtbot.addWidget(w)
    w.timer.stop()
    w.connect_config(str(workspace.config))
    assert [w.selector.itemText(i) for i in range(w.selector.count())] == ['SPE1']
    assert w.board_fresh and w.current['study']['name'] == 'SPE1'


def test_the_ai_preview_names_the_workflow_and_the_project(studio, monkeypatch):
    w = studio.w
    select(w, f"remaster:{studio.record['id']}")
    w.open_target(('remaster-evidence',), w.overview_study)
    w.graph_page.select('compare')
    w.open_target(('remaster-evidence', 'compare'), w.graph_page.study_id)
    assert [i.label for i in w.evidence_items] == ['Remaster SPE1 (done)', 'Remaster SPE1 stage compare (skipped)']
    w.build_evidence_preview()
    text = w.evidence_preview.toPlainText()
    assert 'Workflow: remaster' in text and f"Project ID: {studio.record['id']}" in text and 'Remaster: SPE1' in text
    assert 'rebuild did not finish' in text
    assert w._evidence_send_blocker() == 'No local AI client is available.'      # an unavailable client
    assert w._evidence_still_current(w._checked_evidence())
    select(w, 1)                                 # the Study: the Remaster's evidence is another project's
    assert all('belongs to Remaster SPE1' in why for why in w.evidence_stale.values()) and len(w.evidence_stale) == 2


def test_evidence_from_a_remaster_run_again_is_not_sent(studio, monkeypatch):
    w = studio.w
    select(w, f"remaster:{studio.record['id']}")
    w.open_target(('remaster-evidence',), w.overview_study)
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, _t, text: warnings.append(text))
    again = dict(studio.record, updated='2026-12-18T00:00:00Z')
    fake_core(monkeypatch, studio.ws, again)
    assert not w._evidence_still_current(w._checked_evidence())
    assert 'was run again since it was attached' in warnings[0]


def test_a_study_preview_names_its_workflow_and_project():
    item = ev.Evidence('task', 'Task data', 1, 'SPE1', {'task': 'data'})
    text = ev.compose('explain', '', [item], workspace='/ws', stamp='now')
    assert 'Workflow: study' in text and 'Project ID: study-1' in text and 'Study: SPE1' in text
