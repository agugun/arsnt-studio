"""A failure shows Core's message, not its raw JSON or a Python error (#54)."""
import json
import sys

from PySide6.QtWidgets import QMessageBox

from arsnt_studio.app import Studio
from arsnt_studio.backend import config_not_found_message, core_failure_message
from tests.test_gui import open_studio

# Core's answer when a workflow step can't start (captured from Core `main` 4ff3e86, NORNE's deck before its models)
REFUSED = json.dumps({'ok': False, 'code': 'INVALID_INPUT', 'message': "deck can't start: it waits for fluid,geo,res,well",
                      'spoken_summary': "deck can't start: it waits for fluid,geo,res,well"}, indent=2)


def test_core_failure_message_prefers_cores_own_message():
    assert core_failure_message(REFUSED, '', 2) == "deck can't start: it waits for fluid,geo,res,well"
    assert core_failure_message('', REFUSED, 2) == "deck can't start: it waits for fluid,geo,res,well"
    assert core_failure_message('', 'error: unknown study NOPE\n', 2) == 'error: unknown study NOPE'
    assert core_failure_message('{"ok": true}', '', 1) == '{"ok": true}'          # not an error answer: as it is
    assert core_failure_message('{not json', '', 1) == '{not json'
    assert core_failure_message('', '', 3) == 'ARSNT exited with 3.'


def test_a_refused_workflow_action_shows_cores_message(qtbot, workspace, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append((title, text)))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    window = open_studio(qtbot, workspace)
    script = f'import sys; print({REFUSED!r}); sys.exit(2)'
    monkeypatch.setattr(window.reader, 'workflow_action_command', lambda *a: (sys.executable, ['-c', script]))
    window.run_workflow_action('deck', 'build', 'Build the deck')
    qtbot.waitUntil(lambda: window.process is None, timeout=5000)
    name = window.current['study']['name']
    assert warnings == [('Workflow action refused', f"Build the deck ({name}): deck can't start: it waits for fluid,geo,res,well")]
    assert '"code": "INVALID_INPUT"' in window.info_view.toPlainText()             # the whole answer, in the log


def test_a_missing_config_says_so(qtbot, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append((title, text)))
    missing = tmp_path / 'no-such' / 'arsnt.toml'
    window = Studio(str(missing))
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: bool(warnings), timeout=3000)     # Studio connects just after it starts
    assert warnings == [('ARSNT configuration not found', config_not_found_message(str(missing)))]
    assert 'Open Config' in warnings[0][1] and '--config' in warnings[0][1] and 'ARSNT_CONFIG' in warnings[0][1]
    assert 'Errno' not in warnings[0][1]
    assert window.reader is None


# Core refusals that carry only spoken_summary (Core `main` 4ff3e86, arsnt/cli.py: a study with no deck yet)
NO_MESSAGE = json.dumps({'ok': False, 'spoken_summary': "Study SPE1 has no deck yet: the deck task isn't done."})


def test_a_refusal_with_only_a_spoken_summary_shows_it():
    """Many Core refusals carry no `message` (#57)."""
    assert core_failure_message(NO_MESSAGE, '', 2) == "Study SPE1 has no deck yet: the deck task isn't done."
    both = json.dumps({'ok': False, 'message': 'the message', 'spoken_summary': 'the summary'})
    assert core_failure_message(both, '', 2) == 'the message'                # message first, as before
    blank = json.dumps({'ok': False, 'message': ' ', 'spoken_summary': 'the summary'})
    assert core_failure_message(blank, '', 2) == 'the summary'
    assert core_failure_message(json.dumps({'ok': False}), '', 2) == '{"ok": false}'     # nothing to show: as it is


def test_the_log_keeps_both_streams(qtbot, workspace, monkeypatch):
    """Core can write a start notice on stderr and the reason on stdout: the log keeps both (#57)."""
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append((title, text)))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    window = open_studio(qtbot, workspace)
    script = (f"import sys; sys.stderr.write('Flow started: run 7\\n'); print({NO_MESSAGE!r}); sys.exit(2)")
    monkeypatch.setattr(window.reader, 'workflow_action_command', lambda *a: (sys.executable, ['-c', script]))
    window.run_workflow_action('run', 'run', 'Run the simulation')
    qtbot.waitUntil(lambda: window.run_process is None, timeout=5000)
    name = window.current['study']['name']
    assert warnings == [('Workflow action refused',
                         f"Run the simulation ({name}): Study SPE1 has no deck yet: the deck task isn't done.")]
    log = window.info_view.toPlainText()
    assert 'Flow started: run 7' in log and '"spoken_summary": "Study SPE1 has no deck yet' in log


def test_a_tilde_user_that_does_not_exist_is_not_found(qtbot, monkeypatch):
    """`~nobody/…` makes expanduser raise; it is reported as not found, not an error at startup (#57)."""
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append((title, text)))
    path = '~no-such-user-for-arsnt-studio/arsnt.toml'
    window = Studio(path)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: bool(warnings), timeout=3000)
    assert warnings == [('ARSNT configuration not found', config_not_found_message(path))]
    assert window.reader is None
