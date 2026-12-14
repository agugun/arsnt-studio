"""A console turn Codex refuses in an untrusted, non-git workspace says how to recover (#49)."""
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

import arsnt_studio.app as app_mod
from arsnt_studio.ai_dispatch import AIClientInfo, console_failure_recovery
from arsnt_studio.app import Studio

REFUSAL = ('Reading additional input from stdin...\n'
           'Not inside a trusted directory and --skip-git-repo-check was not specified.\n')   # Codex CLI 0.174.0


def test_the_codex_refusal_is_recognized_and_nothing_else():
    text = console_failure_recovery('codex', REFUSAL, Path('/ws'))
    assert text.startswith("Codex didn't run: it doesn't trust this workspace (/ws)")
    assert 'run "codex" there' in text and 'git repository' in text
    assert '--skip-git-repo-check' not in text           # Studio never offers to bypass Codex's check
    assert console_failure_recovery('codex', 'Error: rate limit reached\n', Path('/ws')) is None
    assert console_failure_recovery('claude', REFUSAL, Path('/ws')) is None


@pytest.fixture
def studio(qtbot, collaboration_workspace, monkeypatch):
    client = AIClientInfo('codex', 'Codex CLI', sys.executable, True, False)
    monkeypatch.setattr(app_mod, 'detect_clients', lambda _ws=None: [client])
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    window.connect_config(str(collaboration_workspace.config))
    window.show()
    window.ai_mode_combo.setCurrentIndex(window.ai_mode_combo.findData('console'))
    return window


def run_turn(qtbot, window, monkeypatch, stderr: str, code: int):
    script = f'import sys; sys.stderr.write({stderr!r}); sys.exit({code})'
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


def test_another_failure_gets_no_trust_advice(qtbot, studio, monkeypatch):
    console = run_turn(qtbot, studio, monkeypatch, 'Error: rate limit reached\n', 1)
    assert '[finished with code 1]' in console and '[what to do]' not in console
    assert studio.ai_status_label.text() == 'Codex CLI exited (1)'
    console = run_turn(qtbot, studio, monkeypatch, REFUSAL, 0)        # the message alone, on success: no advice
    assert console.count('[what to do]') == 0
