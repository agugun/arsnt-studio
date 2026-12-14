import json
import sqlite3
import subprocess
import pytest
from arsnt_studio import backend
from arsnt_studio.backend import Connection, StudyReader, readonly, study_folder, parse_inventory

def test_board_and_scope(workspace):
    reader=StudyReader(workspace); assert reader.list_studies()[0]['name']=='SPE1'
    snapshot=reader.snapshot(1); assert [x['task'] for x in snapshot['tasks']]==['data','fluid']
    assert len(snapshot['requests'])==1 and len(snapshot['events'])==1
    assert study_folder(workspace,snapshot['study']['folder']).name=='SPE1'

def test_database_readonly(workspace):
    before=workspace.database.read_bytes()
    with readonly(workspace.database) as con:
        with pytest.raises(sqlite3.OperationalError): con.execute('DELETE FROM studies')
    assert workspace.database.read_bytes()==before

def test_missing_database_not_created(tmp_path):
    path=tmp_path/'missing.db'
    with pytest.raises(FileNotFoundError):
        with readonly(path): pass
    assert not path.exists()

def test_path_escape(workspace,tmp_path):
    with pytest.raises(ValueError): study_folder(workspace,str(tmp_path))
    link=workspace.file_store/'studies'/'escape'; link.symlink_to(tmp_path,target_is_directory=True)
    with pytest.raises(ValueError): study_folder(workspace,str(link))

def test_inventory_exit_two_valid():
    value={'ready':{'fluid':False},'issues':[], 'datasets':{},'all_ready':False}
    assert parse_inventory(json.dumps(value),2)==value
    with pytest.raises(ValueError): parse_inventory('{}',2)
    with pytest.raises(ValueError): parse_inventory(json.dumps(value),1)

def test_cli_args(workspace):
    assert workspace.inventory_args('SPE1')[-4:]==['data','show','SPE1','--json']
    assert workspace.inventory_args('SPE1', raw_inbox=True)[-4:] == ['data', 'check', 'SPE1', '--json']
    with pytest.raises(ValueError): workspace.inventory_args('--help')

def test_study_missing(workspace):
    with pytest.raises(ValueError): StudyReader(workspace).snapshot(100)


@pytest.mark.parametrize('version', [0, 23, 25])
def test_unsupported_schema_is_unchanged(workspace, version):
    with sqlite3.connect(workspace.database) as con:
        con.execute(f'PRAGMA user_version = {version}')
    before = workspace.database.read_bytes()
    reader = StudyReader(workspace)
    with pytest.raises(ValueError, match=f'Unsupported ARSNT database schema {version}'):
        reader.list_studies()
    with pytest.raises(ValueError, match=f'Unsupported ARSNT database schema {version}'):
        reader.snapshot(1)
    assert workspace.database.read_bytes() == before


def test_unverified_database_version(workspace):
    with sqlite3.connect(workspace.database) as con:
        con.execute("UPDATE arsnt_meta SET value='1.1.1' WHERE key='schema_by'")
    with pytest.raises(ValueError, match=r'Unsupported ARSNT database version \(1\.1\.1\)'):
        StudyReader(workspace).list_studies()


@pytest.mark.parametrize('cli_version', ['arsnt 1.1.1', 'arsnt 1.1.0 (main, 3 commits after v1.1.0)'])
def test_unverified_cli_version(workspace, monkeypatch, cli_version):
    executable = workspace.working_dir / 'arsnt'
    monkeypatch.setattr(backend.shutil, 'which', lambda _: str(executable))

    def version(command, **_):
        assert command == [str(executable), '--version']
        return subprocess.CompletedProcess(command, 0, stdout=cli_version)

    monkeypatch.setattr(backend.subprocess, 'run', version)
    with pytest.raises(ValueError, match='Unsupported ARSNT CLI'):
        StudyReader(workspace).inventory_command('SPE1')


def test_compatible_cli_refuses_workspace_with_pending_migrations(workspace, monkeypatch):
    monkeypatch.setattr(backend.shutil, 'which', lambda _: '/test/arsnt')
    monkeypatch.setattr(backend.subprocess, 'run', lambda *_, **__: subprocess.CompletedProcess(
        [], 0, stdout='arsnt 1.1.0\n'))
    before = workspace.database.read_bytes()
    with pytest.raises(ValueError, match='pending migrations or is incomplete'):
        StudyReader(workspace).inventory_command('SPE1')
    assert workspace.database.read_bytes() == before


def test_inventory_refuses_changed_workspace_paths(workspace, monkeypatch):
    monkeypatch.setattr(backend.shutil, 'which', lambda _: '/test/arsnt')
    monkeypatch.setattr(backend.subprocess, 'run', lambda *_, **__: subprocess.CompletedProcess(
        [], 0, stdout='arsnt 1.1.0\n'))
    new_store = workspace.file_store.with_name('other-store')
    new_store.mkdir()
    workspace.config.write_text(workspace.config.read_text().replace(str(workspace.file_store), str(new_store)))
    with pytest.raises(ValueError, match='Workspace storage paths changed'):
        StudyReader(workspace).inventory_command('SPE1')


@pytest.mark.parametrize('changed', [
    {'datasets': {'deck': 12}},
    {'datasets': {'deck': {'rows': '12'}}},
    {'issues': ['unstructured']},
    {'ready': {'fluid': 'unknown'}},
    {'all_ready': True},
])
def test_inventory_rejects_malformed_payload(changed):
    payload = {'ready': {'fluid': False}, 'issues': [], 'datasets': {}, 'all_ready': False}
    payload.update(changed)
    with pytest.raises(ValueError, match='Unsupported ARSNT inventory response'):
        parse_inventory(json.dumps(payload), 2)


def test_inbox_requires_check_only_payload():
    payload = {'ready': {'fluid': False}, 'issues': [], 'datasets': {}, 'all_ready': False}
    for flag in (True, None):
        payload['loaded'] = flag
        with pytest.raises(ValueError, match='did not identify this response as an inbox check'):
            parse_inventory(json.dumps(payload), 2, raw_inbox=True)
    payload['loaded'] = False
    assert parse_inventory(json.dumps(payload), 2, raw_inbox=True) == payload
    with pytest.raises(ValueError, match='did not return a loaded inventory response'):
        parse_inventory(json.dumps(payload), 2)


def test_review_cli_argument_validation(workspace):
    reader = StudyReader(workspace)
    assert workspace.review_comment_args('geo', 102, 'Check tops', item='TopRes', severity='question') == [
        '--config', str(workspace.config), 'review', 'comment', 'geo', '102', 'Check tops',
        '--severity', 'question', '--item', 'TopRes',
    ]
    assert workspace.review_reply_args(7, 'Confirmed') == [
        '--config', str(workspace.config), 'review', 'thread', '7', '--reply', 'Confirmed',
    ]
    cmd = reader.review_decision_shell_command('Model QC', 'geo', 102, 'approve', comment='Looks good')
    assert 'review approve geo 102 --comment' in cmd
    init_cmd = reader.review_decision_shell_command('Initial state', 'deck', 10, 'reject-init', comment='Check OWC')
    assert 'review reject-init 10 --comment' in init_cmd
    wb_cmd = reader.review_workbench_shell_command('geo', 102)
    assert 'review open geo 102' in wb_cmd

    with pytest.raises(ValueError, match='Unsupported model kind'):
        workspace.review_comment_args('bad', 1, 'msg')
    with pytest.raises(ValueError, match='cannot be empty'):
        workspace.review_comment_args('geo', 1, '   ')
    with pytest.raises(ValueError, match='cannot be empty'):
        workspace.review_reply_args(1, '')
    with pytest.raises(ValueError, match='requires a comment'):
        workspace.review_decision_args('Model QC', 'geo', 102, 'reject')
    with pytest.raises(ValueError, match='requires a comment'):
        workspace.review_decision_args('Initial state', 'deck', 10, 'reject-init')
