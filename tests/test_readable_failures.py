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
