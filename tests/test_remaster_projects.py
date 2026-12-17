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


# ---------------------------------------------------------------- comparison verdict (#80)
def _with_comparison(base: dict, *, rebuild: bool = True, compare_status: str = 'done',
                     compare_reason: str | None = None, detail: dict | None = None,
                     drop_compare: bool = False) -> dict:
    """Copy a Remaster record with controlled rebuild/compare stage fields."""
    rec = json.loads(json.dumps(base))
    rec['rebuild'] = rebuild
    stages = []
    for s in rec['stages']:
        if s['name'] == 'rebuild' and rebuild:
            s.update(status='done', reason=None, detail={'models': {'fluid': 1, 'geo': 1, 'res': 1, 'well': 1},
                                                         'deck': 'work/rebuilt.DATA'})
        elif s['name'] == 'compare':
            if drop_compare:
                continue
            s.update(status=compare_status, reason=compare_reason,
                     evidence=['reports/report.json'] if compare_status == 'done' else [],
                     detail={} if detail is None else detail)
        stages.append(s)
    rec['stages'] = stages
    return rec


def _multi_remaster_core(monkeypatch, ws, records: dict[str, dict], *, fail_name: str | None = None):
    """Fake Core serving multiple named Remasters beside Study SPE1."""
    monkeypatch.setattr(backend.shutil, 'which', lambda name, *a, **k: '/test/arsnt' if name == 'arsnt' else None)
    listed = [{'type': 'study', 'id': 'study-1', 'name': 'SPE1', 'root': 'x', 'status': 'active'}] + [
        {k: r[k] for k in ('type', 'id', 'name', 'root', 'status')} for r in records.values()
    ]

    def run(command, **kwargs):
        verb = command[3]
        if verb == 'contract':
            payload = core_contract(ws, REMASTER_CONTRACT)
        elif verb == 'projects':
            payload = {'projects': listed}
        elif verb == 'remaster':
            name = command[5]
            if name == fail_name:
                return subprocess.CompletedProcess(command, 2, stdout='', stderr=f'remaster {name}: Core refused')
            payload = records[name]
        elif verb == 'review':
            payload = {'decks': []}
        else:
            raise AssertionError(f'unexpected Core command: {command}')
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(payload), stderr='')

    monkeypatch.setattr(backend.subprocess, 'run', run)


def _open_window(qtbot, ws, monkeypatch, records: dict[str, dict], *, fail_name: str | None = None):
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()) or True)
    _multi_remaster_core(monkeypatch, ws, records, fail_name=fail_name)
    w = Studio(None)
    qtbot.addWidget(w)
    w.timer.stop()
    w.resize(1400, 900)
    w.connect_config(str(ws.config))
    w.show()
    return w, opened


def _write_remaster(ws, name: str, rec: dict) -> dict:
    root = ws.file_store / 'remaster' / name
    rec = json.loads(json.dumps(rec).replace(rec['root'], str(root)))
    rec['name'] = name
    rec['root'] = str(root)
    (root / 'reports').mkdir(parents=True, exist_ok=True)
    (root / 'raw' / f'{name}.deck-extract').mkdir(parents=True, exist_ok=True)
    (root / 'remaster.json').write_text(json.dumps(rec))
    (root / 'reports' / 'report.md').write_text(f'# Remaster {name}\n')
    return rec


def test_comparison_verdict_match_is_separate_from_stage_progress(qtbot, workspace, monkeypatch):
    base = spe1_remaster(workspace)
    rec = _with_comparison(base, detail={
        'passed': True,
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'init', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'dynamic', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
        ],
    })
    rec = _write_remaster(workspace, 'SPE1', rec)
    w, opened = _open_window(qtbot, workspace, monkeypatch, {'SPE1': rec})
    select(w, f"remaster:{rec['id']}")
    assert '6 of 6 stages done' in w.overview_progress.text()
    assert w.overview_verdict.isVisible()
    assert w.overview_verdict.property('verdict') == 'ok'
    assert '✓' in w.overview_verdict.text() and 'match (4 of 4 levels)' in w.overview_verdict.text()
    lines = overview(w)
    assert 'deck — ✓ match' in lines and 'dynamic — ✓ match' in lines
    assert 'View report' in lines
    w.open_target(('remaster-report',), w.overview_study)
    assert opened == [str(workspace.file_store / 'remaster' / 'SPE1' / 'reports' / 'report.md')]
    assert not w.board_fresh and not w.open_folder.isEnabled()


def test_comparison_verdict_mismatch_surfaces_diff_and_skipped_level(qtbot, workspace, monkeypatch):
    base = spe1_remaster(workspace)
    rec = _with_comparison(base, detail={
        'passed': False,
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'init', 'status': 'done', 'passed': False,
             'detail': {'failed': ['PRESSURE', 'SWAT', 'SGAS', 'RS']}},
            {'check': 'dynamic', 'status': 'skipped', 'passed': None,
             'reason': 'an earlier level differs, which explains any later difference'},
        ],
    })
    rec = _write_remaster(workspace, 'SPE1', rec)
    w, opened = _open_window(qtbot, workspace, monkeypatch, {'SPE1': rec})
    select(w, f"remaster:{rec['id']}")
    assert '6 of 6 stages done' in w.overview_progress.text()
    assert w.overview_verdict.isVisible()
    assert w.overview_verdict.property('verdict') == 'fail'
    assert '✕' in w.overview_verdict.text()
    assert 'differs (init)' in w.overview_verdict.text()
    assert '1 skipped (dynamic)' in w.overview_verdict.text()
    assert 'differs (init)' in w.summary.text()
    lines = overview(w)
    assert 'deck — ✓ match' in lines
    assert 'static — ✓ match' in lines
    assert any('init — ✕ differs' in line and 'PRESSURE, SWAT, SGAS, RS' in line for line in lines)
    assert 'dynamic — ⤼ skipped: an earlier level differs, which explains any later difference' in lines
    assert 'View report' in lines
    w.open_target(('remaster-report',), w.overview_study)
    assert opened == [str(workspace.file_store / 'remaster' / 'SPE1' / 'reports' / 'report.md')]
    assert 'do not copy, load or remove anything' in w.handover.toPlainText()
    # Graph compare stage details also show the verdict and per-level results
    g = rv.graph(rec)
    detail_text = '\n'.join(line.text for line in rv.details(rec, g, 'compare'))
    assert 'differs (init)' in detail_text and 'PRESSURE, SWAT, SGAS, RS' in detail_text


def test_comparison_verdict_partial_evidence_never_reports_match(qtbot, workspace, monkeypatch):
    """When Flow is missing, Core sets detail.passed=True across done checks; Studio must still report partial."""
    base = spe1_remaster(workspace)
    rec = _with_comparison(base, detail={
        'passed': True,
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'unavailable', 'passed': None, 'reason': 'Flow not found (flow)'},
            {'check': 'init', 'status': 'unavailable', 'passed': None, 'reason': 'Flow not found (flow)'},
            {'check': 'dynamic', 'status': 'unavailable', 'passed': None, 'reason': 'Flow not found (flow)'},
        ],
    })
    rec = _write_remaster(workspace, 'SPE1', rec)
    w, _opened = _open_window(qtbot, workspace, monkeypatch, {'SPE1': rec})
    select(w, f"remaster:{rec['id']}")
    assert w.overview_verdict.isVisible()
    assert w.overview_verdict.property('verdict') == 'warn'
    assert '⚠' in w.overview_verdict.text()
    assert 'partial (1 matched, 3 unavailable)' in w.overview_verdict.text()
    lines = overview(w)
    assert 'deck — ✓ match' in lines
    assert 'static — ⊘ unavailable: Flow not found (flow)' in lines
    assert 'init — ⊘ unavailable: Flow not found (flow)' in lines
    assert 'dynamic — ⊘ unavailable: Flow not found (flow)' in lines


def test_comparison_verdict_no_rebuild_states_not_verified(qtbot, workspace, monkeypatch):
    rec = spe1_remaster(workspace)
    w, _opened = _open_window(qtbot, workspace, monkeypatch, {'SPE1': rec})
    select(w, f"remaster:{rec['id']}")
    assert w.overview_verdict.isVisible()
    assert w.overview_verdict.property('verdict') == 'warn'
    assert '⤼' in w.overview_verdict.text() and 'not run (no --rebuild)' in w.overview_verdict.text()
    lines = overview(w)
    assert any('Not verified' in line and '--rebuild' in line for line in lines)


@pytest.mark.parametrize('drop_compare, detail', [
    (False, {}),
    (False, {'passed': True}),
    (True, {}),
])
def test_comparison_verdict_older_record_never_infers_match(qtbot, workspace, monkeypatch, drop_compare, detail):
    base = spe1_remaster(workspace)
    rec = _with_comparison(base, detail=detail, drop_compare=drop_compare)
    rec.pop('rebuild', None)
    rec = _write_remaster(workspace, 'SPE1', rec)
    w, _opened = _open_window(qtbot, workspace, monkeypatch, {'SPE1': rec})
    select(w, f"remaster:{rec['id']}")
    assert w.overview_verdict.isVisible()
    assert w.overview_verdict.property('verdict') == 'warn'
    assert 'unverified' in w.overview_verdict.text()
    assert 'match' not in w.overview_verdict.text().lower()
    assert any('Not verified' in line for line in overview(w))


def test_switching_projects_clears_previous_comparison_verdict(qtbot, workspace, monkeypatch):
    base = spe1_remaster(workspace)
    mismatch = _with_comparison(base, detail={
        'passed': False,
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'init', 'status': 'done', 'passed': False, 'detail': {'failed': ['PRESSURE']}},
            {'check': 'dynamic', 'status': 'skipped', 'passed': None, 'reason': 'earlier level differs'},
        ],
    })
    mismatch['id'] = 'rm-mismatch0001'
    mismatch = _write_remaster(workspace, 'SPE1', mismatch)

    matched = _with_comparison(base, detail={
        'passed': True,
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'init', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'dynamic', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
        ],
    })
    matched['id'] = 'rm-matched00002'
    matched = _write_remaster(workspace, 'SPE9', matched)

    broken = _with_comparison(base, rebuild=False, compare_status='skipped', compare_reason='rebuild did not finish')
    broken['id'] = 'rm-broken000003'
    broken = _write_remaster(workspace, 'NORNE', broken)

    w, _opened = _open_window(qtbot, workspace, monkeypatch,
                              {'SPE1': mismatch, 'SPE9': matched, 'NORNE': broken}, fail_name='NORNE')

    # 1. Start on mismatching Remaster SPE1
    select(w, f"remaster:{mismatch['id']}")
    assert w.overview_verdict.isVisible() and 'differs (init)' in w.overview_verdict.text()

    # 2. Switch to same-named Study SPE1: verdict badge clears and hides
    select(w, 1)
    assert not w.overview_verdict.isVisible() and w.overview_verdict.text() == ''
    assert w.current['study']['name'] == 'SPE1' and w.remaster is None

    # 3. Switch back to mismatching Remaster SPE1, then to matching Remaster SPE9: verdict updates cleanly
    select(w, f"remaster:{mismatch['id']}")
    assert 'differs (init)' in w.overview_verdict.text()
    select(w, f"remaster:{matched['id']}")
    assert w.overview_verdict.isVisible() and w.overview_verdict.property('verdict') == 'ok'
    assert 'match (4 of 4 levels)' in w.overview_verdict.text()
    assert 'differs' not in w.overview_verdict.text()

    # 4. Switch to Remaster NORNE whose Core read fails: previous verdict is cleared, never lingers
    select(w, f"remaster:{broken['id']}")
    assert not w.overview_verdict.isVisible() and w.overview_verdict.text() == ''
    assert not w.remaster_fresh and 'Remaster NORNE not read' in w.statusBar().currentMessage()


def test_core_393_top_level_comparison_block_is_read():
    """Core #393 adds a top-level `comparison` block (`match`, `differs`, `incomplete`, `not_run`, `not_recorded`)."""
    base = json.loads((FIXTURES / 'remaster-status-spe1.json').read_text().replace('{root}', '/ws/SPE1'))

    # 1. Core #393 (2e07f9f) match with init time-zero records (`days`, `step`, `from`, `because`) and dynamic counts
    matched = _with_comparison(base, detail={})
    matched['comparison'] = {
        'verdict': 'match',
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'init', 'status': 'done', 'passed': True,
             'detail': {'failed': [], 'records': {
                 'original': {'step': 0, 'days': 0.0},
                 'rebuilt': {'step': 0, 'days': 0.0},
                 'from': 'time-zero runs of both decks',
                 'because': "no state at time zero to compare: the original run's restart file begins at report step 1 (day 31)",
             }}},
            {'check': 'dynamic', 'status': 'done', 'passed': True,
             'detail': {'failed': [], 'vectors_compared': 12, 'times_compared': 31}},
        ],
    }
    v = rv.comparison_verdict(matched)
    assert v.kind == 'match' and v.tone == 'ok' and '4 of 4 levels' in v.badge
    level_lines = [line.text for line in v.levels]
    assert 'init — ✓ match (day 0.0 vs 0.0; time-zero runs of both decks)' in level_lines
    assert 'dynamic — ✓ match (12 vectors across 31 times)' in level_lines
    assert 'init — ✓ match (day 0.0 vs 0.0; time-zero runs of both decks)' in [
        line.text for line in rv.overview_lines(matched)
    ]
    assert 'init — ✓ match (day 0.0 vs 0.0; time-zero runs of both decks)' in [
        line.text for line in rv.details(matched, rv.graph(matched), 'compare')
    ]

    # 2. Core #393 not_recorded for an older record
    old = _with_comparison(base, detail={})
    old['comparison'] = {
        'verdict': 'not_recorded', 'checks': [],
        'reason': 'This Remaster was run before ARSNT recorded a comparison verdict: run it again with --rebuild.',
    }
    v_old = rv.comparison_verdict(old)
    assert v_old.kind == 'unverified' and v_old.tone == 'warn' and 'not recorded' in v_old.badge
    assert 'before ARSNT recorded a comparison verdict' in v_old.summary

    # 3. Core #393 incomplete (init unavailable, dynamic skipped)
    inc = _with_comparison(base, detail={})
    inc['comparison'] = {
        'verdict': 'incomplete',
        'checks': [
            {'check': 'deck', 'status': 'done', 'passed': True, 'detail': []},
            {'check': 'static', 'status': 'done', 'passed': True, 'detail': {'failed': []}},
            {'check': 'init', 'status': 'unavailable', 'passed': None, 'reason': 'no day-0 restart record'},
            {'check': 'dynamic', 'status': 'skipped', 'passed': None, 'reason': 'earlier level unavailable'},
        ],
    }
    v_inc = rv.comparison_verdict(inc)
    assert v_inc.kind == 'partial' and v_inc.tone == 'warn'
    assert '2 matched, 1 unavailable, 1 skipped' in v_inc.badge


def test_init_record_days_preserves_zero_legacy_day_and_missing_times():
    """#83: plural `days` (including 0/0.0) and legacy `day` both render; missing/None times are never invented."""
    base = json.loads((FIXTURES / 'remaster-status-spe1.json').read_text().replace('{root}', '/ws/SPE1'))

    def _init_line(records: dict) -> str:
        rec = _with_comparison(base, detail={})
        rec['comparison'] = {
            'verdict': 'match',
            'checks': [{'check': 'init', 'status': 'done', 'passed': True,
                        'detail': {'failed': [], 'records': records}}],
        }
        return rv.comparison_verdict(rec).levels[0].text

    # Core's canonical plural `days` with integer 0 and direct runs provenance
    assert _init_line({'original': {'step': 0, 'days': 0}, 'rebuilt': {'step': 0, 'days': 0},
                       'from': 'the runs'}) == 'init — ✓ match (day 0 vs 0)'
    # Legacy singular `day` with 0.0
    assert _init_line({'original': {'step': 0, 'day': 0.0}, 'rebuilt': {'step': 0, 'day': 0.0},
                       'from': 'time-zero runs of both decks'}) == \
        'init — ✓ match (day 0.0 vs 0.0; time-zero runs of both decks)'
    # Missing or None days: never invent a time, still preserve provenance
    assert _init_line({'original': {'step': 0, 'days': None}, 'rebuilt': {'step': 0, 'days': 0.0},
                       'from': 'time-zero runs of both decks'}) == \
        'init — ✓ match (time-zero runs of both decks)'
    assert _init_line({'original': {'step': 0}, 'rebuilt': {'step': 0}, 'from': 'the runs'}) == 'init — ✓ match'
