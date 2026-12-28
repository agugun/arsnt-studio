"""Send to AI through a reused tmux terminal, against a real tmux server of its own (#24).

The AI client is a stand-in: Python, through a link named `claude` (so tmux reports pane_current_command `claude`,
as for the real client; a script would show as its interpreter), running a script that turns on bracketed paste and
writes every byte it receives to a file. Each test checks what
reached which pane, and that nothing (no text, no Enter) reached a pane that wasn't safe.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from arsnt_studio import ai_dispatch as ad
from arsnt_studio.ai_dispatch import TmuxPaneUnsafe, find_existing_tmux_pane, send_prompt_to_tmux_pane

pytestmark = pytest.mark.skipif(shutil.which('tmux') is None, reason='tmux is not installed')

FAKE = '''import os, sys, termios, tty
out = open(sys.argv[1], 'ab', buffering=0)
mode = sys.argv[2] if len(sys.argv) > 2 else ''
DIALOG = open(sys.argv[3]).read().replace('\\n', '\\r\\n') if mode else ''
sys.stdout.write('\\033[?2004h'); sys.stdout.flush()       # bracketed paste on, as the real clients do
tty.setraw(0)
if mode == 'dialog':                                       # a trust dialog at startup
    sys.stdout.write(DIALOG); sys.stdout.flush()
open(sys.argv[1] + '.ready', 'w').close()                  # raw now: a paste from here on is kept
while True:
    data = os.read(0, 4096)
    if not data:
        break
    out.write(data)
    if mode == 'dialog-on-paste' and b'\\033[201~' in data:   # a dialog drawn just after the paste
        sys.stdout.write(DIALOG); sys.stdout.flush()
'''
SCREENS = Path(__file__).parent / 'fixtures' / 'ai_screens'


@pytest.fixture
def tmux(tmp_path, monkeypatch):
    """A tmux server only this test uses, and a `claude` stand-in on PATH."""
    sock = tmp_path / 'sock'
    sock.mkdir()
    monkeypatch.setenv('TMUX_TMPDIR', str(sock))
    monkeypatch.delenv('TMUX', raising=False)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    (bin_dir / 'claude').symlink_to(os.path.realpath(sys.executable))
    script = tmp_path / 'fake_client.py'
    script.write_text(FAKE)
    fake = f"{bin_dir / 'claude'} {script}"
    exe = shutil.which('tmux')

    def run(*args, check=True):
        return subprocess.run([exe, *args], capture_output=True, text=True, check=check, timeout=5)

    ready = {}

    def session(name, cwd, *command):
        if list(command[:2]) == fake.split():                # the stand-in: its out file, then .ready once raw
            ready[name] = Path(command[2] + '.ready')
        run('new-session', '-d', '-s', name, '-x', '200', '-y', '50', '-c', str(cwd), *command)

    def wait_for(name, command, timeout=5.0):
        """Until the pane runs `command`, and a stand-in started by `session` is in raw mode: setting it flushes
        any input that came before, so a paste sent earlier would be lost."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = run('display-message', '-p', '-t', name, '#{pane_current_command}', check=False)
            if r.stdout.strip() == command and (command != 'claude' or name not in ready or ready[name].exists()):
                return
            time.sleep(0.05)
        raise AssertionError(f'{name} never ran {command}')

    yield type('T', (), {'run': staticmethod(run), 'session': staticmethod(session), 'fake': fake,
                         'wait_for': staticmethod(wait_for)})
    run('kill-server', check=False)


def received(path: Path, timeout=3.0, settle=0.3) -> bytes:
    end, last, data = time.monotonic() + timeout, -1, b''
    while time.monotonic() < end:
        data = path.read_bytes() if path.exists() else b''
        if data and len(data) == last:
            return data
        last = len(data)
        time.sleep(settle)
    return data


def test_multiline_prompt_reaches_the_client_once_then_enter(tmux, tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    out = tmp_path / 'got'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, *tmux.fake.split(), str(out))
    tmux.wait_for(sess, 'claude')
    match = find_existing_tmux_pane(ws, 'claude')
    assert match is not None and match.session_name == sess and match.pane_target.startswith('%')
    send_prompt_to_tmux_pane(match, 'line one\nline two')
    assert received(out) == b'\x1b[200~line one\rline two\x1b[201~\r'     # one paste, then one Enter
    assert 'arsnt-studio-' not in tmux.run('list-buffers').stdout          # the buffer was used and deleted


def test_a_session_whose_client_exited_gets_nothing(tmux, tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    marker = tmp_path / 'ran'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, 'sh')                       # Studio's session, but a shell where the client was
    tmux.wait_for(sess, 'sh')
    with pytest.raises(TmuxPaneUnsafe, match=f'no longer runs claude .*running sh.*kill-session -t {sess}'):
        find_existing_tmux_pane(ws, 'claude')
    time.sleep(0.3)
    assert not marker.exists()


def test_a_client_in_another_workspace_or_session_is_not_used(tmux, tmp_path):
    ws, other = tmp_path / 'ws', tmp_path / 'other'
    ws.mkdir(), other.mkdir()
    out = tmp_path / 'got'
    tmux.session('someone-else', other, *tmux.fake.split(), str(out))
    tmux.wait_for('someone-else', 'claude')
    assert find_existing_tmux_pane(ws, 'claude') is None
    assert find_existing_tmux_pane(ws, 'codex') is None
    # a non-Studio session running the client in the workspace qualifies, on the same checks
    tmux.session('mine', ws, *tmux.fake.split(), str(out))
    tmux.wait_for('mine', 'claude')
    assert find_existing_tmux_pane(ws, 'claude').session_name == 'mine'


def test_a_pane_that_changes_after_it_was_found_gets_nothing(tmux, tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    out, marker = tmp_path / 'got', tmp_path / 'ran'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, 'sh', '-i')                       # a shell where someone started the client
    tmux.wait_for(sess, 'sh')
    tmux.run('send-keys', '-t', sess, f'{tmux.fake} {out}', 'Enter')
    tmux.wait_for(sess, 'claude')
    match = find_existing_tmux_pane(ws, 'claude')
    pid = int(tmux.run('display-message', '-p', '-t', match.pane_target, '#{pane_pid}').stdout)
    subprocess.run(['pkill', '-P', str(pid), '-f', 'fake_client.py'], check=False)     # the client exits
    tmux.wait_for(sess, 'sh')
    with pytest.raises(TmuxPaneUnsafe, match='running sh, not claude'):
        send_prompt_to_tmux_pane(match, f'touch {marker}')
    time.sleep(0.3)
    assert not marker.exists() and received(out, timeout=0.5) == b''
    assert 'arsnt-studio-' not in tmux.run('list-buffers', check=False).stdout


def test_simultaneous_sends_keep_their_own_text(tmux, tmp_path):
    panes = []
    for n in range(4):
        ws = tmp_path / f'ws{n}'
        ws.mkdir()
        out = tmp_path / f'got{n}'
        sess = ad.tmux_session_name(ws, 'claude')
        tmux.session(sess, ws, *tmux.fake.split(), str(out))
        tmux.wait_for(sess, 'claude')
        panes.append((find_existing_tmux_pane(ws, 'claude'), out, f'prompt {n}: ' + 'x' * 2000 + f'\nend {n}'))
    errors = []

    def send(match, text):
        try:
            send_prompt_to_tmux_pane(match, text)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
    threads = [threading.Thread(target=send, args=(m, t)) for m, _, t in panes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    for _, out, text in panes:
        assert received(out) == b'\x1b[200~' + text.replace('\n', '\r').encode() + b'\x1b[201~\r'


@pytest.mark.parametrize('client', ['claude', 'codex', 'agy'])
def test_trust_dialogs_are_recognized_and_ready_screens_are_not(client):
    """The clients' own screens, captured live: the trust dialog each shows in a folder it doesn't trust yet, and
    its prompt after answering once (tests/fixtures/ai_screens)."""
    assert ad.screen_dialog((SCREENS / f'{client}-trust.txt').read_text())
    assert ad.screen_dialog((SCREENS / f'{client}-ready.txt').read_text()) is None


def test_a_client_on_its_trust_dialog_gets_nothing(tmux, tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    out = tmp_path / 'got'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, *tmux.fake.split(), str(out), 'dialog', str(SCREENS / 'claude-trust.txt'))
    tmux.wait_for(sess, 'claude')
    match = find_existing_tmux_pane(ws, 'claude')
    end = time.monotonic() + 5
    while 'enter to confirm' not in tmux.run('capture-pane', '-p', '-t', sess).stdout and time.monotonic() < end:
        time.sleep(0.05)
    with pytest.raises(TmuxPaneUnsafe, match=f'waiting on a dialog.*tmux attach -t {sess}'):
        send_prompt_to_tmux_pane(match, 'hello')
    assert received(out, timeout=0.6) == b''                        # neither the text nor Enter
    assert 'arsnt-studio-' not in tmux.run('list-buffers', check=False).stdout


def test_a_dialog_drawn_after_the_paste_gets_no_enter(tmux, tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    out = tmp_path / 'got'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, *tmux.fake.split(), str(out), 'dialog-on-paste', str(SCREENS / 'codex-trust.txt'))
    tmux.wait_for(sess, 'claude')
    match = find_existing_tmux_pane(ws, 'claude')
    with pytest.raises(TmuxPaneUnsafe, match='waiting on a dialog'):
        send_prompt_to_tmux_pane(match, 'hello')
    assert received(out) == b'\x1b[200~hello\x1b[201~'             # the paste arrived, Enter did not


@pytest.mark.parametrize('screen', ['codex-sign-in', 'claude-sign-in', 'claude-first-run'])
def test_sign_in_and_first_run_screens_are_dialogs(screen):
    """A client showing its sign-in or first-run screen (signed out: Codex CLI 0.174.0, Claude Code 2.1.346) is on a
    dialog: a pasted prompt and Enter would choose an option (#56)."""
    assert ad.screen_dialog((SCREENS / f'{screen}.txt').read_text())


def test_a_client_on_its_sign_in_screen_gets_nothing(tmux, tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    out = tmp_path / 'got'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, *tmux.fake.split(), str(out), 'dialog', str(SCREENS / 'claude-sign-in.txt'))
    tmux.wait_for(sess, 'claude')
    match = find_existing_tmux_pane(ws, 'claude')
    end = time.monotonic() + 5
    while 'Select login method' not in tmux.run('capture-pane', '-p', '-t', sess).stdout and time.monotonic() < end:
        time.sleep(0.05)
    with pytest.raises(TmuxPaneUnsafe, match='waiting on a dialog'):
        send_prompt_to_tmux_pane(match, 'hello')
    assert received(out, timeout=0.6) == b''


def sign_in_launch(ws, monkeypatch, tmux):
    """build_sign_in_launch with the terminal emulator replaced by a recorder (what would be run, not a window)."""
    monkeypatch.setattr(ad, 'build_terminal_launch', lambda command, wd: ('terminal', command))
    return ad.build_sign_in_launch([*tmux.fake.split(), str(ws.parent / 'sign-in-got')], ws, 'claude')


def windows(tmux, sess):
    return tmux.run('list-windows', '-t', f'={sess}', '-F', '#{pane_current_command}').stdout.split()


def test_sign_in_with_no_session_starts_one_running_the_client(tmux, tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    ws.mkdir()
    program, args, sess = sign_in_launch(ws, monkeypatch, tmux)
    assert sess == ad.tmux_session_name(ws, 'claude')
    assert args[1:6] == ['new-session', '-A', '-s', sess, '-c'] and args[7:9] == tmux.fake.split()


def test_sign_in_attaches_to_a_session_already_running_the_client(tmux, tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    ws.mkdir()
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, *tmux.fake.split(), str(tmp_path / 'got'))
    tmux.wait_for(sess, 'claude')
    _program, args, got = sign_in_launch(ws, monkeypatch, tmux)
    assert got == sess and args[1:] == ['attach-session', '-t', f'={sess}']
    assert windows(tmux, sess) == ['claude']                         # no second client started


def test_sign_in_starts_the_client_in_a_session_left_with_a_shell(tmux, tmp_path, monkeypatch):
    """new-session -A would only attach to the shell and ignore the command: the client gets a new window."""
    ws = tmp_path / 'ws'
    ws.mkdir()
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, 'sh')
    tmux.wait_for(sess, 'sh')
    _program, args, got = sign_in_launch(ws, monkeypatch, tmux)
    assert got == sess and args[1:] == ['attach-session', '-t', f'={sess}']
    end = time.monotonic() + 5
    while 'claude' not in windows(tmux, sess) and time.monotonic() < end:
        time.sleep(0.05)
    assert sorted(windows(tmux, sess)) == ['claude', 'sh']
    rows = tmux.run('list-windows', '-t', f'={sess}', '-F',
                    '#{window_active} #{pane_current_command} #{pane_current_path}').stdout.split('\n')
    active = next(r.split(' ', 2) for r in rows if r.startswith('1 '))   # the window the terminal will show
    assert active[1] == 'claude' and Path(active[2]).resolve() == ws.resolve()


def test_the_prompt_reaches_the_client_as_given(tmux, tmp_path):
    """Not trimmed on the way (#59): the paste holds exactly the text, its spaces and last newline included."""
    ws = tmp_path / 'ws'
    ws.mkdir()
    out = tmp_path / 'got'
    sess = ad.tmux_session_name(ws, 'claude')
    tmux.session(sess, ws, *tmux.fake.split(), str(out))
    tmux.wait_for(sess, 'claude')
    send_prompt_to_tmux_pane(find_existing_tmux_pane(ws, 'claude'), '  indented\nlast\n')
    assert received(out) == b'\x1b[200~  indented\rlast\r\x1b[201~\r'


def test_two_terminals_of_the_client_in_the_workspace_get_nothing(tmux, tmp_path):
    """Two conversations here, neither Studio's own: Studio doesn't pick one (#59)."""
    ws = tmp_path / 'ws'
    ws.mkdir()
    outs = [tmp_path / 'got-a', tmp_path / 'got-b']
    for name, out in zip(('spe1-chat', 'spe9-chat'), outs):
        tmux.session(name, ws, *tmux.fake.split(), str(out))
        tmux.wait_for(name, 'claude')
    with pytest.raises(TmuxPaneUnsafe, match='2 terminals run claude in this workspace.*does not guess'):
        find_existing_tmux_pane(ws, 'claude')
    # Studio's own session plus another: its own is the one it started, so it is used
    sess = ad.tmux_session_name(ws, 'claude')
    own = tmp_path / 'got-own'
    tmux.session(sess, ws, *tmux.fake.split(), str(own))
    tmux.wait_for(sess, 'claude')
    assert find_existing_tmux_pane(ws, 'claude').session_name == sess
    # two clients inside Studio's own session (a second window): refused as well
    tmux.run('new-window', '-t', f'={sess}', '-c', str(ws), *tmux.fake.split(), str(tmp_path / 'got-own2'))
    time.sleep(0.5)
    with pytest.raises(TmuxPaneUnsafe, match='2 terminals run claude'):
        find_existing_tmux_pane(ws, 'claude')
    assert not any(o.exists() and o.read_bytes() for o in outs)
