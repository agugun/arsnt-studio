import json
import sqlite3
import subprocess
import pytest
from arsnt_studio import backend
from pathlib import Path
from arsnt_studio.backend import (Connection, StudyReader, parse_inventory, parse_resinsight, readonly,
                                  study_folder)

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


@pytest.mark.parametrize('version', [0, 24, 30])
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


FIXTURES = Path(__file__).parent / 'fixtures'


def core_contract(ws, name='contract-1-schema-25.json', **changes):
    """A real `arsnt contract --json` (captured from Core, agugun/arsnt#325; the default at schema 25, #76), pointed
    at this workspace."""
    text = (FIXTURES / name).read_text().replace('{workspace}/opm.db', str(ws.database))
    data = json.loads(text.replace('{workspace}/arsnt.toml', str(ws.config)))
    for key, value in changes.items():
        if key.startswith('ws_'):
            data['workspace'][key[3:]] = value
        elif key == 'no_workspace':
            data['workspace'] = None
        else:
            data[key] = value
    return data


def older_core(ws, name, **changes):
    """A recording from a Core before schema 25, read as if at Studio's schema: for a test of what that Core lacks
    (a command or an option), which a real one would never reach, being refused for its schema first (#76)."""
    return core_contract(ws, name, schema=backend.SCHEMA_VERSION, **changes)


def fake_core(monkeypatch, payload=None, returncode=0, stderr=''):
    calls = []
    monkeypatch.setattr(backend.shutil, 'which', lambda _: '/test/arsnt')

    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, returncode,
                                           stdout='' if payload is None else json.dumps(payload), stderr=stderr)
    monkeypatch.setattr(backend.subprocess, 'run', run)
    return calls


@pytest.mark.parametrize('schema_by', ['1.1.0', '1.1.1', '1.2.0', None])
def test_schema_by_is_not_compared(workspace, schema_by):
    """schema_by is the release that last migrated the schema: a 1.1.0 workspace upgraded to 1.1.1 keeps 1.1.0."""
    with sqlite3.connect(workspace.database) as con:
        con.execute('DELETE FROM arsnt_meta')
        if schema_by:
            con.execute("INSERT INTO arsnt_meta VALUES ('schema_by', ?)", (schema_by,))
    assert StudyReader(workspace).list_studies()[0]['name'] == 'SPE1'


def test_cli_checked_by_contract_not_version(workspace, monkeypatch):
    calls = fake_core(monkeypatch, core_contract(workspace))
    reader = StudyReader(workspace)
    program, args = reader.inventory_command('SPE1')
    assert program == '/test/arsnt' and args[-3:] == ['show', 'SPE1', '--json']
    assert calls == [['/test/arsnt', '--config', str(workspace.config), 'contract', '--json']]
    assert reader.contract['contract'] == 1


@pytest.mark.parametrize('line', ['arsnt 1.1.1', 'arsnt 1.2.0 (main, 3 commits after v1.2.0, abc1234)'])
def test_any_version_line_with_a_supported_contract(workspace, monkeypatch, line):
    fake_core(monkeypatch, core_contract(workspace, version_line=line, arsnt=line.split()[1]))
    assert StudyReader(workspace).inventory_command('SPE1')[0] == '/test/arsnt'


def test_core_without_contract_command(workspace, monkeypatch):
    """The real answer of ARSNT 1.1.0, which has no `arsnt contract`."""
    stderr = (FIXTURES / 'contract-missing-1.1.0.stderr').read_text()
    fake_core(monkeypatch, None, 2, stderr)
    with pytest.raises(ValueError, match='no `arsnt contract`.*1.2.0 or later'):
        StudyReader(workspace).inventory_command('SPE1')


@pytest.mark.parametrize('changes, message', [
    ({'contract': 2}, 'has contract 2; this Studio supports contract 1'),
    ({'contract': '1'}, 'has contract 1; this Studio supports'),
    ({'schema': 30}, 'uses database schema 30; this Studio reads schemas 25, 26, 27, 28 and 29'),
    ({'no_workspace': True}, 'did not report this workspace'),
    ({'ws_database': '/elsewhere/opm.db'}, 'read a different database'),
])
def test_unsupported_contract_is_refused(workspace, monkeypatch, changes, message):
    fake_core(monkeypatch, core_contract(workspace, **changes))
    before = workspace.database.read_bytes()
    with pytest.raises(ValueError, match=message):
        StudyReader(workspace).inventory_command('SPE1')
    assert workspace.database.read_bytes() == before


def test_schema_27_real_recording_matches_database(workspace, monkeypatch):
    # The contract is recorded from the actual Core CLI; this board fixture
    # intentionally models only the columns Studio reads.
    with sqlite3.connect(workspace.database) as con:
        con.execute('PRAGMA user_version = 27')
    before = workspace.database.read_bytes()
    payload = core_contract(workspace, 'contract-1-schema-27.json')
    calls = fake_core(monkeypatch, payload)
    reader = StudyReader(workspace)
    assert reader.inventory_command('SPE1')[0] == '/test/arsnt'
    assert reader.contract == payload
    assert len(calls) == 1 and calls[0][-2:] == ['contract', '--json']
    assert reader.snapshot(1)['study']['name'] == 'SPE1'
    assert workspace.database.read_bytes() == before


def test_schema_29_real_recording_matches_database(workspace, monkeypatch):
    with sqlite3.connect(workspace.database) as con:
        con.execute('PRAGMA user_version = 29')
    before = workspace.database.read_bytes()
    payload = core_contract(workspace, 'contract-1-schema-29.json')
    calls = fake_core(monkeypatch, payload)
    reader = StudyReader(workspace)
    assert reader.inventory_command('SPE1')[0] == '/test/arsnt'
    assert reader.contract == payload
    assert len(calls) == 1 and calls[0][-2:] == ['contract', '--json']
    assert reader.snapshot(1)['study']['name'] == 'SPE1'
    assert workspace.database.read_bytes() == before


def test_pending_schema_27_upgrade_refused_with_actual_recovery(workspace, monkeypatch):
    with sqlite3.connect(workspace.database) as con:
        con.execute('PRAGMA user_version = 26')
    before = workspace.database.read_bytes()
    payload = core_contract(workspace, 'contract-1-upgrade-schema-27.json')
    calls = fake_core(monkeypatch, payload, 2)
    with pytest.raises(ValueError, match='upgrades it to schema 27.*backing it up first'):
        StudyReader(workspace).inventory_command('SPE1')
    assert len(calls) == 1 and calls[0][-2:] == ['contract', '--json']
    assert workspace.database.read_bytes() == before


def test_pending_upgrade_shows_cores_recovery(workspace, monkeypatch):
    """The real answer of Core for a database with a pending migration (exit 2): Studio stops with its message."""
    payload = core_contract(workspace, 'contract-1-upgrade-schema-25.json')
    fake_core(monkeypatch, payload, 2)
    before = workspace.database.read_bytes()
    with pytest.raises(ValueError, match='backing it up first. To do it now: `arsnt --config'):
        StudyReader(workspace).inventory_command('SPE1')
    assert workspace.database.read_bytes() == before


@pytest.mark.parametrize('state', ['newer', 'missing', 'unsupported', 'unreadable'])
def test_every_workspace_state_but_current_is_refused(workspace, monkeypatch, state):
    fake_core(monkeypatch, core_contract(workspace, ws_state=state, ws_message=f'Core says {state}.'), 2)
    with pytest.raises(ValueError, match=f'Core says {state}.'):
        StudyReader(workspace).inventory_command('SPE1')


def test_unreadable_contract_output(workspace, monkeypatch):
    fake_core(monkeypatch, None, 1, 'Traceback: boom')
    with pytest.raises(ValueError, match=r'Unable to read the ARSNT contract \(exit 1\): Traceback: boom'):
        StudyReader(workspace).inventory_command('SPE1')


def test_inventory_refuses_changed_workspace_paths(workspace, monkeypatch):
    calls = fake_core(monkeypatch, core_contract(workspace))
    new_store = workspace.file_store.with_name('other-store')
    new_store.mkdir()
    workspace.config.write_text(workspace.config.read_text().replace(str(workspace.file_store), str(new_store)))
    with pytest.raises(ValueError, match='Workspace storage paths changed'):
        StudyReader(workspace).inventory_command('SPE1')
    assert calls == []


@pytest.mark.parametrize('stdout, code, expected', [
    ('{"ok": true, "pid": 1, "spoken_summary": "Opened run 3."}', 0, (True, 'Opened run 3.')),
    ('{"ok": false, "spoken_summary": "Nothing to open: no study named Nope."}', 2,
     (False, 'Nothing to open: no study named Nope.')),
    ('not json', 1, (False, 'not json')),
    ('', 1, (False, 'ARSNT exited with 1.')),
])
def test_parse_resinsight(stdout, code, expected):
    assert parse_resinsight(stdout, code) == expected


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


# ---------------------------------------------------------------- #71: what the engineer was shown, when declared

def test_the_options_are_used_only_once_core_declares_them(workspace, monkeypatch):
    """Core's real contract before agugun/arsnt#339 and now: the options declared only after."""
    from arsnt_studio.backend import declared
    old, new = older_core(workspace, 'contract-1-current.json'), core_contract(workspace)
    assert old['contract'] == new['contract'] == 1
    for command, option in (('review approve', '--qc-report'), ('review reject', '--submitted'),
                            ('review accept-init', '--view-sha256'), ('review reject-init', '--view-sha256')):
        assert declared(new, command, option) and not declared(old, command, option)
    assert not declared(new, 'review approve', '--qc') and not declared(None, 'review approve', '--qc-report')
    shown = {'qc_report': 23, 'submitted': '2026-12-15 10:00:00.123456'}
    fake_core(monkeypatch, new)
    reader = StudyReader(workspace)
    _, args = reader.review_decision_command('Model QC', 'fluid', 3, 'approve', shown=shown)
    assert args[-4:] == ['--qc-report', '23', '--submitted', '2026-12-15 10:00:00.123456']
    assert "--submitted '2026-12-15 10:00:00.123456'" in reader.review_decision_shell_command(
        'Model QC', 'fluid', 3, 'reject', comment='Psat high', shown=shown)
    _, args = reader.review_decision_command('Initial state', 'deck', 4, 'accept-init', shown={'view_sha256': 'ab12'})
    assert args[-2:] == ['--view-sha256', 'ab12']
    fake_core(monkeypatch, old)          # a Core from before: Studio records no decision through it (#71 review)
    reader = StudyReader(workspace)
    with pytest.raises(ValueError, match='update ARSNT Core'):
        reader.review_decision_command('Model QC', 'fluid', 3, 'approve', shown=shown)
    assert reader.review_decision_shell_command('Model QC', 'fluid', 3, 'approve', shown=shown).endswith(
        'review approve fluid 3')                       # the copied command as before: Core shows what it decides on
    _, args = reader.review_decision_command('Model QC', 'fluid', 3, 'approve')    # nothing shown: nothing to require
    assert args[-2:] == ['fluid', '3']


def test_copying_reads_the_contract_again(workspace, monkeypatch):
    """Core upgraded while Studio runs: the copied command carries the options Core now declares (#71 review)."""
    shown = {'qc_report': 23, 'submitted': '2026-12-15 10:00:00.123456'}
    fake_core(monkeypatch, older_core(workspace, 'contract-1-current.json'))   # before agugun/arsnt#339
    reader = StudyReader(workspace)
    reader.review_decision_command('Model QC', 'fluid', 3, 'approve')      # the contract read once
    fake_core(monkeypatch, core_contract(workspace))                       # Core upgraded
    assert '--qc-report' not in reader.review_decision_shell_command('Model QC', 'fluid', 3, 'approve', shown=shown)
    assert '--qc-report 23' in reader.review_decision_shell_command('Model QC', 'fluid', 3, 'approve', shown=shown,
                                                                    fresh=True)


def test_the_shown_options_are_never_passed_empty_or_misplaced(workspace):
    connection = StudyReader(workspace).connection
    args = connection.review_decision_args('Model QC', 'fluid', 3, 'approve', shown={'qc_report': 23, 'submitted': ' '})
    assert args[-2:] == ['--qc-report', '23']
    with pytest.raises(ValueError, match='Unsupported option'):
        connection.review_decision_args('Initial state', 'deck', 4, 'accept-init', shown={'qc_report': 23})
