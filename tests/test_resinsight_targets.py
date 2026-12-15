"""Open the selected grid, initialization or run in ResInsight (#30): only the study's own records, by ID, checked
again just before the launch; process start reported apart from what Studio can confirm afterwards."""
import json
import sqlite3
import subprocess
import sys

import pytest
from PySide6.QtWidgets import QMessageBox

import arsnt_studio.app as app_mod
from arsnt_studio.app import Studio
from arsnt_studio.backend import StudyReader, parse_resinsight_launch, viewer_recovery


@pytest.fixture
def two_studies(collaboration_workspace):
    """SPE1 (study 1): deck 7 with finished run 1, geo version 201. SPE9 (study 2): deck 8 with run 2, geo version
    202, and an unfinished run 3. The IDs interleave, so a stale or wrong ID would name the other study's record."""
    with sqlite3.connect(collaboration_workspace.database) as con:
        folder = collaboration_workspace.file_store / 'studies' / 'SPE9'
        folder.mkdir(parents=True)
        spec = {'models': {'geo': 'SPE9_Geo'}, 'deck': 'unrelated deck'}
        con.execute('INSERT INTO studies VALUES(2,?,?,?,?,?)', ('SPE9', 'active', str(folder), 'Test',
                                                                  json.dumps(spec)))
        con.executescript("""
        INSERT INTO study_tasks VALUES (6,2,'run','done','',NULL,'{"run_id":2}'),
                                       (7,1,'geo','done','',NULL,'{"version_id":201}');
        INSERT INTO geo_models VALUES (1,'SPE1_Geo'),(2,'SPE9_Geo');
        INSERT INTO geo_model_versions(id, geo_model_id, version, status, qc_report_file_id) VALUES (201,1,1,'approved',NULL),(202,2,1,'approved',NULL);
        INSERT INTO runs VALUES (3,8,'running','/nowhere',NULL,NULL);
        """)
    return collaboration_workspace


def test_targets_are_the_studys_own(two_studies):
    reader = StudyReader(two_studies)
    assert reader.viewer_target(1, 'run', 1) == 'run #1 of deck linked deck, study SPE1'
    assert reader.viewer_target(1, 'deck', 7) == 'initial state of deck #7 (linked deck), study SPE1'
    assert reader.viewer_target(1, 'geo', 201) == 'static grid of geo version #201 (SPE1_Geo v1), study SPE1'
    assert reader.viewer_target(2, 'run', 2) == 'run #2 of deck unrelated deck, study SPE9'
    assert reader.viewer_target(2, 'geo', 202).startswith('static grid of geo version #202')
    for study, kind, target, why in (
            (1, 'run', 2, 'Run #2 is not a run of study SPE1'),
            (2, 'run', 1, 'Run #1 is not a run of study SPE9'),
            (1, 'deck', 8, 'Deck #8 is not a deck of study SPE1'),
            (2, 'deck', 7, 'Deck #7 is not a deck of study SPE9'),
            (1, 'geo', 202, 'Geo version #202 is not a geo model of study SPE1'),
            (2, 'geo', 201, 'Geo version #201 is not a geo model of study SPE9'),
            (2, 'run', 3, 'Run #3 is running, not finished'),
            (1, 'run', 99, 'Run #99 is not a run of study SPE1'),
            (3, 'run', 1, 'The study no longer exists'),
            (1, 'case', 1, 'Unsupported ResInsight target')):
        with pytest.raises(ValueError, match=why):
            reader.viewer_target(study, kind, target)


@pytest.mark.parametrize('stdout, code, ok, recovery', [
    ('{"ok": false, "spoken_summary": "ResInsight not found (not on PATH): install it."}', 2, False, 'Install'),
    ('{"ok": false, "command": ["ri"], "spoken_summary": "No display: ResInsight needs a desktop session."}', 2,
     False, 'desktop session'),
    ('{"ok": false, "spoken_summary": "Nothing to open: run 3 is running, not finished."}', 2, False, 'Wait'),
    ('{"ok": false, "spoken_summary": "Nothing to open: deck 5: no grid."}', 2, False, 'no grid file'),
    ('Traceback ...', 1, False, 'Refresh'),
])
def test_refusals_come_with_a_next_step(stdout, code, ok, recovery):
    launch = parse_resinsight_launch(stdout, code)
    assert launch.ok is ok and launch.pid is None
    assert recovery in viewer_recovery(launch.message)


def test_a_launch_reports_the_process_and_the_case():
    out = json.dumps({'ok': True, 'pid': 42, 'command': ['/opt/ri', '--case', '/r/CASE.EGRID'],
                      'case': '/r/CASE.EGRID', 'log': '/r/resinsight.log', 'spoken_summary': 'Opening run 1'})
    launch = parse_resinsight_launch(out, 0)
    assert (launch.ok, launch.pid, launch.case, launch.log, launch.windows) == \
        (True, 42, '/r/CASE.EGRID', '/r/resinsight.log', False)
    exe = json.loads(out) | {'command': ['/mnt/c/RI/ResInsight.exe', '--case', 'C:\\r\\CASE.EGRID']}
    assert parse_resinsight_launch(json.dumps(exe), 0).windows is True
    assert parse_resinsight_launch(out, 2).ok is False          # ok in the JSON, but Core exited 2


@pytest.fixture
def studio(qtbot, two_studies, monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod, 'VIEWER_CHECK_MS', 200)
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append((title, text)))
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(two_studies.config))
    window.show()
    window.selector.setCurrentIndex(window.selector.findData(1))
    window.refresh()
    calls, children = [], []
    log = tmp_path / 'resinsight.log'
    log.write_text('line 1\nERROR: cannot open display\n')

    def fake_core(pid_of):
        def command(**kw):
            calls.append({k: v for k, v in kw.items() if v is not None})
            pid = pid_of()
            reply = {'ok': True, 'pid': pid, 'command': ['/opt/ri', '--case', '/r/CASE.EGRID'],
                     'case': '/r/CASE.EGRID', 'log': str(log), 'spoken_summary': 'Opening it in ResInsight'}
            return sys.executable, ['-c', f'print({json.dumps(json.dumps(reply))})']
        return command

    def running():
        p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        children.append(p)
        return p.pid

    def exited():
        p = subprocess.Popen([sys.executable, '-c', 'pass'])
        p.wait()
        return p.pid
    yield type('S', (), {'window': window, 'warnings': warnings, 'calls': calls, 'fake_core': staticmethod(fake_core),
                         'running': staticmethod(running), 'exited': staticmethod(exited)})
    for p in children:
        p.kill()
        p.wait()


def info(window):
    return window.info_view.toPlainText()


def test_actions_name_their_targets_and_open_them_by_id(qtbot, studio):
    w = studio.window
    assert w.resinsight_run_action.text() == 'Run Results — run #1'
    assert w.resinsight_geo_action.text() == 'Geo Static View — geo version #201'
    assert w.resinsight_init_action.text().startswith('Initial State — deck #')
    studio_reader = w.reader
    qtbot_wait = lambda: qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
    original = studio_reader.resinsight_command
    studio_reader.resinsight_command = studio.fake_core(studio.running)
    tab, row = w.tabs.currentWidget(), w.workflow.currentRow()
    for action, expected in ((w.resinsight_run_action, {'run_id': 1}),
                             (w.resinsight_geo_action, {'geo_version_id': 201})):
        action.trigger()
        qtbot_wait()
        assert studio.calls[-1] == expected         # by ID: never --study, so Core can't pick another run
    assert 'ResInsight started (process' in info(w) and 'run #1 of deck linked deck, study SPE1' in info(w)
    qtbot.waitUntil(lambda: info(w).count('ResInsight is running (process') == 2, timeout=3000)   # both checks
    assert 'Studio cannot see its window' in info(w)
    assert (w.tabs.currentWidget(), w.workflow.currentRow()) == (tab, row)      # navigation untouched
    assert not studio.warnings
    studio_reader.resinsight_command = original


def test_a_viewer_that_exits_right_away_is_reported_with_its_log(qtbot, studio):
    w = studio.window
    w.reader.resinsight_command = studio.fake_core(studio.exited)
    w.resinsight_run_action.trigger()
    qtbot.waitUntil(lambda: bool(studio.warnings), timeout=3000)
    title, text = studio.warnings[-1]
    assert title == 'ResInsight exited' and 'exited within 0.2 s of starting for run #1' in text
    assert 'ERROR: cannot open display' in text


def test_another_studys_record_or_a_switched_study_opens_nothing(qtbot, studio):
    w = studio.window
    w.reader.resinsight_command = studio.fake_core(studio.running)
    w.open_in_resinsight(run_id=2)                 # SPE9's run, while SPE1 is shown
    assert studio.calls == [] and 'Run #2 is not a run of study SPE1' in studio.warnings[-1][1]
    w.open_in_resinsight(geo_version_id=202)
    assert studio.calls == [] and 'not a geo model of study SPE1' in studio.warnings[-1][1]
    # the selector moved to SPE9 but the board still shows SPE1: nothing opens, the board goes stale
    w.selector.blockSignals(True)
    w.selector.setCurrentIndex(w.selector.findData(2))
    w.selector.blockSignals(False)
    w.open_in_resinsight(run_id=1)
    assert studio.calls == [] and 'The selected study changed' in studio.warnings[-1][1]
    assert not w.board_fresh
    # after the refresh, SPE9's own run opens, and SPE1's doesn't
    w.refresh()
    assert w.resinsight_run_action.text() == 'Run Results — run #2'
    w.open_in_resinsight(run_id=1)
    assert studio.calls == []
    w.resinsight_run_action.trigger()
    qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
    assert studio.calls == [{'run_id': 2}]


def test_core_refusals_show_the_recovery(qtbot, studio):
    w = studio.window
    for summary, step in (('Nothing to open: deck 7: the initialisation run failed.', 'no grid file'),
                          ('ResInsight not found (not on PATH): install it in /opt/ResInsight.', 'resinsight_bin')):
        reply = json.dumps({'ok': False, 'spoken_summary': summary})
        w.reader.resinsight_command = lambda **kw: (sys.executable, ['-c', f'print({reply!r}); raise SystemExit(2)'])
        w.resinsight_init_action.trigger()
        qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
        title, text = studio.warnings[-1]
        assert title == 'ResInsight not opened' and summary in text and step in text


# ---------------------------------------------------------------- after Codex's review of #44 (#58)

def record(workspace, sql, *args):
    with sqlite3.connect(workspace.database) as con:
        con.execute(sql, args)


def test_the_board_refuses_a_run_core_has_since_replaced(qtbot, studio, two_studies):
    """The board shows run #1 as SPE1's run; Core then records run #4. "The study's run" opens nothing, while run #1
    stays openable as a listed record."""
    w = studio.window
    w.reader.resinsight_command = studio.fake_core(studio.running)
    run_dir = two_studies.file_store / 'runs' / 'run4'
    run_dir.mkdir(parents=True)
    record(two_studies, "INSERT INTO runs VALUES (4,7,'stored',?,NULL,NULL)", str(run_dir))
    record(two_studies, "UPDATE study_tasks SET result_json='{\"run_id\":4}' WHERE study_id=1 AND task='run'")
    assert w.resinsight_run_action.text() == 'Run Results — run #1'           # the board, not yet refreshed
    w.resinsight_run_action.trigger()
    assert studio.calls == []
    assert "The board is out of date: study SPE1's run task now records #4, not #1" in studio.warnings[-1][1]
    w.open_in_resinsight(run_id=1, label='run #1')                             # a listed run: still the study's
    qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
    assert studio.calls == [{'run_id': 1}]
    qtbot.waitUntil(lambda: 'ResInsight is running (process' in info(w), timeout=3000)   # its check, before teardown
    w.refresh()
    assert w.resinsight_run_action.text() == 'Run Results — run #4'


def test_a_deck_two_studies_record_lends_neither_the_others_runs(two_studies):
    """SPE9 records SPE1's deck 7 and its own run 5 on it (Core accepts any validated deck as a deck result). SPE1 gets
    neither run 5 in its catalog nor as a target; SPE9 gets run 5, but not SPE1's run 1."""
    run_dir = two_studies.file_store / 'runs' / 'run5'
    run_dir.mkdir(parents=True)
    record(two_studies, "INSERT INTO runs VALUES (5,7,'stored',?,NULL,NULL)", str(run_dir))
    record(two_studies, "INSERT INTO study_tasks VALUES (8,2,'deck','done','',NULL,'{\"deck_id\":7}')")
    record(two_studies, "UPDATE study_tasks SET result_json='{\"run_id\":5}' WHERE study_id=2 AND task='run'")
    reader = StudyReader(two_studies)
    with pytest.raises(ValueError, match='Run #5 is not a run of study SPE1'):
        reader.viewer_target(1, 'run', 5)
    assert reader.viewer_target(1, 'run', 1).startswith('run #1')
    assert reader.viewer_target(2, 'run', 5).startswith('run #5')
    with pytest.raises(ValueError, match='Run #1 is not a run of study SPE9'):
        reader.viewer_target(2, 'run', 1)
    runs = lambda sid: {a.reference.split(' ')[1] for a in reader.snapshot(sid, include_artifacts=True)['artifacts']
                        if a.kind == 'Run folder'}
    assert runs(1) == {'#1'} and runs(2) == {'#5', '#2', '#3'}     # run 3: on SPE9's own deck


def test_a_run_folder_that_resolves_outside_the_workspace_opens_nothing(two_studies, tmp_path):
    outside = tmp_path / 'another-workspace' / 'run'
    outside.mkdir(parents=True)
    link = two_studies.file_store / 'runs' / 'linked'
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)
    record(two_studies, "UPDATE runs SET out_dir=? WHERE id=1", str(link))
    with pytest.raises(ValueError, match="Run #1's folder resolves outside this workspace's file store"):
        StudyReader(two_studies).viewer_target(1, 'run', 1)


def test_an_exited_process_not_yet_reaped_counts_as_exited():
    child = subprocess.Popen([sys.executable, '-c', 'pass'])
    deadline = __import__('time').monotonic() + 5
    while not app_mod._exited_unreaped(child.pid) and __import__('time').monotonic() < deadline:
        __import__('time').sleep(0.05)
    assert app_mod._exited_unreaped(child.pid)             # a zombie: kill(pid, 0) would still succeed
    child.wait()
    assert not app_mod._exited_unreaped(child.pid)
    running = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(5)'])
    assert not app_mod._exited_unreaped(running.pid)
    running.kill(); running.wait()


def test_a_windows_launch_gets_a_final_status(qtbot, studio):
    w = studio.window
    reply = json.dumps({'ok': True, 'pid': 77, 'command': ['/mnt/c/RI/ResInsight.exe', '--case', 'C:\\r\\CASE.EGRID'],
                        'case': 'C:\\r\\CASE.EGRID', 'spoken_summary': 'Opening it in ResInsight'})
    w.reader.resinsight_command = lambda **kw: (sys.executable, ['-c', f'print({reply!r})'])
    w.resinsight_run_action.trigger()
    qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
    assert 'Studio cannot check it from here' in w.statusBar().currentMessage()
    assert 'checking it is still running' not in w.statusBar().currentMessage()


def test_the_deck_target_is_opened_by_its_id(qtbot, studio):
    """The initial state goes to Core as --deck <the board's deck>, not a canned answer (#58)."""
    w = studio.window
    w.reader.resinsight_command = studio.fake_core(studio.running)
    w.resinsight_init_action.trigger()
    qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
    assert studio.calls == [{'deck_id': 7}]
    qtbot.waitUntil(lambda: 'ResInsight is running (process' in info(w), timeout=3000)   # its check, before teardown


def test_resinsight_does_not_inherit_studios_qt_platform(qtbot, studio, monkeypatch, tmp_path):
    """Studio on Wayland (or offscreen, as here) must not hand ResInsight a platform plugin it lacks (#64)."""
    monkeypatch.setenv('QT_QPA_PLATFORM', 'wayland')
    monkeypatch.setenv('ARSNT_TEST_MARKER', 'kept')
    seen = tmp_path / 'env.json'
    w = studio.window
    reply = json.dumps({'ok': False, 'spoken_summary': 'stand-in'})
    script = (f'import json, os; open({str(seen)!r}, "w").write(json.dumps('
              f'[os.environ.get("QT_QPA_PLATFORM"), os.environ.get("ARSNT_TEST_MARKER")])); print({reply!r})')
    w.reader.resinsight_command = lambda **kw: (sys.executable, ['-c', script])
    w.resinsight_run_action.trigger()
    qtbot.waitUntil(lambda: w.viewer_process is None, timeout=5000)
    assert json.loads(seen.read_text()) == [None, 'kept']       # the rest of the environment is passed on
