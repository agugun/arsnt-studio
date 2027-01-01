"""A simulation started from Studio runs in the background, as long as it takes (#342), and a failure is explained (#343)."""
import sqlite3
import sys

import pytest
from PySide6.QtWidgets import QMessageBox

from arsnt_studio import app as app_module
from arsnt_studio.backend import simulation_failure, started_run
from tests.test_gui import open_studio

NOTICE = 'run 18 started (deck 1); follow it with `arsnt runs watch 18`'


@pytest.fixture
def boxes(monkeypatch):
    shown = []
    for kind in ('warning', 'information'):
        monkeypatch.setattr(QMessageBox, kind, lambda _p, title, text, *a: shown.append((title, text)))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    return shown


def start(window, monkeypatch, script, task='run', action='run'):
    monkeypatch.setattr(window.reader, 'workflow_action_command', lambda *a: (sys.executable, ['-u', '-c', script]))
    window.run_workflow_action(task, action, 'Run OPM Flow simulation')


def running(seconds, answer='Run 18 finished and stored; the run task is done.', code=0):
    return (f'import sys, time; print({NOTICE!r}, file=sys.stderr); time.sleep({seconds}); print({answer!r}); '
            f'sys.exit({code})')


def test_a_run_outlasts_the_limit_of_other_commands_and_leaves_the_pages_usable(qtbot, workspace, monkeypatch, boxes):
    monkeypatch.setattr(app_module, 'COMMAND_LIMIT_S', .3)
    monkeypatch.setattr(app_module, 'BUILD_LIMIT_S', .3)
    window = open_studio(qtbot, workspace)
    start(window, monkeypatch, running(1.5))
    assert window.run_process is not None and window.process is None and window.workbench_page._active
    assert 'running: 0 min 00 s' in window.run_badge.text() and not window.run_badge.isHidden()
    qtbot.waitUntil(lambda: window.run_process is None, timeout=8000)
    assert boxes == [] and window.run_badge.isHidden()
    assert 'Run 18 finished and stored' in window.info_view.toPlainText()


def test_studio_runs_one_simulation_at_a_time(qtbot, workspace, monkeypatch, boxes):
    window = open_studio(qtbot, workspace)
    start(window, monkeypatch, running(1))
    first = window.run_process
    start(window, monkeypatch, running(0))
    assert window.run_process is first and [b[0] for b in boxes] == ['A simulation is running']
    qtbot.waitUntil(lambda: window.run_process is None, timeout=8000)


def test_a_failed_run_says_so_with_cores_record_and_what_to_do(qtbot, workspace, monkeypatch, boxes):
    window = open_studio(qtbot, workspace)
    monkeypatch.setattr(app_module.StudyReader, 'run_state', lambda _self, run: ('failed', f'stopped by someone, run {run}'))
    start(window, monkeypatch, running(0, 'Run 18 is failed.', 2))
    qtbot.waitUntil(lambda: window.run_process is None and bool(boxes), timeout=8000)
    title, text = boxes[0]
    assert title == 'Simulation failed' and 'started (deck' not in text
    assert all(x in text for x in ('Run 18 is failed.', 'stopped by someone, run 18', 'Run log of Run #18', 'start the simulation again'))


def test_closing_during_a_run_asks_and_can_be_declined(qtbot, workspace, monkeypatch, boxes):
    window = open_studio(qtbot, workspace)
    start(window, monkeypatch, running(30))
    qtbot.waitUntil(lambda: window.run_number == 18, timeout=5000)
    asked = []
    monkeypatch.setattr(QMessageBox, 'question', lambda _p, _t, text, *a: asked.append(text) or QMessageBox.No)
    assert window.close() is False and window.run_process is not None and 'arsnt runs store 18' in asked[0]
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    assert window.close() is True and window.run_process is None and boxes == []


def test_a_command_studio_gives_up_on_is_not_called_refused(qtbot, workspace, monkeypatch, boxes):
    monkeypatch.setattr(app_module, 'BUILD_LIMIT_S', 1)
    window = open_studio(qtbot, workspace)
    start(window, monkeypatch, 'import time; time.sleep(30)', 'geo', 'build')
    assert window.process is not None
    qtbot.waitUntil(lambda: window.process is None and bool(boxes), timeout=8000)
    assert boxes[0][0] == 'No answer from ARSNT' and 'after 1 seconds' in boxes[0][1] and 'refused' not in boxes[0][1]


def test_simulation_failure_texts():
    assert started_run(NOTICE) == 18 and started_run('error: no run 3 started') is None
    assert simulation_failure("run can't start: it waits for deck [X]", '', 2) == (
        'Workflow action refused', "run can't start: it waits for deck [X]")
    title, text = simulation_failure('', NOTICE, 9, crashed=True)
    assert title == 'Simulation: outcome unknown' and 'arsnt runs list' in text
    assert simulation_failure('{}', NOTICE, 2, status='running')[0] == 'Simulation: outcome unknown'     # Core gave up waiting
    assert 'disk full' in simulation_failure('', NOTICE + '\ndisk full', 2)[1]


def test_run_state_leaves_out_the_study(workspace):
    from arsnt_studio.backend import StudyReader
    reader = StudyReader(workspace)
    assert reader.run_state(1) == ('', '')                     # a database without notes: nothing to say
    with sqlite3.connect(workspace.database) as con:
        con.execute('ALTER TABLE runs ADD COLUMN note TEXT')
        con.execute("INSERT INTO runs(id, deck_id, status, note) VALUES (41, 7, 'failed', 'study SPE1; stopped by "
                    "someone on Monday, at day 4 of 9')")
    con.close()
    assert reader.run_state(41) == ('failed', 'stopped by someone on Monday, at day 4 of 9')
    assert reader.run_state(987654) == ('', '')
