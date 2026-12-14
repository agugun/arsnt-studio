"""Local AI client discovery and prompt dispatch for ARSNT Studio.

Supports the three active ARSNT-recognized local CLI clients (Claude Code,
Codex CLI, Antigravity CLI) without requiring any mandatory AI provider
or bypassing ARSNT Core's human approval controls.
"""
from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TmuxPaneMatch:
    pane_target: str
    session_name: str
    attached: bool


@dataclass(frozen=True)
class AIClientInfo:
    key: str
    label: str
    executable: str
    configured: bool
    supports_continue: bool = False

    @property
    def display_name(self) -> str:
        return f'{self.label} (configured)' if self.configured else self.label


CLIENT_SPECS = (
    ('claude', 'Claude Code', 'claude', '.claude/agents', True),
    ('antigravity', 'Antigravity CLI', 'agy', '.agents/agents', True),
    ('codex', 'Codex CLI', 'codex', '.codex/agents', False),
)


def detect_clients(workspace_dir: Path | None = None) -> list[AIClientInfo]:
    """Return installed local AI CLI clients, ordered with workspace-configured ones first."""
    found: list[AIClientInfo] = []
    for key, label, bin_name, marker, supports_continue in CLIENT_SPECS:
        exe = shutil.which(bin_name)
        if not exe:
            continue
        configured = bool(workspace_dir and (workspace_dir / marker).is_dir())
        found.append(AIClientInfo(
            key=key,
            label=label,
            executable=os.path.abspath(exe),
            configured=configured,
            supports_continue=supports_continue,
        ))
    found.sort(key=lambda c: (not c.configured, c.key))
    return found


def build_headless_command(
    client_key: str,
    executable: str,
    prompt: str,
    *,
    continue_session: bool = False,
) -> tuple[str, list[str]]:
    """Build non-interactive print/exec CLI args to stream an agent turn inside Studio."""
    clean = prompt.strip()
    if not clean:
        raise ValueError('Prompt cannot be empty.')
    if client_key == 'claude':
        args = ['--continue', '-p', clean] if continue_session else ['-p', clean]
        return executable, args
    if client_key == 'antigravity':
        args = ['--continue', '-p', clean] if continue_session else ['-p', clean]
        return executable, args
    if client_key == 'codex':
        return executable, ['exec', clean]
    raise ValueError(f'Unsupported AI client: {client_key}')


def build_interactive_command(
    client_key: str,
    executable: str,
    prompt: str,
    *,
    continue_session: bool = False,
) -> list[str]:
    """Build interactive CLI command to launch in a terminal window."""
    clean = prompt.strip()
    if not clean:
        raise ValueError('Prompt cannot be empty.')
    if client_key == 'claude':
        return [executable, *(['--continue'] if continue_session else []), clean]
    if client_key == 'antigravity':
        return [executable, *(['--continue'] if continue_session else []), '-i', clean]
    if client_key == 'codex':
        return [executable, clean]
    raise ValueError(f'Unsupported AI client: {client_key}')


def tmux_executable() -> str | None:
    exe = shutil.which('tmux')
    return os.path.abspath(exe) if exe else None


def tmux_session_name(workspace_dir: Path, client_key: str) -> str:
    digest = hashlib.sha1(str(workspace_dir.resolve()).encode('utf-8')).hexdigest()[:8]
    return f'arsnt-{client_key}-{digest}'


def _client_binary_name(client_key: str) -> str:
    for key, _label, bin_name, _marker, _cont in CLIENT_SPECS:
        if key == client_key:
            return bin_name
    return client_key


def find_existing_tmux_pane(workspace_dir: Path, client_key: str) -> TmuxPaneMatch | None:
    """Find a running tmux pane hosting the selected AI client for this workspace."""
    tmux = tmux_executable()
    if not tmux:
        return None
    try:
        proc = subprocess.run(
            [
                tmux, 'list-panes', '-a', '-F',
                '#{session_name}\t#{session_name}:#{window_index}.#{pane_index}\t'
                '#{session_attached}\t#{pane_current_path}\t#{pane_current_command}\t#{pane_dead}',
            ],
            capture_output=True, text=True, timeout=3, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None

    expected_session = tmux_session_name(workspace_dir, client_key)
    bin_name = _client_binary_name(client_key)
    ws_resolved = workspace_dir.resolve()

    fallback: TmuxPaneMatch | None = None
    for line in proc.stdout.splitlines():
        parts = line.split('\t')
        if len(parts) < 6:
            continue
        sess, target, attached_raw, pane_path, pane_cmd, pane_dead = parts[:6]
        if pane_dead == '1':
            continue
        attached = attached_raw not in ('', '0')
        if sess == expected_session:
            return TmuxPaneMatch(pane_target=target, session_name=sess, attached=attached)
        if fallback is None and pane_cmd in (bin_name, client_key):
            try:
                p = Path(pane_path).resolve()
                if p == ws_resolved or ws_resolved in p.parents:
                    fallback = TmuxPaneMatch(pane_target=target, session_name=sess, attached=attached)
            except OSError:
                continue
    return fallback


def send_prompt_to_tmux_pane(pane_target: str, prompt: str) -> None:
    """Paste a prompt into an existing tmux pane and press Enter."""
    clean = prompt.strip()
    if not clean:
        raise ValueError('Prompt cannot be empty.')
    tmux = tmux_executable()
    if not tmux:
        raise ValueError('tmux is not available on PATH.')
    buf_name = 'arsnt-studio-prompt'
    load = subprocess.run(
        [tmux, 'load-buffer', '-b', buf_name, '-'],
        input=clean.encode('utf-8'), capture_output=True, timeout=5, check=False,
    )
    if load.returncode != 0:
        err = load.stderr.decode('utf-8', errors='replace').strip() or 'failed to load tmux buffer'
        raise RuntimeError(err)
    paste = subprocess.run(
        [tmux, 'paste-buffer', '-p', '-d', '-b', buf_name, '-t', pane_target],
        capture_output=True, timeout=5, check=False,
    )
    if paste.returncode != 0:
        err = paste.stderr.decode('utf-8', errors='replace').strip() or 'failed to paste into tmux pane'
        raise RuntimeError(err)
    time.sleep(0.08)
    enter = subprocess.run(
        [tmux, 'send-keys', '-t', pane_target, 'Enter'],
        capture_output=True, timeout=5, check=False,
    )
    if enter.returncode != 0:
        err = enter.stderr.decode('utf-8', errors='replace').strip() or 'failed to submit prompt in tmux pane'
        raise RuntimeError(err)


def build_terminal_launch(command: list[str], working_dir: Path) -> tuple[str, list[str]]:
    """Wrap an interactive CLI command in an available desktop terminal emulator."""
    shell_cmd = f'cd {shlex.quote(str(working_dir))} && {shlex.join(command)}'
    # Standard Linux terminal emulators
    candidates = (
        ('x-terminal-emulator', lambda exe: (exe, ['-e', 'bash', '-lc', shell_cmd])),
        ('gnome-terminal', lambda exe: (exe, ['--', 'bash', '-lc', shell_cmd])),
        ('konsole', lambda exe: (exe, ['-e', 'bash', '-lc', shell_cmd])),
        ('xfce4-terminal', lambda exe: (exe, ['-e', f'bash -lc {shlex.quote(shell_cmd)}'])),
        ('alacritty', lambda exe: (exe, ['-e', 'bash', '-lc', shell_cmd])),
        ('kitty', lambda exe: (exe, ['bash', '-lc', shell_cmd])),
        ('xterm', lambda exe: (exe, ['-e', 'bash', '-lc', shell_cmd])),
    )
    for name, builder in candidates:
        exe = shutil.which(name)
        if exe:
            return builder(os.path.abspath(exe))
    raise ValueError(
        'No supported desktop terminal emulator was found on PATH. '
        'Switch to "In-Studio Console" or use "Copy AI Prompt" instead.'
    )


def build_reusable_terminal_launch(
    command: list[str],
    working_dir: Path,
    client_key: str,
) -> tuple[str, list[str], str | None]:
    """Launch an AI client in a tmux-backed terminal when tmux is installed so later prompts reuse it."""
    tmux = tmux_executable()
    if tmux:
        session = tmux_session_name(working_dir, client_key)
        tmux_cmd = [tmux, 'new-session', '-A', '-s', session, '-c', str(working_dir), *command]
        program, args = build_terminal_launch(tmux_cmd, working_dir)
        return program, args, session
    program, args = build_terminal_launch(command, working_dir)
    return program, args, None


def build_tmux_attach_launch(session_name: str, working_dir: Path) -> tuple[str, list[str]]:
    """Open a terminal emulator attached to an existing detached tmux session."""
    tmux = tmux_executable()
    if not tmux:
        raise ValueError('tmux is not available on PATH.')
    return build_terminal_launch([tmux, 'attach-session', '-t', session_name], working_dir)
