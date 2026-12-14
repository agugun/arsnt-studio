"""Core's reviewer server in a client's own config: Studio sends nothing to that client and starts none (#59).

Core tells a reviewer to add `opm-reviewer` (`arsnt-data --profile reviewer`) to their own client config. Every
session of that client then has the approve and reject tools, including a session Studio would send evidence to.
"""
import json
import sys

import pytest

from arsnt_studio.ai_dispatch import reviewer_server_config

REVIEWER = {'command': '/opt/arsnt/bin/arsnt-data', 'args': ['--profile', 'reviewer', '--config', '/ws/arsnt.toml']}
AGENT = {'command': '/opt/arsnt/bin/arsnt-data', 'args': ['--profile', 'data', '--config', '/ws/arsnt.toml']}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.mark.parametrize('client, relpath, text', [
    ('claude', '.claude.json', json.dumps({'mcpServers': {'opm-reviewer': REVIEWER}})),
    ('claude', '.claude.json', json.dumps({'mcpServers': {'review': REVIEWER}})),          # renamed: by its args
    ('codex', '.codex/config.toml', '[mcp_servers.opm-reviewer]\ncommand = "arsnt-data"\n'
                                    'args = ["--profile", "reviewer"]\n'),
    ('codex', '.codex/config.toml', '[mcp_servers.mine]\ncommand = "arsnt-data"\nargs = ["--profile=reviewer"]\n'),
    ('antigravity', '.gemini/config/mcp_config.json', json.dumps({'mcpServers': {'opm-reviewer': REVIEWER}})),
    ('antigravity', '.gemini/antigravity-cli/settings.json', json.dumps({'mcpServers': {'r': REVIEWER}})),
    ('codex', '.codex/config.toml', 'not toml [[[ but mentions opm-reviewer'),          # unreadable: by its text
])
def test_the_reviewer_in_a_user_config_is_found_and_named(own_home, tmp_path, client, relpath, text):
    path = write(own_home / relpath, text)
    why = reviewer_server_config(client, tmp_path / 'ws')
    assert why and str(path) in why and 'approve and reject' in why and 'sends nothing' in why


def test_the_agents_servers_an_empty_file_or_another_client_are_not_the_reviewer(own_home, tmp_path):
    write(own_home / '.claude.json', json.dumps({'mcpServers': {'opm-data-data': AGENT}}))
    write(own_home / '.codex/config.toml', '[mcp_servers.opm-data-data]\ncommand = "arsnt-data"\n'
                                           'args = ["--profile", "data"]\n')
    write(own_home / '.gemini/config/mcp_config.json', '')            # as Antigravity leaves it
    for client in ('claude', 'codex', 'antigravity'):
        assert reviewer_server_config(client, tmp_path / 'ws') is None
    write(own_home / '.gemini/config/mcp_config.json', json.dumps({'mcpServers': {'opm-reviewer': REVIEWER}}))
    assert reviewer_server_config('codex', tmp_path / 'ws') is None    # Antigravity's file: not Codex's sessions
    assert reviewer_server_config('antigravity', tmp_path / 'ws')


def test_claude_local_scope_counts_only_for_this_workspace(own_home, tmp_path):
    ws, other = tmp_path / 'ws', tmp_path / 'other'
    write(own_home / '.claude.json', json.dumps({'projects': {str(other): {'mcpServers': {'opm-reviewer': REVIEWER}}}}))
    assert reviewer_server_config('claude', ws) is None
    write(own_home / '.claude.json', json.dumps({'projects': {str(ws): {'mcpServers': {'opm-reviewer': REVIEWER}}}}))
    assert reviewer_server_config('claude', ws)
    assert reviewer_server_config('claude', ws / 'studies' / 'SPE1')        # a folder inside the project too


def test_codex_home_and_the_workspace_config_are_read(own_home, tmp_path, monkeypatch):
    ws = tmp_path / 'ws'
    elsewhere = tmp_path / 'codex-home'
    write(elsewhere / 'config.toml', '[mcp_servers.opm-reviewer]\ncommand = "x"\n')
    assert reviewer_server_config('codex', ws) is None
    monkeypatch.setenv('CODEX_HOME', str(elsewhere))
    assert str(elsewhere / 'config.toml') in reviewer_server_config('codex', ws)
    monkeypatch.delenv('CODEX_HOME')
    path = write(ws / '.mcp.json', json.dumps({'mcpServers': {'opm-reviewer': REVIEWER}}))   # hand-edited
    assert str(path) in reviewer_server_config('claude', ws)
