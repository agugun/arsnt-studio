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
sys.stdout.write('\\033[?2004h'); sys.stdout.flush()       # bracketed paste on, as the real clients do
tty.setraw(0)
while True:
    data = os.read(0, 4096)
    if not data:
        break
    out.write(data)
'''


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

    def session(name, cwd, *command):
        run('new-session', '-d', '-s', name, '-x', '200', '-y', '50', '-c', str(cwd), *command)

    def wait_for(name, command, timeout=5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = run('display-message', '-p', '-t', name, '#{pane_current_command}', check=False)
            if r.stdout.strip() == command:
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
