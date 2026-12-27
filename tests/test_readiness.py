import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from arsnt_studio import readiness
from arsnt_studio.backend import StudyReader


def payload(target, *, passed=True):
    return {'kind': target.kind, 'version_id': target.version_id,
            'model_name': target.model_name, 'version': target.version,
            'status': target.status, 'qc_ready_at': target.submitted,
            'qc_report': {'id': target.report_id, 'sha256': target.report_hash, 'path': 'fixture.html'}
            if target.report_id is not None else None,
            'open_change_comments': list(target.changes), 'recorded_decision': None,
            'legacy_review': {'guard_passed': passed, 'reason': None if passed else 'report_changed',
                              'message': 'Guards passed.' if passed else 'QC report changed.'},
            'engineering_acceptance': {'state': 'not_evaluated', 'reason': 'versioned_policy_unavailable',
                                       'message': 'Engineering policy not evaluated.'}}


@pytest.fixture
def target():
    return readiness.Target('fluid', 102, 'SPE1_Oil', 2, 'qc_ready', 1, 'a' * 64, '2026-12-15 10:00:00', ())


def test_guards_and_engineering_acceptance_are_separate(target):
    for passed in (True, False):
        data = readiness.parse_readiness(json.dumps(payload(target, passed=passed)), 0, target)
        text = readiness.summary(data)
        assert ('Passed' if passed else 'Blocked') in text
        assert 'Engineering acceptance: not evaluated' in text
    blocked = replace(target, changes=(5, 7))
    data = readiness.parse_readiness(json.dumps(payload(blocked, passed=False)), 0, blocked)
    assert '#5, #7' in readiness.summary(data)


@pytest.mark.parametrize('mutation', [
    {'version_id': 999}, {'kind': 'well'}, {'qc_ready_at': 'different'},
    {'qc_report': {'id': 2, 'sha256': 'a' * 64}}, {'open_change_comments': [3]},
    {'legacy_review': {'guard_passed': 'yes', 'message': 'invalid'}},
    {'engineering_acceptance': {'state': True, 'message': 'invalid'}},
])
def test_wrong_revision_evidence_or_malformed_guard_refused(target, mutation):
    with pytest.raises(ValueError):
        readiness.parse_readiness(json.dumps({**payload(target), **mutation}), 0, target)


def test_cli_refusal_and_older_core_are_explicit(target):
    with pytest.raises(ValueError, match='refused'):
        readiness.parse_readiness('', 1, target, 'Core failed')
    with pytest.raises(ValueError, match='Invalid Core'):
        readiness.parse_readiness('not JSON', 0, target)
    with pytest.raises(ValueError, match='does not declare'):
        readiness.check_declaration({'commands': {}})


def test_readiness_adapter_passes_exact_identity_and_is_read_only(workspace, target, monkeypatch):
    reader = StudyReader(workspace)
    reader.contract = {'commands': {'review readiness': {
        'args': '<kind> <version_id> [--qc-report FILE_ID] [--submitted QC_READY_AT] --json',
        'json': sorted(readiness.REQUIRED)}}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: '/fake/arsnt')
    calls = []
    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout=json.dumps(payload(target)), stderr='', returncode=0)
    monkeypatch.setattr('arsnt_studio.backend.subprocess.run', fake_run)
    before = workspace.database.read_bytes()
    assert reader.read_review_readiness(target)['legacy_review']['guard_passed']
    assert calls == [['/fake/arsnt', '--config', str(workspace.config), 'review', 'readiness',
                      'fluid', '102', '--json', '--qc-report', '1', '--submitted', target.submitted]]
    assert workspace.database.read_bytes() == before
    reader.contract = {'commands': {}}
    with pytest.raises(ValueError, match='does not declare'):
        reader.read_review_readiness(target)
    assert len(calls) == 1
