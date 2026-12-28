"""Studio #234: actual Core #581 fixture and validated CLI transport."""
import gzip
import json
from pathlib import Path
import subprocess

import pytest

from arsnt_studio import backend, fluid_review_data as fr
from tests.test_fluid_qc import declaration

FIXTURE = Path(__file__).parent / 'fixtures' / 'fluid-review-v1-synthetic.json.gz'
REVIEW = 'studio-fixture-review'


@pytest.fixture
def capture():
    return json.loads(gzip.decompress(FIXTURE.read_bytes()))


def summary(data):
    return fr.parse_summary(json.dumps(data), 0, 1, REVIEW)


def rehash(data):
    data['inventory_sha256'] = fr._digest(fr._canonical(data['inventory']))


def test_actual_core_summary_and_six_documents(capture):
    s = summary(capture['summary'])
    findings = [f['assessment'] for scoped in s['inventory']['scopes'] for f in scoped['findings']]
    assert any(f['blocker'] == 'mandatory_failed' for f in findings)
    warnings = [f for f in findings if f['outcome'] == 'material_warning']
    assert len(warnings) >= 2 and len({f['finding_sha256'] for f in warnings}) == len(warnings)
    assert all(f['blocker'] == 'material_warning_unacknowledged' and not f['acknowledged'] for f in warnings)
    assert s['inventory']['engineering_acceptance'] == 'not_evaluated'
    for response in capture['evidence']:
        e = response['evidence']
        assert fr.parse_evidence(json.dumps(response), 0, s, e['scope']) == response
        doc = json.loads(e['canonical_json'])
        for f in fr.selected_scope(s, e['scope'])['findings']:
            for ref in f['evidence']:
                assert fr.resolve_pointer(doc, ref['anchor']) is not None
    assert all(f['assessment']['outcome'] == 'not_evaluated'
               for f in s['inventory']['scopes'][-1]['findings'])


@pytest.mark.parametrize('problem', ['digest', 'revision', 'review', 'acceptance', 'schema', 'scopes',
                                     'duplicate_finding', 'reference', 'pointer', 'missing_ref', 'severity'])
def test_bad_summary_refused(capture, problem):
    s = capture['summary']
    inv = s['inventory']
    scoped = inv['scopes'][0]
    f = scoped['findings'][0]
    if problem == 'digest':
        s['inventory_sha256'] = '0' * 64
    elif problem == 'revision':
        inv['version_id'] = 2
    elif problem == 'review':
        inv['review_id'] = 'other'
    elif problem == 'acceptance':
        inv['engineering_acceptance'] = 'accepted'
    elif problem == 'schema':
        s['schema']['version'] = True
    elif problem == 'scopes':
        inv['scopes'].pop()
    elif problem == 'duplicate_finding':
        scoped['findings'][1]['assessment']['finding_sha256'] = f['assessment']['finding_sha256']
    elif problem == 'reference':
        f['evidence'][0]['sha256'] = '0' * 64
    elif problem == 'pointer':
        f['evidence'][0]['anchor'] = '/bad~2'
    elif problem == 'missing_ref':
        finding = next(x for x in scoped['findings'] if x['assessment']['result'] in ('pass', 'fail'))
        finding['evidence'] = []
    else:
        f['assessment']['severity'] = 'unknown'
    if problem != 'digest':
        rehash(s)
    with pytest.raises(ValueError):
        summary(s)


@pytest.mark.parametrize('raw', ['{}', '{"x":NaN}', '{"x":1e999}', '{"x":1,"x":2}', 'not json'])
def test_noncanonical_outer_json(raw):
    with pytest.raises(ValueError):
        fr.parse_summary(raw, 0, 1, REVIEW)


@pytest.mark.parametrize('problem', ['revision', 'review', 'inventory', 'wrong_scope', 'digest', 'bytes',
                                     'acceptance', 'unresolved_anchor'])
def test_evidence_refuses_stale_or_invalid(capture, problem):
    s, d = capture['summary'], capture['evidence'][0]
    e = d['evidence']
    scope = e['scope']
    if problem == 'revision':
        d['version_id'] = 2
    elif problem == 'review':
        d['review_id'] = 'different'
    elif problem == 'inventory':
        d['inventory_sha256'] = '0' * 64
    elif problem == 'wrong_scope':
        d = capture['evidence'][1]
    elif problem == 'digest':
        e['sha256'] = '0' * 64
    elif problem == 'bytes':
        e['canonical_json'] += ' '
    elif problem == 'acceptance':
        d['engineering_acceptance'] = 'accepted'
    else:
        s['inventory']['scopes'][0]['findings'][0]['evidence'][0]['anchor'] = '/outcomes/999999'
        rehash(s)
        d['inventory_sha256'] = s['inventory_sha256']
    with pytest.raises(ValueError):
        fr.parse_evidence(json.dumps(d), 0, s, scope)


def test_declared_cli_and_old_core_fallback(workspace, monkeypatch, capture):
    c = declaration(workspace)
    for name, (schema, args, fields) in fr.COMMANDS.items():
        c['commands'][name] = {'args': args, 'dataset_schema': dict(schema), 'json': sorted(fields),
                               'exit': {'0': 'done', '1': 'refusal'}}
    monkeypatch.setattr(backend.shutil, 'which', lambda _: '/test/arsnt')
    calls = []
    state = {'refuse': False}
    def run(args, **kwargs):
        calls.append((args, kwargs))
        if args[-2:] == ['contract', '--json']:
            return subprocess.CompletedProcess(args, 0, json.dumps(c), '')
        if state['refuse']:
            return subprocess.CompletedProcess(args, 1, '', 'inventory changed; refresh review')
        d = capture['summary'] if 'review-data' in args else capture['evidence'][0]
        return subprocess.CompletedProcess(args, 0, json.dumps(d), '')
    monkeypatch.setattr(backend.subprocess, 'run', run)
    before = workspace.database.read_bytes()
    reader = backend.StudyReader(workspace)
    s = reader.read_fluid_review_summary(1, REVIEW)
    scope = fr.SCOPES[0][0]
    assert calls[-1][0] == ['/test/arsnt', '--config', str(workspace.config), 'fluid',
                            'review-data', '1', '--review-id', REVIEW, '--json']
    assert reader.read_fluid_review_evidence(s, scope) == capture['evidence'][0]
    assert calls[-1][0][-7:] == ['--review-id', REVIEW, '--scope', scope,
                                '--inventory-sha256', s['inventory_sha256'], '--json']
    assert calls[-1][1]['cwd'] == workspace.working_dir
    old = c['commands'].pop('fluid review-evidence')
    with pytest.raises(ValueError, match='does not declare'):
        reader.read_fluid_review_summary(1, REVIEW)
    assert calls[-1][0][-2:] == ['contract', '--json']
    c['commands']['fluid review-evidence'] = old
    old['dataset_schema']['version'] = 2
    with pytest.raises(ValueError, match='Unsupported'):
        reader.read_fluid_review_summary(1, REVIEW)
    old['dataset_schema']['version'] = 1
    state['refuse'] = True
    with pytest.raises(ValueError, match='inventory changed'):
        reader.read_fluid_review_evidence(s, scope)
    assert workspace.database.read_bytes() == before
