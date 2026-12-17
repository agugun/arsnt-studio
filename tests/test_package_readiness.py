"""Data Readiness for studies loaded from an agugun/arsnt#329 deck-extract package, and for incomplete data.

The fixtures are Core's real `data show --json` and `data check --json` (with exit codes) for three studies in a
disposable workspace, paths replaced by {workspace}:

- pkg: an SPE9 package loaded from the inbox, plus a stray notes.txt. All modelers ready; partial coverage
  (passthrough keywords, verbatim schedule) and the derived-data provenance are Core warnings.
- bad: the same package with one table edited after export. Core refuses it with a required issue.
- inc: an inbox with an unreadable wells file only. Every modeler not ready.

Studio must show every Core finding, grouped by modeler, with Core's readiness, and invent nothing.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from arsnt_studio.app import DataObservation
from arsnt_studio.backend import Connection, StudyReader, parse_inventory

FIXTURES = Path(__file__).parent / 'fixtures' / 'readiness'
CASES = [(case, kind) for case in ('pkg', 'bad', 'inc') for kind in ('show', 'check')]


def fixture(case, kind):
    data = json.loads((FIXTURES / f'{case}-{kind}.json').read_text())
    return json.dumps(data['stdout']), data['returncode']


def rendered(view):
    readiness = {view.readiness.item(r, 0).text(): view.readiness.item(r, 1).text()
                 for r in range(view.readiness.rowCount())}
    findings = []
    for g in range(view.findings.topLevelItemCount()):
        group = view.findings.topLevelItem(g)
        for i in range(group.childCount()):
            item = group.child(i)
            findings.append((group.text(0), item.text(0), item.text(1), item.text(2)))
    return readiness, findings


def check_against_core(qtbot, result, raw_inbox):
    view = DataObservation(raw_inbox=raw_inbox)
    qtbot.addWidget(view)
    view.show_result(result)
    readiness, findings = rendered(view)
    labels = {True: 'Ready', False: 'Not ready'}
    assert readiness == {name: labels[value] for name, value in result['ready'].items()}
    assert sorted(findings) == sorted((i['modeler'], i['item'], i['severity'], i['message']) for i in result['issues'])
    if not raw_inbox:
        rows = {view.datasets.item(r, 0).text(): view.datasets.item(r, 1).text()
                for r in range(view.datasets.rowCount())}
        assert rows == {name: str(d['rows']) for name, d in result['datasets'].items()}
    return findings


@pytest.mark.parametrize('case, kind', CASES)
def test_readiness_shows_every_core_finding(qtbot, case, kind):
    stdout, code = fixture(case, kind)
    raw_inbox = kind == 'check'
    result = parse_inventory(stdout, code, raw_inbox=raw_inbox)
    check_against_core(qtbot, result, raw_inbox)


@pytest.mark.parametrize('kind', ['show', 'check'])
def test_package_provenance_and_partial_coverage_stay_visible(qtbot, kind):
    stdout, code = fixture('pkg', kind)
    result = parse_inventory(stdout, code, raw_inbox=kind == 'check')
    findings = {(m, item): message for m, item, _, message in check_against_core(qtbot, result, kind == 'check')}
    assert 'none is a field or lab measurement' in findings[('data', 'provenance')]
    assert 'carried verbatim by the deck builder' in findings[('data', 'passthrough')]
    assert findings[('well', 'schedule')].startswith('the schedule is carried verbatim')
    assert 'outside the deck-extract package' in findings[('data', 'notes.txt')]
    if kind == 'show':
        assert result['datasets']['deck']['rows'] == 198


def test_refused_package_and_incomplete_inbox_are_not_ready(qtbot):
    for case in ('bad', 'inc'):
        stdout, code = fixture(case, 'show')
        assert code == 2
        result = parse_inventory(stdout, code)
        findings = check_against_core(qtbot, result, False)
        assert not any(result['ready'].values())
        assert any(severity == 'required' for _, _, severity, _ in findings)
    stdout, code = fixture('bad', 'show')
    (refusal,) = parse_inventory(stdout, code)['issues']
    assert refusal['item'] == 'deck-extract' and "isn't the file that was exported" in refusal['message']


@pytest.fixture
def package_workspace():
    config = os.environ.get('ARSNT_STUDIO_PACKAGE_CONFIG')
    if not config:
        pytest.skip('set ARSNT_STUDIO_PACKAGE_CONFIG to the disposable package workspace from the S04 handover')
    return Connection.load(Path(config))


@pytest.mark.real_core          # its installed CLI answers (#85)
@pytest.mark.parametrize('case, kind', CASES)
def test_real_readiness_matches_core(qtbot, package_workspace, case, kind):
    """Live: Studio's own inventory command (contract check included) against the CLI, and the database unchanged."""
    connection = package_workspace
    before = connection.database.read_bytes()
    study = case.upper()
    program, args = StudyReader(connection).inventory_command(study, raw_inbox=kind == 'check')
    run = subprocess.run([program, *args], cwd=connection.working_dir, capture_output=True, text=True, timeout=120)
    result = parse_inventory(run.stdout, run.returncode, raw_inbox=kind == 'check')
    check_against_core(qtbot, result, kind == 'check')
    cli = subprocess.run(['arsnt', '--config', str(connection.config), 'data', kind, study, '--json'],
                         cwd=connection.working_dir, capture_output=True, text=True, timeout=120)
    assert (run.returncode, result['ready'], result['issues']) == (
        cli.returncode, json.loads(cli.stdout)['ready'], json.loads(cli.stdout)['issues'])
    if kind == 'show':
        assert connection.database.read_bytes() == before
