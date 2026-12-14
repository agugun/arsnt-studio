"""Local AI client discovery and prompt dispatch for ARSNT Studio.

Supports the three active ARSNT-recognized local CLI clients (Claude Code,
Codex CLI, Antigravity CLI) without requiring any mandatory AI provider
or bypassing ARSNT Core's human approval controls.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TmuxPaneMatch:
    pane_target: str        # the pane's id (%N): stable, unlike session:window.pane, which shifts when panes close
    session_name: str
    attached: bool
    client_key: str = ''
    workspace: str = ''


class TmuxPaneUnsafe(ValueError):
    """The pane can't safely receive a prompt: nothing is pasted and no key is sent."""


_PANE_FORMAT = ('#{session_name}\t#{pane_id}\t#{session_attached}\t#{pane_current_path}\t'
                '#{pane_current_command}\t#{pane_dead}')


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


def _exact(prompt: str) -> str:
    """The prompt unchanged, or ValueError when there is nothing in it."""
    if not prompt or not prompt.strip():
        raise ValueError('Prompt cannot be empty.')
    return prompt


def build_headless_command(
    client_key: str,
    executable: str,
    prompt: str,
    *,
    continue_session: bool = False,
) -> tuple[str, list[str]]:
    """Build non-interactive print/exec CLI args to stream an agent turn inside Studio. The prompt goes as given,
    not trimmed: what was previewed is what is sent (#59)."""
    clean = _exact(prompt)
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
    """Build interactive CLI command to launch in a terminal window, with the prompt as given (#59)."""
    clean = _exact(prompt)
    if client_key == 'claude':
        return [executable, *(['--continue'] if continue_session else []), clean]
    if client_key == 'antigravity':
        return [executable, *(['--continue'] if continue_session else []), '-i', clean]
    if client_key == 'codex':
        return [executable, clean]
    raise ValueError(f'Unsupported AI client: {client_key}')


# Where each client reads MCP servers that every one of its sessions gets: the user's own config, and the
# workspace's (Core writes those without the reviewer server; Core's `arsnt doctor` checks .mcp.json). Core tells a
# reviewer to add its server to these user files (arsnt.clients.reviewer_hint), for their own sessions; Studio must
# then not hand evidence to, or start, a session of that client (#59).
_MCP_CONFIGS = {
    'claude': ('~/.claude.json', '<workspace>/.mcp.json'),
    'codex': ('$CODEX_HOME/config.toml', '<workspace>/.codex/config.toml'),
    'antigravity': ('~/.gemini/config/mcp_config.json', '~/.gemini/antigravity-cli/settings.json',
                    '~/.gemini/settings.json', '<workspace>/.agents/mcp_config.json'),
}
REVIEWER_SERVER = 'opm-reviewer'
_PROFILE_REVIEWER = re.compile(r'--profile["\'\s,=]+reviewer\b')


def _mcp_config_paths(client_key: str, workspace_dir: Path | None, home: Path) -> list[Path]:
    codex_home = Path(os.environ['CODEX_HOME']) if os.environ.get('CODEX_HOME') else home / '.codex'
    paths = []
    for spec in _MCP_CONFIGS.get(client_key, ()):
        if spec.startswith('<workspace>'):
            if workspace_dir is not None:
                paths.append(workspace_dir / spec.removeprefix('<workspace>/'))
        elif spec.startswith('$CODEX_HOME'):
            paths.append(codex_home / spec.removeprefix('$CODEX_HOME/'))
        else:
            paths.append(home / spec.removeprefix('~/'))
    return paths


def _is_reviewer(name: str, server) -> bool:
    if name == REVIEWER_SERVER:
        return True
    if not isinstance(server, dict):
        return False
    args = [str(a) for a in server.get('args') or []]
    return '--profile=reviewer' in args or any(a == '--profile' and b == 'reviewer' for a, b in zip(args, args[1:]))


def _servers_in(path: Path, client_key: str, workspace_dir: Path | None) -> list[dict]:
    """The MCP server tables in a config file; for a file Studio can't parse, a reviewer found in its text."""
    text = path.read_text(errors='replace')
    if not text.strip():
        return []
    try:
        if path.suffix == '.toml':
            import tomllib
            return [tomllib.loads(text).get('mcp_servers') or {}]
        data = json.loads(text)
    except ValueError:          # unreadable as config: look for the reviewer in its text
        if REVIEWER_SERVER in text:
            return [{REVIEWER_SERVER: {}}]
        return [{'?': {'args': ['--profile', 'reviewer']}}] if _PROFILE_REVIEWER.search(text) else []
    if not isinstance(data, dict):
        return []
    found = [data.get('mcpServers') or {}]
    if path.name == '.claude.json' and workspace_dir is not None:      # Claude Code's local scope, per project
        for project, entry in (data.get('projects') or {}).items():
            if isinstance(entry, dict) and _in_workspace(str(workspace_dir), Path(project)):
                found.append(entry.get('mcpServers') or {})
    return [f for f in found if isinstance(f, dict)]


def reviewer_server_config(client_key: str, workspace_dir: Path | None = None, *,
                           home: Path | None = None) -> str | None:
    """Why Studio must not send to or start this client, or None: a config it reads for this workspace registers
    Core's reviewer server (opm-reviewer, or arsnt-data --profile reviewer), whose approve and reject tools would
    then be in the session Studio uses."""
    home = home or Path.home()
    for path in _mcp_config_paths(client_key, workspace_dir, home):
        try:
            if not path.is_file():
                continue
            tables = _servers_in(path, client_key, workspace_dir)
        except OSError:
            continue
        for table in tables:
            name = next((n for n, server in table.items() if _is_reviewer(n, server)), None)
            if name is not None:
                shown = name if name != '?' else 'a server started with --profile reviewer'
                return (f'{path} gives every {_client_binary_name(client_key)} session here Core\'s reviewer server '
                        f'({shown}): its approve and reject tools belong to the human reviewer. Studio sends '
                        f'nothing to that client and starts none. Remove the server from {path} (keep it in a '
                        f'client you use only yourself for reviewing), or choose another client.')
    return None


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


def _in_workspace(pane_path: str, workspace_dir: Path) -> bool:
    try:
        p, ws = Path(pane_path).resolve(), workspace_dir.resolve()
    except OSError:
        return False
    return p == ws or ws in p.parents


def _pane_problem(fields: list[str], workspace_dir: Path, client_key: str) -> str | None:
    """Why this pane must not get the prompt, or None: it must be alive, run the client itself in the foreground
    (tmux's pane_current_command is claude, codex or agy), and be in the workspace."""
    _sess, _pane, _attached, pane_path, pane_cmd, pane_dead = fields[:6]
    if pane_dead == '1':
        return 'the pane has exited'
    if pane_cmd != _client_binary_name(client_key):
        return f'the pane is running {pane_cmd or "nothing"}, not {_client_binary_name(client_key)}'
    if not _in_workspace(pane_path, workspace_dir):
        return f'the pane is in {pane_path}, outside the workspace {workspace_dir}'
    return None


# A client waiting on a selection dialog (folder trust, above all) instead of its prompt: Enter would pick the
# dialog's default, which trusts the folder in Codex and Antigravity and exits Claude Code. Matched on the dialogs
# as the clients draw them (tests/fixtures/ai_screens, Claude Code 2.1.346, Codex CLI 0.174.0, Antigravity CLI
# 1.5.30); refresh the fixtures when a client changes its dialogs.
_DIALOG_MARKERS = re.compile(
    r'enter to confirm|enter confirm\b|enter continue\b|trust this folder|trust the contents|'
    r'is this a project you created or one you trust|'
    # sign-in and first-run screens (#56): a prompt pasted there would choose an option instead
    r'press enter to continue|select login method|choose the text style that looks best|'
    r'syntax theme: .*ctrl\+t to disable',
    re.IGNORECASE,
)
_DIALOG_TAIL = 15     # the dialog is at the bottom of the screen: look at its last non-blank lines only


def screen_dialog(screen: str) -> str | None:
    """The line showing that the client waits on a dialog, or None if the screen's bottom shows none."""
    tail = [line.strip() for line in screen.splitlines() if line.strip()][-_DIALOG_TAIL:]
    return next((line for line in tail if _DIALOG_MARKERS.search(line)), None)


def _tmux_fields(tmux: str, *args: str) -> list[list[str]]:
    proc = subprocess.run([tmux, *args, '-F' if args[0] == 'list-panes' else '-p', _PANE_FORMAT],
                          capture_output=True, text=True, timeout=3, check=False)
    if proc.returncode != 0:
        raise TmuxPaneUnsafe((proc.stderr or '').strip() or 'tmux could not describe the pane')
    return [line.split('\t') for line in proc.stdout.splitlines() if line.count('\t') >= 5]


def find_existing_tmux_pane(workspace_dir: Path, client_key: str) -> TmuxPaneMatch | None:
    """The tmux pane already running the selected AI client in this workspace, or None (start a new terminal).
    Studio's own session (tmux_session_name) is preferred; another pane qualifies only on the same checks. If
    Studio's session exists but no pane in it qualifies (the client exited to a shell, say), TmuxPaneUnsafe says why:
    starting a new terminal would only attach to that session (new-session -A), and pasting there could run the
    prompt as a shell command."""
    tmux = tmux_executable()
    if not tmux:
        return None
    try:
        panes = _tmux_fields(tmux, 'list-panes', '-a')
    except (OSError, subprocess.SubprocessError, TmuxPaneUnsafe):
        return None
    expected = tmux_session_name(workspace_dir, client_key)
    own, other, own_problems = [], [], []
    for fields in panes:
        problem = _pane_problem(fields, workspace_dir, client_key)
        sess, pane_id, attached_raw = fields[:3]
        match = TmuxPaneMatch(pane_target=pane_id, session_name=sess, attached=attached_raw not in ('', '0'),
                              client_key=client_key, workspace=str(workspace_dir.resolve()))
        if sess == expected:
            if problem is None:
                own.append(match)
            else:
                own_problems.append(problem)
        elif problem is None:
            other.append(match)
    for found in (own, other):
        if len(found) > 1:      # two conversations of the client here: Studio can't tell which one is meant (#59)
            where = ', '.join(f'{m.pane_target} in session {m.session_name}' for m in found)
            raise TmuxPaneUnsafe(
                f'{len(found)} terminals run {_client_binary_name(client_key)} in this workspace ({where}). Nothing '
                f'was sent: Studio does not guess which conversation is meant. Close the ones you don\'t need, or '
                f'paste the preview into the right one yourself.')
        if found:
            return found[0]
    if own_problems:
        raise TmuxPaneUnsafe(
            f"Studio's terminal session {expected} no longer runs {_client_binary_name(client_key)} "
            f"({own_problems[0]}). Nothing was sent. Start the client in that terminal again, or close the session "
            f"(tmux kill-session -t {expected}) and send again to open a new one.")
    return None


def _revalidate(tmux: str, match: TmuxPaneMatch) -> None:
    """The pane is still the one found: same session, alive, the client in the foreground, in the workspace, and
    the client not waiting on a dialog."""
    try:
        rows = _tmux_fields(tmux, 'display-message', '-t', match.pane_target)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TmuxPaneUnsafe(f'tmux could not check pane {match.pane_target}: {exc}') from exc
    if not rows:
        raise TmuxPaneUnsafe(f'pane {match.pane_target} is gone')
    if rows[0][0] != match.session_name:
        raise TmuxPaneUnsafe(f'pane {match.pane_target} now belongs to session {rows[0][0]}')
    problem = _pane_problem(rows[0], Path(match.workspace), match.client_key)
    if problem:
        raise TmuxPaneUnsafe(problem)
    screen = subprocess.run([tmux, 'capture-pane', '-p', '-t', match.pane_target],
                            capture_output=True, text=True, timeout=3, check=False)
    if screen.returncode != 0:
        raise TmuxPaneUnsafe(f'tmux could not read pane {match.pane_target}')
    dialog = screen_dialog(screen.stdout)
    if dialog:
        raise TmuxPaneUnsafe(
            f'{_client_binary_name(match.client_key)} is waiting on a dialog in its terminal ("{dialog[:80]}"), '
            f'not for a prompt. Nothing was sent: Enter would answer the dialog. Answer it in the terminal '
            f'(tmux attach -t {match.session_name}), then send again.')


def send_prompt_to_tmux_pane(match: TmuxPaneMatch, prompt: str) -> None:
    """Bracketed-paste a prompt into the pane found by find_existing_tmux_pane and press Enter. The pane is checked
    again before the paste and before Enter (TmuxPaneUnsafe stops it), and each send has its own tmux buffer, so
    two sends at once can't swap or mix their text. The text is pasted as given (#59)."""
    clean = _exact(prompt)
    tmux = tmux_executable()
    if not tmux:
        raise ValueError('tmux is not available on PATH.')
    if not match.client_key or not match.workspace:
        raise TmuxPaneUnsafe('the pane was not found by Studio for a client and workspace')
    buf_name = f'arsnt-studio-{uuid.uuid4().hex}'

    def tmux_run(*args, data=None, what):
        r = subprocess.run([tmux, *args], input=data, capture_output=True, timeout=5, check=False)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode('utf-8', errors='replace').strip() or f'failed to {what}')

    _revalidate(tmux, match)
    tmux_run('load-buffer', '-b', buf_name, '-', data=clean.encode('utf-8'), what='load the tmux buffer')
    try:
        _revalidate(tmux, match)
        tmux_run('paste-buffer', '-p', '-d', '-b', buf_name, '-t', match.pane_target, what='paste into the pane')
    except BaseException:
        subprocess.run([tmux, 'delete-buffer', '-b', buf_name], capture_output=True, timeout=5, check=False)
        raise
    time.sleep(0.08)
    _revalidate(tmux, match)       # the text is in the client's input; Enter only if the client is still there
    tmux_run('send-keys', '-t', match.pane_target, 'Enter', what='submit the prompt')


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


def terminal_state(workspace_dir: Path, client_key: str) -> str:
    """What Studio can observe of the client's terminal in this workspace: never whether the client is signed in."""
    tmux = tmux_executable()
    if not tmux:
        return 'no tmux: each send opens a new terminal'
    try:
        match = find_existing_tmux_pane(workspace_dir, client_key)
    except TmuxPaneUnsafe:
        return f"Studio's terminal session no longer runs {_client_binary_name(client_key)}"
    if match is None:
        return 'no terminal running it in this workspace: a send opens one'
    try:
        screen = subprocess.run([tmux, 'capture-pane', '-p', '-t', match.pane_target],
                                capture_output=True, text=True, timeout=3, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        screen = ''
    where = f"{match.session_name}, {'attached' if match.attached else 'detached'}"
    if screen_dialog(screen):
        return f'waiting on a dialog in its terminal ({where}): answer it there first'
    return f'running in a terminal ({where})'


# Console failures Studio recognizes from a client's own output, and what to do about each. A sign counts only as
# one of the last lines the client wrote on its stream (#56): a prompt or a tool's output quoting it earlier doesn't.
# Codex CLI refuses `codex exec` outside a folder it trusts or a git repository (exit 1, on stderr). Studio doesn't
# pass --skip-git-repo-check: that would override Codex's own check (#49). Interactive Codex asks no trust question
# outside a git repository, so the trust is recorded in its config instead.
# Signed out (#52): Claude Code prints "Not logged in" on stdout; Codex CLI retries, then reports the 401 on stderr.
# Antigravity's signed-out message hasn't been seen, so it isn't recognized.
_FAILURE_SIGNS = (
    ('codex', 'stderr', re.compile(r'^Not inside a trusted directory\b'), 'untrusted'),
    ('codex', 'stderr', re.compile(r'^ERROR: unexpected status 401 Unauthorized\b'), 'sign_in'),
    ('claude', 'stdout', re.compile(r'^Not logged in\b'), 'sign_in'),
)
_FAILURE_TAIL = 3


@dataclass(frozen=True)
class ConsoleRecovery:
    kind: str           # 'untrusted' or 'sign_in'
    status: str         # short, for the console's status label
    message: str        # what to do, for the console and the log


def _last_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()][-_FAILURE_TAIL:]


def console_failure_recovery(client_key: str, stdout: str, stderr: str,
                             workspace_dir: Path | None) -> ConsoleRecovery | None:
    """What to do after a failed console turn, when the client's own last lines say why; None otherwise."""
    streams = {'stdout': _last_lines(stdout), 'stderr': _last_lines(stderr)}
    kind = next((k for key, stream, sign, k in _FAILURE_SIGNS
                 if key == client_key and any(sign.search(line) for line in streams[stream])), None)
    where = f' ({workspace_dir})' if workspace_dir else ''
    if kind == 'untrusted':
        folder = str(workspace_dir) if workspace_dir else '<workspace folder>'
        return ConsoleRecovery('untrusted', "didn't run: workspace not trusted", (
            f"Codex didn't run: it doesn't trust this workspace{where}, which isn't a git repository, and Codex asks "
            f'no trust question outside one. Either make the workspace a git repository ("git init" in it), or add '
            f'these lines to ~/.codex/config.toml:\n[projects.{json.dumps(folder)}]\ntrust_level = "trusted"\n'
            f'Then send again.'))
    if kind == 'sign_in':
        name = _client_binary_name(client_key)
        return ConsoleRecovery('sign_in', "isn't signed in", (
            f'The AI client isn\'t signed in. Use "Open terminal to sign in" to start {name} in a terminal in the '
            f'workspace folder{where}, sign in there yourself, then send again. Studio never handles your '
            f'credentials.'))
    return None


def build_sign_in_command(client_key: str, executable: str) -> list[str]:
    """The client started interactively with no prompt, so the user can sign in themselves."""
    if client_key == 'antigravity':
        return [executable, '-i']
    if client_key in ('claude', 'codex'):
        return [executable]
    raise ValueError(f'Unsupported AI client: {client_key}')


def build_sign_in_launch(command: list[str], working_dir: Path, client_key: str) -> tuple[str, list[str], str | None]:
    """A terminal showing the client for signing in. Studio's session for this workspace is reused only where the
    client runs in it; a session left with a shell gets the client in a new window first, since attaching
    (new-session -A) would show the shell and ignore the command (#56)."""
    tmux = tmux_executable()
    if not tmux:
        program, args = build_terminal_launch(command, working_dir)
        return program, args, None
    session = tmux_session_name(working_dir, client_key)
    if subprocess.run([tmux, 'has-session', '-t', f'={session}'], capture_output=True, timeout=5).returncode != 0:
        return build_reusable_terminal_launch(command, working_dir, client_key)
    try:
        panes = _tmux_fields(tmux, 'list-panes', '-s', '-t', f'={session}')
    except (OSError, subprocess.SubprocessError, TmuxPaneUnsafe):
        panes = []
    if not any(_pane_problem(fields, working_dir, client_key) is None for fields in panes):
        created = subprocess.run([tmux, 'new-window', '-t', f'={session}:', '-c', str(working_dir), *command],
                                 capture_output=True, text=True, timeout=5)
        if created.returncode != 0:
            raise ValueError(f'tmux could not start {command[0]} in session {session}: '
                             f'{(created.stderr or "").strip()}')
    program, args = build_terminal_launch([tmux, 'attach-session', '-t', f'={session}'], working_dir)
    return program, args, session
