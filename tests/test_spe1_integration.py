"""Opt-in comparison with the installed CLI and a disposable SPE1 workspace."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from arsnt_studio.backend import Connection, StudyReader, parse_inventory, readonly


@pytest.fixture
def spe1_workspace():
    config = os.environ.get('ARSNT_STUDIO_SPE1_CONFIG')
    if not config:
        pytest.skip('set ARSNT_STUDIO_SPE1_CONFIG to the disposable workspace from the S02 handover')
    return Connection.load(Path(config))


@pytest.mark.real_core          # its installed CLI answers (#85)
def test_real_spe1_adapter_matches_cli(spe1_workspace):
    connection = spe1_workspace
    reader = StudyReader(connection)

    def engineering_records():
        with readonly(connection.database) as con:
            return connection.database.read_bytes(), tuple(con.iterdump())

    def invoke(*args, cli='arsnt'):
        return subprocess.run([cli, '--config', str(connection.config), *args],
                              cwd=connection.working_dir, capture_output=True, text=True, timeout=30)

    before = engineering_records()
    studies = reader.list_studies()
    listing = invoke('study', 'list')
    listing.check_returncode()
    assert [study['name'] for study in studies] == [line.split()[0] for line in listing.stdout.splitlines()]

    for name, exit_code, open_count, waits_on_modeler in [
        ('Loaded', 0, 1, [1, 0]),
        ('Empty', 2, 0, []),
    ]:
        selected = next(study for study in studies if study['name'] == name)
        board = reader.snapshot(selected['id'])
        status = invoke('study', 'status', name, '--json')
        status.check_returncode()
        core = json.loads(status.stdout)
        assert json.loads(board['study']['spec_json']) == core['study']['spec']
        for field in ('id', 'name', 'status', 'folder', 'requirement'):
            assert board['study'][field] == core['study'][field]
        assert board['tasks'] == [{key: task[key] for key in
                                  ('id', 'task', 'status', 'depends_on', 'note', 'result_json')}
                                  for task in core['tasks']]
        assert board['requests'] == [{key: req[key] for key in
                                     ('id', 'from_task', 'to_task', 'kind', 'message', 'status')}
                                     for req in core['open_requests']]
        assert len(board['requests']) == open_count
        assert board['open_feedback'] == core['open_feedback']
        assert [row['waits_on_modeler'] for row in board['open_feedback']] == waits_on_modeler

        executable, command = reader.inventory_command(name)
        output = subprocess.run([executable, *command], cwd=connection.working_dir,
                                capture_output=True, text=True, timeout=30)
        direct = invoke('data', 'show', name, '--json')
        assert output.returncode == direct.returncode == exit_code
        inventory = parse_inventory(output.stdout, output.returncode)
        assert inventory == json.loads(direct.stdout)
        assert len(inventory['ready']) == 4
        assert all(ready == (exit_code == 0) for ready in inventory['ready'].values())
        assert inventory['datasets']['deck']['rows'] == (64 if exit_code == 0 else 0)

    assert engineering_records() == before


@pytest.mark.real_core          # its installed CLI answers (#85)
def test_real_spe1_raw_inbox_stays_separate(spe1_workspace):
    connection = spe1_workspace
    reader = StudyReader(connection)

    def records():
        with readonly(connection.database) as con:
            return connection.database.read_bytes(), tuple(con.iterdump())

    before = records()
    executable, args = reader.inventory_command('Loaded', raw_inbox=True)
    check = subprocess.run([executable, *args], cwd=connection.working_dir, capture_output=True, text=True, timeout=30)
    assert check.returncode == 2
    raw = parse_inventory(check.stdout, check.returncode, raw_inbox=True)
    assert raw['ready'] == dict.fromkeys(('fluid', 'geo', 'res', 'well'), False)
    assert {issue['modeler'] for issue in raw['issues']} == {'data', 'fluid', 'geo', 'res', 'well'}
    assert raw['decks'] == ['SPE1CASE1.DATA']

    executable, args = reader.inventory_command('Loaded')
    show = subprocess.run([executable, *args], cwd=connection.working_dir, capture_output=True, text=True, timeout=30)
    assert show.returncode == 0
    inventory = parse_inventory(show.stdout, show.returncode)
    assert inventory['ready'] == dict.fromkeys(('fluid', 'geo', 'res', 'well'), True)
    assert inventory['datasets']['deck']['rows'] == 64
    assert records() == before
