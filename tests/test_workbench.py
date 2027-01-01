import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, Qt

from arsnt_studio.ai_dispatch import (
    AIClientInfo,
    build_headless_command,
    build_interactive_command,
    build_reusable_terminal_launch,
    detect_clients,
    find_existing_tmux_pane,
    send_prompt_to_tmux_pane,
    tmux_session_name,
)
from arsnt_studio.backend import Connection
from arsnt_studio.plot_canvas import NativePlotCanvas
from arsnt_studio.review_client import ReviewClient
from arsnt_studio.workbench import (
    NativeQCWorkbench,
    WorkbenchServer,
    extract_workbench_url,
    redact_token,
    run_interactive_decision,
)


def test_url_extraction_and_token_redaction():
    link = 'http://127.0.0.1:41234/?version_id=7#token=abc123_XYZ-9'
    banner = json.dumps({'url': link, 'port': 41234, 'kind': 'geo', 'version_id': 7, 'can_decide': True}) + '\r\n'
    url = extract_workbench_url(banner)
    assert url == link
    assert 'abc123_XYZ-9' not in redact_token(banner)
    assert '#token=<redacted>' in redact_token(banner)


@pytest.mark.parametrize('text', [
    # the prose banner of `review open` without --json: no longer scraped (agugun/arsnt#325)
    'Geo review workbench for geo version 7:\n  http://127.0.0.1:41234/?version_id=7#token=abc\n',
    '{"url": "http://127.0.0.1:41234/?version_id=7#tok',               # a line still arriving
    '{"url": "http://example.com:41234/?version_id=7#token=abc"}\n',   # not loopback
    '{"url": "http://127.0.0.1:41234/?version_id=7#token=abc&x=1"}\n', # more than a workbench link
    '["http://127.0.0.1:41234/?version_id=7#token=abc"]\n',
])
def test_url_extraction_takes_only_a_whole_json_workbench_link(text):
    assert extract_workbench_url(text) is None


def test_review_workbench_args_validation(workspace):
    conn = Connection.load(workspace.config)
    args = conn.review_workbench_args('geo', 7, no_open=True, port=0)
    assert args == ['--config', str(conn.config), 'review', 'open', 'geo', '7', '--port', '0', '--no-open']
    assert conn.review_workbench_args('geo', 7, no_open=True, port=0, json_line=True)[-1] == '--json'
    with pytest.raises(ValueError, match='Port'):
        conn.review_workbench_args('geo', 7, port=70000)


def test_resinsight_args_validation(workspace):
    conn = Connection.load(workspace.config)
    assert conn.resinsight_args(study='SPE1') == ['--config', str(conn.config), 'results', 'open', '--json', '--study', 'SPE1']
    assert conn.resinsight_args(run_id=3) == ['--config', str(conn.config), 'results', 'open', '--json', '--run', '3']
    assert conn.resinsight_args(deck_id=5) == ['--config', str(conn.config), 'results', 'open', '--json', '--deck', '5', '--init']
    assert conn.resinsight_args(geo_version_id=2) == ['--config', str(conn.config), 'results', 'open', '--json', '--geo', '2']
    with pytest.raises(ValueError, match='exactly one'):
        conn.resinsight_args()
    with pytest.raises(ValueError, match='exactly one'):
        conn.resinsight_args(run_id=1, deck_id=2)


def test_workflow_action_args_validation(workspace):
    conn = Connection.load(workspace.config)
    cfg = str(conn.config)
    assert conn.workflow_action_args('SPE1', 'data', 'data_load') == ['--config', cfg, 'data', 'load', 'SPE1', '--complete']
    assert conn.workflow_action_args('SPE1', 'geo', 'build') == ['--config', cfg, 'study', 'build', 'geo', 'SPE1', '--complete']
    assert conn.workflow_action_args('SPE1', 'deck', 'build') == ['--config', cfg, 'study', 'build', 'deck', 'SPE1', '--complete']
    assert conn.workflow_action_args('SPE1', 'run', 'run') == [
        '--config', cfg, 'study', 'run', 'SPE1', '--timeout', '2592000']
    assert conn.workflow_action_args('SPE1', 'view', 'report') == ['--config', cfg, 'study', 'report', 'SPE1']
    assert conn.workflow_action_args('SPE1', 'fluid', 'reopen') == ['--config', cfg, 'study', 'task', 'SPE1', 'fluid', 'reopen']
    with pytest.raises(ValueError, match='Unsupported workflow action'):
        conn.workflow_action_args('SPE1', 'run', 'build')
    with pytest.raises(ValueError, match='Unsupported workflow task'):
        conn.workflow_action_args('SPE1', 'unknown', 'reopen')


def test_ai_dispatch_command_builders(tmp_path, monkeypatch):
    assert build_headless_command('claude', '/bin/claude', 'hi') == ('/bin/claude', ['-p', 'hi'])
    assert build_headless_command('claude', '/bin/claude', 'hi', continue_session=True) == (
        '/bin/claude', ['--continue', '-p', 'hi']
    )
    assert build_headless_command('antigravity', '/bin/agy', 'hi', continue_session=True) == (
        '/bin/agy', ['--continue', '-p', 'hi']
    )
    assert build_headless_command('codex', '/bin/codex', 'hi') == ('/bin/codex', ['exec', 'hi'])
    with pytest.raises(ValueError, match='Unsupported AI client'):
        build_headless_command('copilot', '/bin/copilot', 'hi')
    assert build_interactive_command('antigravity', '/bin/agy', 'hi', continue_session=True) == [
        '/bin/agy', '--continue', '-i', 'hi'
    ]
    assert build_interactive_command('claude', '/bin/claude', 'hi') == ['/bin/claude', 'hi']
    with pytest.raises(ValueError, match='empty'):
        build_headless_command('claude', '/bin/claude', '   ')

    # Workspace-configured clients are ordered ahead of unconfigured ones
    (tmp_path / '.agents' / 'agents').mkdir(parents=True)
    monkeypatch.setattr('shutil.which', lambda name: f'/usr/bin/{name}' if name in ('claude', 'agy') else None)
    found = detect_clients(tmp_path)
    assert [c.key for c in found] == ['antigravity', 'claude']
    assert found[0].configured is True
    assert found[1].configured is False


def test_ai_dispatch_tmux_reuse(tmp_path, monkeypatch):
    import subprocess as sp
    import arsnt_studio.ai_dispatch as ad

    sess = tmux_session_name(tmp_path, 'antigravity')
    monkeypatch.setattr(ad, 'tmux_executable', lambda: '/usr/bin/tmux')
    monkeypatch.setattr(
        'shutil.which',
        lambda name: '/usr/bin/gnome-terminal' if name == 'gnome-terminal' else None,
    )

    # Reusable terminal wraps the client in tmux new-session -A -s <session>
    prog, args, returned_sess = build_reusable_terminal_launch(['/bin/agy', '-i', 'hi'], tmp_path, 'antigravity')
    assert prog == '/usr/bin/gnome-terminal'
    assert returned_sess == sess
    assert sess in ' '.join(args)

    # Detecting an existing tmux pane prefers the Studio-managed session, by its stable pane id, and only a pane
    # running the client in the workspace
    fake_out = (
        f'other\t%1\t1\t{tmp_path}\tagy\t0\n'
        f'{sess}\t%2\t1\t{tmp_path}\tagy\t0\n'
    )
    monkeypatch.setattr(
        sp, 'run',
        lambda cmd, **kw: sp.CompletedProcess(cmd, 0, stdout=fake_out, stderr=''),
    )
    match = find_existing_tmux_pane(tmp_path, 'antigravity')
    assert match is not None
    assert (match.pane_target, match.session_name, match.attached) == ('%2', sess, True)
    assert (match.client_key, match.workspace) == ('antigravity', str(tmp_path.resolve()))

    # Sending checks the pane, loads its own buffer, checks again, bracketed-pastes, checks again, presses Enter
    calls = []
    def fake_run(cmd, **kw):
        calls.append((cmd, kw.get('input')))
        out = {'display-message': f'{sess}\t%2\t1\t{tmp_path}\tagy\t0\n', 'capture-pane': '> \n'}.get(cmd[1], b'')
        return sp.CompletedProcess(cmd, 0, stdout=out, stderr=b'' if isinstance(out, bytes) else '')

    monkeypatch.setattr(sp, 'run', fake_run)
    send_prompt_to_tmux_pane(match, 'Focus on well')
    check = ['display-message', 'capture-pane']
    assert [c[0][1] for c in calls] == [*check, 'load-buffer', *check, 'paste-buffer', *check, 'send-keys']
    assert calls[2][1] == b'Focus on well'
    buffer = calls[2][0][3]
    assert buffer.startswith('arsnt-studio-') and calls[5][0][calls[5][0].index('-b') + 1] == buffer
    assert calls[8][0][-3:] == ['-t', '%2', 'Enter']


def test_review_client_rejects_non_loopback():
    with pytest.raises(ValueError, match='127.0.0.1'):
        ReviewClient('http://example.com:8080', 'tok')
    with pytest.raises(ValueError, match='127.0.0.1'):
        ReviewClient.from_workbench_url('http://192.168.1.5:8080/?version_id=1#token=abc')


def test_run_interactive_decision_pty_confirmation(tmp_path):
    script = (
        'import sys\n'
        'assert sys.stdin.isatty(), "expected tty"\n'
        'ans = input("Type \'approve\' to confirm: ").strip()\n'
        'if ans != "approve":\n'
        '    print("Cancelled.")\n'
        '    raise SystemExit(1)\n'
        'print("Approved geo v1.")\n'
    )
    ok, output = run_interactive_decision(
        sys.executable, ['-c', script], tmp_path, 'approve', timeout=10.0,
    )
    assert ok is True
    assert 'Approved geo v1.' in output

    with pytest.raises(ValueError, match='confirmation'):
        run_interactive_decision(sys.executable, ['-c', 'pass'], tmp_path, 'force-yes')


def test_workbench_server_starts_with_pty_and_stops(qtbot, tmp_path):
    script = (
        'import sys, time\n'
        'assert sys.stdin.isatty(), "expected tty for can_decide"\n'
        'print(\'{"url": "http://127.0.0.1:49876/?version_id=5#token=secretTok_42", "port": 49876, \'\n'
        '      \'"kind": "geo", "version_id": 5, "can_decide": true}\', flush=True)\n'
        'time.sleep(30)\n'
    )
    server = WorkbenchServer()
    received = []
    server.ready.connect(lambda url, kind, vid: received.append((url, kind, vid)))
    server.start(sys.executable, ['-c', script], Path(tmp_path), 'geo', 5, timeout=10.0)
    try:
        qtbot.waitUntil(lambda: len(received) == 1, timeout=5000)
        assert received[0] == ('http://127.0.0.1:49876/?version_id=5#token=secretTok_42', 'geo', 5)
        assert server.is_running
    finally:
        server.stop()
    assert not server.is_running


def test_native_plot_canvas_renders_all_trace_types_and_clicks(qtbot):
    canvas = NativePlotCanvas()
    qtbot.addWidget(canvas)
    canvas.resize(640, 420)
    canvas.show()

    figure = {
        'data': [
            {
                'type': 'heatmap',
                'x': [1, 2, 3],
                'y': [1, 2],
                'z': [[0.15, 0.22, None], [0.18, 0.25, 0.20]],
                'colorscale': 'Viridis',
                'colorbar': {'title': {'text': 'PORO'}},
                'meta': {'role': 'layer'},
            },
            {
                'type': 'scatter',
                'x': [1.0, 2.0, 3.0],
                'y': [1.0, 1.5, 2.0],
                'mode': 'lines+markers+text',
                'name': 'Wells',
                'text': ['W1', 'W2', 'W3'],
                'meta': {'role': 'well'},
            },
        ],
        'layout': {
            'title': {'text': 'PORO layer 1'},
            'xaxis': {'title': {'text': 'X (m)'}},
            'yaxis': {'title': {'text': 'Y (m)'}, 'autorange': 'reversed'},
            'shapes': [{'type': 'line', 'x0': 1, 'x1': 3, 'y0': 1.5, 'y1': 1.5,
                        'line': {'color': '#D62728', 'dash': 'dash'}}],
        },
    }
    canvas.set_figure(figure)
    assert canvas.grab().width() == 640

    canvas.set_theme('dark')
    assert canvas.grab().width() == 640

    # Histogram + Box multi-subplot check
    canvas.set_figure({
        'data': [
            {'type': 'histogram', 'x': [0.1, 0.12, 0.15, 0.18, 0.2, 0.21, 0.25], 'xaxis': 'x', 'yaxis': 'y'},
            {'type': 'box', 'y': [10, 20, 30, 40, 50], 'name': 'Zone A', 'xaxis': 'x2', 'yaxis': 'y2'},
        ],
        'layout': {
            'xaxis': {'domain': [0.0, 0.48]},
            'xaxis2': {'domain': [0.52, 1.0]},
            'yaxis': {'domain': [0.0, 1.0]},
            'yaxis2': {'domain': [0.0, 1.0]},
        },
    })
    assert len(canvas._subplots) == 2
    assert canvas.grab().width() == 640

    # Click-to-anchor emission
    canvas.set_figure(figure)
    canvas.grab()
    clicks = []
    canvas.point_clicked.connect(lambda role, pt: clicks.append((role, pt)))
    sp = canvas._subplots[0]
    w2_px = canvas._data_to_px(sp, 2.0, 1.5)
    canvas._emit_click_anchor(sp, QPointF(w2_px.x(), w2_px.y()))
    assert clicks and clicks[0][0] == 'well'
    assert clicks[0][1]['text'] == 'W2'


def test_native_qc_workbench_end_to_end_visualization_and_approval(qtbot):
    state = {
        'status': 'qc_ready',
        'comments': [],
        'decisions': [],
    }
    token = 'test_tok_99'

    class MockCoreHandler(BaseHTTPRequestHandler):
        def _send(self, code, obj):
            raw = json.dumps(obj).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path.startswith('/api/meta'):
                blockers = [c['id'] for c in state['comments'] if c['severity'] == 'change' and c['status'] == 'open']
                self._send(200, {
                    'ok': True,
                    'kind': 'geo',
                    'model_name': 'Spe9Geo',
                    'version': 1,
                    'version_id': 7,
                    'status': state['status'],
                    'views': ['layer_map', 'distributions'],
                    'keywords': ['PORO', 'PERMX'],
                    'grid': [3, 2, 5],
                    'wells': ['W1'],
                    'versions': [{'version_id': 7, 'version': 1, 'status': state['status']}],
                    'findings': [
                        {'area': 'grid', 'check': 'cell_volumes', 'status': 'pass', 'detail': 'All positive'},
                        {'area': 'poro', 'check': 'range', 'status': 'warn', 'detail': 'Layer 5 low'},
                    ],
                    'decision': {
                        'can_decide': True,
                        'status': state['status'],
                        'confirm_text': 'Spe9Geo v1',
                        'blockers': blockers,
                        'open_other': [],
                    },
                })
            elif self.path.startswith('/api/comments'):
                self._send(200, {'ok': True, 'comments': state['comments']})
            else:
                self._send(404, {'ok': False, 'message': 'not found'})

        def do_POST(self):
            length = int(self.headers.get('Content-Length') or 0)
            body = json.loads(self.rfile.read(length) or b'{}')
            if self.path == '/api/view':
                self._send(200, {
                    'ok': True,
                    'spec': body.get('spec'),
                    'figure': {
                        'data': [{
                            'type': 'heatmap',
                            'x': [1, 2, 3], 'y': [1, 2],
                            'z': [[0.1, 0.2, 0.3], [0.15, 0.25, 0.35]],
                            'meta': {'role': 'layer'},
                        }],
                        'layout': {'title': {'text': 'PORO layer 1'}},
                    },
                })
            elif self.path == '/api/comments':
                assert self.headers.get('X-Review-Token') == token
                cid = len(state['comments']) + 1
                state['comments'].append({
                    'id': cid, 'severity': body['severity'], 'status': 'open',
                    'comment': body['comment'], 'reviewer': 'engineer', 'created_at': '2026-12-13',
                    'messages': [],
                })
                self._send(200, {'ok': True, 'feedback': state['comments'][-1]})
            elif self.path == '/api/decide':
                assert self.headers.get('X-Review-Token') == token
                assert body['confirm'] == 'Spe9Geo v1'
                state['status'] = 'approved' if body['action'] == 'approve' else 'rejected'
                state['decisions'].append(body)
                self._send(200, {'ok': True, 'spoken_summary': f"Geo Spe9Geo v1 {state['status']}."})
            else:
                self._send(404, {'ok': False, 'message': 'not found'})

        def log_message(self, *_):
            pass

    srv = HTTPServer(('127.0.0.1', 0), MockCoreHandler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        wb = NativeQCWorkbench()
        qtbot.addWidget(wb)
        wb.resize(1100, 700)
        wb.show()

        client = ReviewClient(f'http://127.0.0.1:{srv.server_address[1]}', token)
        wb.set_active(True)                 # the app's fresh board; decisions need it (#32)
        wb.attach_client(client, 7)

        assert wb.view_combo.currentText() == 'layer_map'
        assert wb.findings_table.rowCount() == 2
        assert '1 pass · 1 warn · 0 fail' in wb.qc_rollup.text()
        assert not wb.approve_btn.isEnabled()

        # Pin a finding and post a note comment (non-blocking)
        wb._on_finding_clicked(1, 0)
        assert 'poro: range' in wb.anchor_label.text()
        wb.severity_combo.setCurrentText('note')
        wb.comment_input.setText('Checked layer 5 porosity distribution')
        wb.post_comment_btn.click()
        assert wb.comments_table.rowCount() == 1

        # Type exact Core confirmation text -> Approve unlocks -> execute native approval
        wb.confirm_input.setText('Spe9Geo v1')
        assert wb.approve_btn.isEnabled()
        wb.approve_btn.click()

        assert state['status'] == 'approved'
        assert len(state['decisions']) == 1
        assert state['decisions'][0]['action'] == 'approve'
        assert '[approved]' in wb.decision_header.text()
        assert not wb.approve_btn.isEnabled()
    finally:
        srv.shutdown()
        srv.server_close()



def test_nothing_recorded_reads_cores_answer():
    from arsnt_studio.workbench import REFUSED_BEFORE_PROMPT, nothing_recorded
    assert nothing_recorded(f'fluid v2: no QC report\n{REFUSED_BEFORE_PROMPT}')
    assert nothing_recorded("... look at it again, then decide; nothing was recorded.")
    assert nothing_recorded("Type 'approve' to confirm: no\nCancelled.")
    assert not nothing_recorded('ARSNT Core decision command timed out.')
    assert not nothing_recorded('Traceback (most recent call last): ... nothing was recorded')
    assert not nothing_recorded('ARSNT exited with -9.')
