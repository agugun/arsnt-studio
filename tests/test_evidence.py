"""Ask an AI client about selected engineering evidence (#33)."""
import json
import sqlite3
import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

import arsnt_studio.app as app_mod
from arsnt_studio import evidence as ev
from arsnt_studio.ai_dispatch import AIClientInfo, TmuxPaneMatch
from arsnt_studio.app import Studio
from arsnt_studio.artifacts import Artifact

SNAP = {'study': {'id': 1, 'name': 'SPE1'},
        'tasks': [{'task': 'geo', 'status': 'ready', 'depends_on': 'data', 'note': None,
                   'result_json': '{"version_id": 5}'}],
        'reviews': {'feedback': [{'id': 12, 'model_kind': 'geo', 'model_name': 'SPE1_Geo', 'version_id': 5,
                                  'severity': 'change', 'item': 'PORO', 'comment': 'Too high in layer 3',
                                  'status': 'open'}],
                    'model_versions': [{'kind': 'geo', 'version_id': 5, 'status': 'qc_ready'}]},
        'artifacts': [Artifact('Run summary', 'Run #3 · Deck #2 (stored)', '/s/runs/r3/CASE.SMSPEC', False, 'ab')]}
PINNED_POINT = {'kind': 'geo', 'model_name': 'SPE1_Geo', 'version': 2, 'status': 'qc_ready', 'version_id': 5,
                'label': 'PORO = 0.31 (fraction) at layer 3', 'anchor': {'layer': 3}, 'figure': 'Porosity by layer',
                'source': 'ARSNT review workbench (Core locate)'}
PINNED_FINDING = {**{k: PINNED_POINT[k] for k in ('kind', 'model_name', 'version', 'status', 'version_id')},
                  'finding': {'area': 'Grid', 'check': 'Porosity range', 'status': 'warn', 'detail': 'max 0.31'}}


def items():
    return [ev.from_task(SNAP, SNAP['tasks'][0]), ev.from_feedback(SNAP, SNAP['reviews']['feedback'][0]),
            ev.from_workbench(SNAP, PINNED_POINT), ev.from_workbench(SNAP, PINNED_FINDING),
            ev.from_artifact(SNAP, SNAP['artifacts'][0])]


def test_each_source_carries_study_ids_and_its_facts():
    task, fb, point, finding, art = items()
    assert task.label == 'Task geo (ready)' and task.facts['recorded_result'] == {'version_id': 5}
    assert fb.facts['comment'] == 'Too high in layer 3' and fb.version_id == 5
    assert point.kind == 'plot_point' and point.facts['point'] == 'PORO = 0.31 (fraction) at layer 3'
    assert point.facts['figure'] == 'Porosity by layer' and point.facts['model'] == 'geo SPE1_Geo v2'
    assert finding.kind == 'qc_finding' and finding.facts['finding']['detail'] == 'max 0.31'
    assert art.facts['sha256'] == 'ab' and art.facts['source'] == 'ARSNT artifact catalog'
    assert {i.study for i in items()} == {'SPE1'}
    assert all(i.facts['source'] for i in items())


def test_the_prompt_is_the_request_the_guard_and_the_evidence():
    text = ev.compose('propose', 'Why so high?', items(), workspace='/ws', stamp='10:00')
    assert text.startswith(ev.REQUEST_TYPES['propose'][1])
    assert 'Do not apply any change' in text and ev.GUARD in text
    assert 'ARSNT workspace: /ws' in text and 'Study: SPE1' in text and 'Why so high?' in text
    assert '[5] Run summary · Run #3 · Deck #2 (stored)' in text and '"comment": "Too high in layer 3"' in text
    assert 'Question from the engineer' not in ev.compose('explain', ' ', items()[:1], workspace='/ws', stamp='')
    for request, attached, why in (('act', items(), 'Unknown request type'), ('explain', [], 'at least one'),
                                   ('explain', [items()[0], ev.from_task({'study': {'id': 2, 'name': 'SPE9'}},
                                                                         SNAP['tasks'][0])], 'one study')):
        with pytest.raises(ValueError, match=why):
            ev.compose(request, '', attached, workspace='/ws', stamp='')


def test_recheck_says_what_moved_on():
    task, fb, point, finding, art = items()
    assert [ev.recheck(i, SNAP) for i in items()] == [None] * 5
    moved = json.loads(json.dumps(SNAP, default=str))
    moved['tasks'][0]['status'] = 'done'
    moved['reviews']['feedback'][0]['status'] = 'addressed'
    moved['reviews']['model_versions'][0]['status'] = 'approved'
    moved['artifacts'] = [Artifact('Run summary', 'Run #3 · Deck #2 (stored)', '/s/runs/r3/CASE.SMSPEC', False, 'cd')]
    assert ev.recheck(task, moved) == 'task geo is now done (was ready)'
    assert ev.recheck(fb, moved) == 'feedback #12 is now addressed (was open)'
    assert ev.recheck(point, moved) == 'geo version ID 5 is now approved (was qc_ready)'
    assert ev.recheck(art, moved) == 'Run summary Run #3 · Deck #2 (stored) changed'
    moved['artifacts'] = []
    assert 'no longer in the catalog' in ev.recheck(art, moved)
    assert 'belongs to study SPE1, not SPE9' in ev.recheck(task, {**SNAP, 'study': {'id': 2, 'name': 'SPE9'}})


@pytest.fixture
def studio(qtbot, collaboration_workspace, monkeypatch):
    client = AIClientInfo('codex', 'Codex CLI', sys.executable, True, False)
    monkeypatch.setattr(app_mod, 'detect_clients', lambda _ws=None: [client])
    monkeypatch.setattr(app_mod, 'terminal_state', lambda _ws, key: f'running in a terminal (arsnt-{key}, attached)')
    sent, asked = [], []
    monkeypatch.setattr(app_mod, 'find_existing_tmux_pane',
                        lambda ws, key: TmuxPaneMatch('%1', f'arsnt-{key}', True, key, str(ws)))
    monkeypatch.setattr(app_mod, 'send_prompt_to_tmux_pane', lambda match, prompt: sent.append(prompt))
    answer = {'value': QMessageBox.Yes}
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: asked.append(a[2]) or answer['value'])
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append(text))
    with sqlite3.connect(collaboration_workspace.database) as con:
        folder = collaboration_workspace.file_store / 'studies' / 'SPE9'
        folder.mkdir(parents=True)
        con.execute('INSERT INTO studies VALUES(2,?,?,?,?,?)', ('SPE9', 'active', str(folder), 'Test', '{}'))
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(collaboration_workspace.config))
    window.show()
    window.selector.setCurrentIndex(window.selector.findData(1))
    window.refresh()
    window.evidence_dock.setVisible(True)
    window.tabs.setCurrentWidget(window.workflow_page)
    window.workflow.selectRow(0)
    return type('S', (), {'w': window, 'sent': sent, 'asked': asked, 'warnings': warnings, 'answer': answer,
                          'db': collaboration_workspace.database})


def test_the_preview_is_exactly_what_is_sent_after_confirmation(qtbot, studio):
    w = studio.w
    assert 'Sign-in: not checked' in w.evidence_status.text()
    assert 'Mode: Reuse terminal' in w.evidence_status.text() and 'arsnt-codex, attached' in w.evidence_status.text()
    assert 'Current task: data (ready)' in w.evidence_status.text()
    assert not w.evidence_send_btn.isEnabled() and 'Attach' in w.evidence_hint.text()
    w.add_task_evidence()
    assert w.evidence_list.count() == 1 and w.evidence_list.item(0).checkState() == Qt.Checked
    assert not w.evidence_send_btn.isEnabled() and 'build the preview' in w.evidence_hint.text()
    w.evidence_question.setText('What is data waiting on?')
    w.build_evidence_preview()
    assert w.evidence_send_btn.isEnabled()
    edited = w.evidence_preview.toPlainText() + '\nAlso list the inbox files.\n'
    w.evidence_preview.setPlainText(edited)
    w.evidence_question.setText('Something else')              # inputs changed after the preview: no send
    assert not w.evidence_send_btn.isEnabled()
    w.evidence_question.setText('What is data waiting on?')
    assert w.evidence_send_btn.isEnabled()
    studio.answer['value'] = QMessageBox.No                       # cancelled: nothing sent
    w.send_evidence()
    assert studio.sent == [] and 'cancelled' in w.info_view.toPlainText()
    studio.answer['value'] = QMessageBox.Yes
    w.send_evidence()
    assert studio.sent == [edited]                                # what the preview showed, edits included
    assert 'Send exactly the preview' in studio.asked[-1]
    assert 'evidence: Task data (ready)' in w.ai_console_view.toPlainText()


def test_evidence_that_moved_on_is_not_sent(qtbot, studio):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()
    with sqlite3.connect(studio.db) as con:
        con.execute("UPDATE study_tasks SET status='done' WHERE id=2")
    w.send_evidence()
    assert studio.sent == []
    assert 'task data is now done (was ready)' in studio.warnings[-1]
    assert 'STALE: task data is now done' in w.evidence_list.item(0).text()
    assert not w.evidence_send_btn.isEnabled()


def test_switching_study_or_workspace_invalidates_the_evidence(qtbot, studio, workspace):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()
    w.selector.setCurrentIndex(w.selector.findData(2))
    w.refresh()
    assert 'STALE: it belongs to study SPE1, not SPE9' in w.evidence_list.item(0).text()
    assert not w.evidence_send_btn.isEnabled()
    w.connect_config(str(workspace.config))                     # another workspace: nothing carries over
    assert w.evidence_list.count() == 0 and w.evidence_preview.toPlainText() == ''


def test_unavailable_client_and_stale_board_block_send(qtbot, studio, monkeypatch):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()
    w.mark_stale('test')
    assert not w.evidence_send_btn.isEnabled() and 'stale' in w.evidence_hint.text()
    w.refresh()
    monkeypatch.setattr(app_mod, 'detect_clients', lambda _ws=None: [])
    w._refresh_ai_clients(None)
    assert not w.evidence_send_btn.isEnabled() and 'No local AI client' in w.evidence_hint.text()
    assert 'Client: none' in w.evidence_status.text()


def test_console_transport_links_the_reply_and_refreshes(qtbot, studio, monkeypatch):
    w = studio.w
    monkeypatch.setattr(app_mod, 'build_headless_command',
                        lambda key, exe, prompt, *, continue_session=False:
                        (sys.executable, ['-c', f'print("REPLY to " + {prompt[:7]!r})']))
    w.ai_mode_combo.setCurrentIndex(w.ai_mode_combo.findData('console'))
    w.add_task_evidence()
    w.evidence_request.setCurrentIndex(w.evidence_request.findData('investigate'))
    w.build_evidence_preview()
    assert w.evidence_preview.toPlainText().startswith('Investigate the evidence below')
    w.send_evidence()
    assert len(studio.asked) == 1                                # one confirmation, not two
    qtbot.waitUntil(lambda: w.ai_process is None, timeout=5000)
    console = w.ai_console_view.toPlainText()
    assert 'Codex CLI · evidence: Task data (ready)' in console and 'REPLY to Investi' in console
    assert '[done — refreshing study board]' in console


def test_pinned_workbench_evidence(qtbot, studio):
    w = studio.w
    w.add_pinned_evidence()
    assert w.evidence_list.count() == 0                           # nothing pinned
    wb = w.workbench_page
    wb._meta, wb._version_id = {'kind': 'fluid', 'model_name': 'SPE1_Oil', 'version': 2, 'status': 'qc_ready'}, 102
    wb._pinned = {'label': 'Bo = 1.2 rm3/sm3 at 200 bar', 'anchor': {'p': 200}, 'figure': 'Bo',
                  'source': 'ARSNT review workbench (Core locate)'}
    w.add_pinned_evidence()
    assert w.evidence_list.item(0).text() == \
        'Plot point · Bo = 1.2 rm3/sm3 at 200 bar (fluid SPE1_Oil v2, version ID 102)'


# ---------------------------------------------------------------- after Codex's review of #45 (#59)

def test_a_client_with_the_reviewer_server_gets_nothing_and_is_not_started(qtbot, studio, own_home, monkeypatch):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()
    assert w.evidence_send_btn.isEnabled()
    config = own_home / '.codex' / 'config.toml'
    config.parent.mkdir()
    config.write_text('[mcp_servers.opm-reviewer]\ncommand = "arsnt-data"\nargs = ["--profile", "reviewer"]\n')
    w.update_evidence_controls()
    assert not w.evidence_send_btn.isEnabled() and str(config) in w.evidence_hint.text()
    w.send_evidence()
    assert studio.sent == [] and str(config) in studio.warnings[-1]
    for mode in ('terminal', 'console'):                         # the plain prompt sends too
        w.ai_mode_combo.setCurrentIndex(w.ai_mode_combo.findData(mode))
        w.send_prompt_to_ai('hello', label='test', confirmed=True)
        assert studio.sent == [] and w.ai_process is None and str(config) in studio.warnings[-1]
    started = []
    monkeypatch.setattr(app_mod, 'start_detached', lambda *a: started.append(a) or True)
    w._show_sign_in('codex')
    w.open_client_for_sign_in()                                  # nor a terminal to sign in
    assert started == [] and str(config) in studio.warnings[-1]


def test_evidence_that_moves_on_while_the_question_is_open_is_not_sent(qtbot, studio, monkeypatch):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()

    def answer_later(*a):
        studio.asked.append(a[2])
        with sqlite3.connect(studio.db) as con:          # Core completes the task while the engineer decides
            con.execute("UPDATE study_tasks SET status='done' WHERE id=2")
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, 'question', answer_later)
    w.send_evidence()
    assert len(studio.asked) == 1 and studio.sent == []
    assert 'task data is now done (was ready)' in studio.warnings[-1]


def test_a_preview_marked_stale_by_the_timer_during_the_question_is_not_sent(qtbot, studio, monkeypatch):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()

    def answer_later(*a):
        w.evidence_stale[w.evidence_items[0].key] = 'task data is now done (was ready)'
        w._show_evidence_list()                          # what the refresh timer does meanwhile
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox, 'question', answer_later)
    w.send_evidence()
    assert studio.sent == [] and 'Nothing was sent' in studio.warnings[-1]


def test_recheck_sees_a_new_note_a_new_qc_report_and_a_stale_artifact():
    snap = json.loads(json.dumps(SNAP, default=str))
    snap['artifacts'] = SNAP['artifacts']
    snap['reviews']['model_versions'][0].update(qc_report_file_id=40, qc_report_sha256='aa')
    task, fb, point, finding = (ev.from_task(snap, snap['tasks'][0]),
                                ev.from_feedback(snap, snap['reviews']['feedback'][0]),
                                ev.from_workbench(snap, PINNED_POINT), ev.from_workbench(snap, PINNED_FINDING))
    assert [ev.recheck(i, snap) for i in (task, fb, point, finding)] == [None] * 4
    snap['tasks'][0]['note'] = 'waiting on the lab'
    assert ev.recheck(task, snap) == "task geo's note changed"
    snap['reviews']['model_versions'][0].update(qc_report_file_id=41, qc_report_sha256='bb')   # resubmitted
    for item in (fb, point, finding):
        assert ev.recheck(item, snap) == 'geo version ID 5 has another QC report now'
    stale = Artifact('Deck', 'Deck #2 · SPE1 (validated)', '/s/decks/SPE1.DATA', True, 'ab')
    item = ev.from_artifact({**snap, 'artifacts': [stale]}, stale)
    assert 'stale reference: its task is being redone' in ev.recheck(item, {**snap, 'artifacts': [stale]})


def test_recheck_reads_the_real_qc_report_ids(qtbot, studio):
    """The review snapshot carries each version's report ID and hash, from Core's files table."""
    versions = studio.w.reader.snapshot(1, include_reviews=True)['reviews']['model_versions']
    fluid = next(v for v in versions if v['version_id'] == 101)
    assert fluid['qc_report_file_id'] == 1 and len(fluid['qc_report_sha256']) == 64


def test_switching_workspace_clears_the_question(qtbot, studio, workspace):
    w = studio.w
    w.evidence_question.setText('Why is case A water cut so high?')
    w.connect_config(str(workspace.config))
    assert w.evidence_question.text() == ''


def test_a_plot_pin_keeps_cores_values(qtbot, studio):
    wb = studio.w.workbench_page
    values = {'cell': [3, 4, 2], 'PORO': 0.31, 'PERMX': 120.0}
    wb._client = type('C', (), {'locate': lambda self, spec, role, point:
                                {'anchor': {'cell': [3, 4, 2]}, 'label': 'cell (3,4,2)', 'describe': values}})()
    wb._current_spec = {'view': 'map'}
    wb._meta, wb._version_id = {'kind': 'geo', 'model_name': 'SPE1_Geo', 'version': 1, 'status': 'approved'}, 201
    wb._on_canvas_clicked('main', {'x': 1, 'y': 2})              # through the click handler, as a real pin
    item = ev.from_workbench(studio.w.current, wb.pinned_evidence())
    assert item.facts['point'] == 'cell (3,4,2)' and item.facts['values'] == values
    assert '"PERMX": 120.0' in ev.compose('explain', '', [item], workspace='/ws', stamp='')


def test_the_prompt_names_the_config(qtbot, studio, workspace):
    w = studio.w
    w.add_task_evidence()
    w.build_evidence_preview()
    assert f'ARSNT config: {w.connection.config}' in w.evidence_preview.toPlainText()


def test_the_exact_preview_reaches_the_console_client(qtbot, studio, tmp_path):
    """No stand-in builder: the real command line, run, and what the client got compared with the preview."""
    w = studio.w
    got = tmp_path / 'argv.json'
    w.ai_mode_combo.setCurrentIndex(w.ai_mode_combo.findData('console'))
    w.add_task_evidence()
    w.evidence_question.setText('  What is data waiting on?  ')
    w.build_evidence_preview()
    preview = w.evidence_preview.toPlainText()
    # Codex's command is `codex exec <prompt>`; with Python as the client, `exec` is a script in the workspace
    w.connection.working_dir.joinpath('exec').write_text(
        f'import json, sys\nopen({str(got)!r}, "w").write(json.dumps(sys.argv[1:]))\n')
    w.send_evidence()
    qtbot.waitUntil(lambda: w.ai_process is None, timeout=5000)
    assert json.loads(got.read_text()) == [preview]


def test_the_exact_preview_is_what_the_transports_get():
    from arsnt_studio import ai_dispatch as ad
    text = ev.compose('explain', 'Why?', items(), workspace='/ws', stamp='10:00', config='/ws/arsnt.toml')
    assert not text.endswith('\n')
    for key in ('claude', 'antigravity', 'codex'):
        _exe, args = ad.build_headless_command(key, 'x', text)
        assert args[-1] == text
        assert ad.build_interactive_command(key, 'x', text)[-1] == text
    for blank in ('', '  \n'):
        with pytest.raises(ValueError, match='empty'):
            ad.build_headless_command('codex', 'x', blank)
