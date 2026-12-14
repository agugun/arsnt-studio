"""Console turns that fail for a reason Studio recognizes say what to do: Codex refusing an untrusted, non-git
workspace (#49), and a client that isn't signed in, with a terminal to sign in (#52)."""
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QMessageBox

import arsnt_studio.app as app_mod
from arsnt_studio.ai_dispatch import AIClientInfo, build_sign_in_command, console_failure_recovery
from arsnt_studio.app import Studio

REFUSAL = ('Reading additional input from stdin...\n'
           'Not inside a trusted directory and --skip-git-repo-check was not specified.\n')   # Codex CLI 0.174.0
CLAUDE_SIGNED_OUT = 'Not logged in · Please run /login\n'                                    # on stdout, exit 1
CODEX_SIGNED_OUT = ('ERROR: Reconnecting... 5/5\nERROR: unexpected status 401 Unauthorized: Missing bearer or basic '
                    'authentication in header, url: https://api.openai.com/v1/responses\n')   # on stderr, exit 1


def test_the_codex_refusal_is_recognized_and_nothing_else():
    rec = console_failure_recovery('codex', REFUSAL, Path('/ws'))
    assert rec.kind == 'untrusted'
    assert rec.message.startswith("Codex didn't run: it doesn't trust this workspace (/ws)")
    assert 'run "codex" there' in rec.message and 'git repository' in rec.message
    assert '--skip-git-repo-check' not in rec.message       # Studio never offers to bypass Codex's check
    assert console_failure_recovery('codex', 'Error: rate limit reached\n', Path('/ws')) is None
    assert console_failure_recovery('claude', REFUSAL, Path('/ws')) is None


def test_signing_out_is_recognized_for_claude_and_codex_only():
    for key, output in (('claude', CLAUDE_SIGNED_OUT), ('codex', CODEX_SIGNED_OUT)):
        rec = console_failure_recovery(key, output, Path('/ws'))
        assert rec.kind == 'sign_in' and 'Open terminal to sign in' in rec.message, key
    assert console_failure_recovery('antigravity', CLAUDE_SIGNED_OUT + CODEX_SIGNED_OUT, Path('/ws')) is None
    assert console_failure_recovery('claude', 'Error: overloaded\n', Path('/ws')) is None


def test_the_sign_in_command_carries_no_prompt():
    assert build_sign_in_command('claude', '/bin/claude') == ['/bin/claude']
    assert build_sign_in_command('codex', '/bin/codex') == ['/bin/codex']
    assert build_sign_in_command('antigravity', '/bin/agy') == ['/bin/agy', '-i']
    with pytest.raises(ValueError):
        build_sign_in_command('copilot', '/bin/x')


def make_studio(qtbot, workspace, monkeypatch, key, label):
    client = AIClientInfo(key, label, sys.executable, True, False)
    monkeypatch.setattr(app_mod, 'detect_clients', lambda _ws=None: [client])
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(workspace.config))
    window.show()
    window.ai_mode_combo.setCurrentIndex(window.ai_mode_combo.findData('console'))
    return window


@pytest.fixture
def studio(qtbot, collaboration_workspace, monkeypatch):
    return make_studio(qtbot, collaboration_workspace, monkeypatch, 'codex', 'Codex CLI')


def run_turn(qtbot, window, monkeypatch, stderr: str, code: int, stdout: str = ''):
    script = f'import sys; sys.stdout.write({stdout!r}); sys.stderr.write({stderr!r}); sys.exit({code})'
    monkeypatch.setattr(app_mod, 'build_headless_command',
                        lambda key, exe, prompt, *, continue_session=False: (sys.executable, ['-c', script]))
    window.send_prompt_to_ai('Reply PONG', label='ping')
    qtbot.waitUntil(lambda: window.ai_process is None, timeout=5000)
    return window.ai_console_view.toPlainText()


def test_a_refused_codex_turn_says_what_to_do(qtbot, studio, monkeypatch):
    console = run_turn(qtbot, studio, monkeypatch, REFUSAL, 1)
    assert 'Not inside a trusted directory' in console and '[finished with code 1]' in console
    assert "[what to do] Codex didn't run: it doesn't trust this workspace" in console
    assert studio.ai_status_label.text() == "Codex CLI didn't run: workspace not trusted"
    assert "Codex didn't run" in studio.info_view.toPlainText()
    assert not studio.ai_sign_in_btn.isVisibleTo(studio)


def test_another_failure_gets_no_advice(qtbot, studio, monkeypatch):
    console = run_turn(qtbot, studio, monkeypatch, 'Error: rate limit reached\n', 1)
    assert '[finished with code 1]' in console and '[what to do]' not in console
    assert studio.ai_status_label.text() == 'Codex CLI exited (1)'
    assert not studio.ai_sign_in_btn.isVisibleTo(studio)
    console = run_turn(qtbot, studio, monkeypatch, REFUSAL + CODEX_SIGNED_OUT, 0)    # messages, but success: no advice
    assert console.count('[what to do]') == 0 and not studio.ai_sign_in_btn.isVisibleTo(studio)


@pytest.mark.parametrize('key,label,stdout,stderr', [
    ('claude', 'Claude Code', CLAUDE_SIGNED_OUT, ''),
    ('codex', 'Codex CLI', '', CODEX_SIGNED_OUT),
])
def test_a_signed_out_client_gets_a_terminal_to_sign_in(qtbot, collaboration_workspace, monkeypatch,
                                                        key, label, stdout, stderr):
    window = make_studio(qtbot, collaboration_workspace, monkeypatch, key, label)
    console = run_turn(qtbot, window, monkeypatch, stderr, 1, stdout=stdout)
    assert '[what to do] The AI client isn\'t signed in' in console
    assert window.ai_status_label.text() == f"{label} isn't signed in"
    assert window.ai_sign_in_btn.isVisibleTo(window)

    launched = []
    monkeypatch.setattr(app_mod, 'build_reusable_terminal_launch',
                        lambda cmd, wd, k: ('terminal', ['--', *cmd], f'arsnt-{k}-test'))
    monkeypatch.setattr(QProcess, 'startDetached', staticmethod(lambda exe, args, wd: launched.append((exe, args, wd)) or True))
    window.ai_sign_in_btn.click()
    assert launched == [('terminal', ['--', sys.executable], str(window.connection.working_dir))]   # no prompt
    assert not window.ai_sign_in_btn.isVisibleTo(window)
    assert '[sign in] Opened' in window.ai_console_view.toPlainText()

    run_turn(qtbot, window, monkeypatch, stderr, 1, stdout=stdout)       # still signed out: offered again
    assert window.ai_sign_in_btn.isVisibleTo(window)
    run_turn(qtbot, window, monkeypatch, '', 0, stdout='PONG\n')         # a new turn hides it
    assert not window.ai_sign_in_btn.isVisibleTo(window)
