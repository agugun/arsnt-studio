"""Core #605 captured synthetic receipt/preflight, not an acceptance result."""
from dataclasses import replace
import gzip
import json
from pathlib import Path
import subprocess

import pytest

from arsnt_studio import backend, fluid_preflight as fp
from arsnt_studio.fluid_review_panel import EvidenceRequest, WarningDraft
from tests.test_fluid_qc import declaration

FIXTURE = Path(__file__).parent / 'fixtures' / 'fluid-preflight-v1-synthetic.json.gz'


@pytest.fixture
def data():
    return json.loads(gzip.decompress(FIXTURE.read_bytes()))


def drafts(data):
    summary = data['summary']
    inv = summary['inventory']
    result = []
    for item in data['request']['intents']:
        scope = next(s for s in inv['scopes'] if s['scope'] == item['scope'])
        finding = next(f for f in scope['findings'] if f['assessment']['finding_sha256'] == item['finding_sha256'])
        req = EvidenceRequest(1, inv['version_id'], inv['review_id'], inv['revision_sha256'],
                              summary['inventory_sha256'], item['scope'], finding['rule']['rule_id'],
                              item['finding_sha256'], tuple((r['source'], r['sha256'], r['anchor'])
                                                            for r in finding['evidence']))
        result.append(WarningDraft(req, item['justification']))
    return tuple(result)


def test_core_capture_exact_unicode_and_no_waiver(data):
    s = data['summary']
    assert fp.parse_receipt(json.dumps(data['receipt']), 0, s, register=True) == data['receipt']
    assert fp.parse_receipt(json.dumps(data['historical']), 0, s, register=False) == data['historical']
    raw, batch = fp.prepare_request(s, drafts(data)[::-1])
    request = json.loads(raw)
    assert request == dict(data['request'], intents=sorted(data['request']['intents'],
                                                           key=lambda i:(i['scope'], i['finding_sha256'])))
    assert 'μo 🛢'.encode() in raw
    result = fp.parse_preflight(json.dumps(data['response']), 0, s, data['receipt'], batch)
    assert result['acceptance_enabled'] is False
    assert len(result['bound_intents']) == len(drafts(data)) > 0
    assert any(b['code'] == 'mandatory_failed' for b in result['blockers'])
    assert all(b['code'] == 'material_warning_unacknowledged' for b in result['blockers']
               if b['draft_intent_supplied'])
    _, empty = fp.prepare_request(s, ())
    assert fp.parse_preflight(json.dumps(data['no_intents']), 0, s, data['receipt'], empty) == data['no_intents']


@pytest.mark.parametrize('change', ['file_id', 'file_sha256', 'source_check', 'inventory_sha256',
                                    'acceptance_enabled', 'engineering_acceptance', 'version_id', 'schema'])
def test_bad_receipt(data, change):
    receipt = data['receipt']
    receipt[change] = {'file_id': True, 'file_sha256': 'bad', 'source_check': 'not_checked',
                       'inventory_sha256': '0'*64, 'acceptance_enabled': 0, 'engineering_acceptance': 'accepted',
                       'version_id': True, 'schema': {'name': fp.RECEIPT['name'], 'version': True}}[change]
    with pytest.raises(ValueError):
        fp.parse_receipt(json.dumps(receipt), 0, data['summary'], register=True)


@pytest.mark.parametrize('change', ['revision', 'receipt', 'digest', 'rule', 'evidence', 'missing_intent',
                                    'missing_blocker', 'extra_blocker', 'waived', 'accepted', 'legacy',
                                    'source', 'duplicate', 'echo'])
def test_bad_preflight(data, change):
    s = data['summary']
    _, batch = fp.prepare_request(s, drafts(data))
    r = data['response']
    if change == 'revision':
        r['revision_sha256'] = '0'*64
    elif change == 'receipt':
        r['receipt']['file_id'] = True
    elif change == 'digest':
        r['intent_batch_sha256'] = '0'*64
    elif change == 'rule':
        r['bound_intents'][0]['rule_version'] = True
    elif change == 'evidence':
        r['bound_intents'][0]['evidence'][0]['anchor'] = '/other'
    elif change == 'missing_intent':
        r['bound_intents'].pop()
    elif change == 'missing_blocker':
        r['blockers'].pop()
    elif change == 'extra_blocker':
        r['blockers'].append(r['blockers'][0])
    elif change == 'waived':
        next(b for b in r['blockers'] if b['draft_intent_supplied'])['draft_intent_supplied'] = False
    elif change == 'accepted':
        r['acceptance_enabled'] = True
    elif change == 'legacy':
        r['legacy']['guard_passed'] = 1
    elif change == 'source':
        r['source_check'] = 'not_checked'
    elif change == 'echo':
        r['justification'] = 'unexpected'
    raw = json.dumps(r)
    if change == 'duplicate':
        raw = raw[:-1] + ', "acceptance_enabled": false}'
    with pytest.raises(ValueError):
        fp.parse_preflight(raw, 0, s, data['receipt'], batch)


@pytest.mark.parametrize('change', ['stale', 'scope', 'ref', 'duplicate', 'blank', 'surrogate', 'oversize'])
def test_draft_validation_before_io(data, change):
    d = drafts(data)[0]
    if change == 'stale':
        ds = (replace(d, evidence=replace(d.evidence, inventory_sha256='0'*64)),)
    elif change == 'scope':
        ds = (replace(d, evidence=replace(d.evidence, scope='other')),)
    elif change == 'ref':
        ds = (replace(d, evidence=replace(d.evidence, evidence_refs=())),)
    elif change == 'duplicate':
        ds = (d,d)
    else:
        ds = (replace(d, justification={'blank':'  ', 'surrogate':'\ud800', 'oversize':'x'*262144}[change]),)
    with pytest.raises(ValueError):
        fp.prepare_request(data['summary'], ds)


def cli_stub(workspace, monkeypatch, data):
    contract = declaration(workspace)
    contract['commands'].update(data['commands'])
    monkeypatch.setattr(backend.shutil, 'which', lambda _: '/test/arsnt')
    calls = []
    state = {'refuse': False, 'registration_refuse': False}
    def run(args, **kwargs):
        calls.append((args,kwargs))
        if args[-2:] == ['contract','--json']:
            return subprocess.CompletedProcess(args, 0, json.dumps(contract), '')
        command = args[4]
        if (command == 'review-preflight' and state['refuse']
                or command == 'review-register' and state['registration_refuse']):
            return subprocess.CompletedProcess(args, 1, b'', b'sensitive draft rationale')
        response = {'review-register':'receipt','review-receipt':'historical','review-preflight':'response'}[command]
        return subprocess.CompletedProcess(args, 0, json.dumps(data[response]).encode(), b'')
    monkeypatch.setattr(backend.subprocess, 'run', run)
    return calls, contract, state


def test_adapter_explicit_register_then_stdin_and_historical(workspace, monkeypatch, data):
    calls, _, state = cli_stub(workspace, monkeypatch, data)
    reader = backend.StudyReader(workspace)
    before = workspace.database.read_bytes()
    assert reader.read_fluid_review_receipt(data['summary']) == data['historical']
    assert calls[-1][0][4] == 'review-receipt'
    assert reader.check_fluid_review_preflight(data['summary'], drafts(data)) == data['response']
    assert [c[0][4] for c in calls if 'fluid' in c[0]] == ['review-receipt','review-register','review-preflight']
    assert calls[-1][0][-4:] == ['fluid','review-preflight','--request-stdin','--json']
    assert calls[-1][1]['cwd'] == workspace.working_dir
    assert 'μo 🛢'.encode() in calls[-1][1]['input']
    assert not any('Synthetic reason' in arg for call,_ in calls for arg in call)
    state['refuse'] = True
    with pytest.raises(ValueError, match='Draft evidence registered; preflight unavailable') as exc:
        reader.check_fluid_review_preflight(data['summary'], drafts(data))
    assert 'sensitive' not in str(exc.value)
    state['registration_refuse'] = True
    with pytest.raises(ValueError, match='Core refused'):
        reader.check_fluid_review_preflight(data['summary'], drafts(data))
    assert calls[-1][0][4] == 'review-register'
    assert workspace.database.read_bytes() == before


@pytest.mark.parametrize('change', ['missing_register','missing_preflight','bad_request','bad_limit','bad_schema'])
def test_older_or_incompatible_core_before_registration(workspace, monkeypatch, data, change):
    calls, contract, _ = cli_stub(workspace, monkeypatch, data)
    c = contract['commands']
    if change == 'missing_register':
        c.pop('fluid review-register')
    elif change == 'missing_preflight':
        c.pop('fluid review-preflight')
    elif change == 'bad_request':
        c['fluid review-preflight']['request_schema']['version'] = 2
    elif change == 'bad_limit':
        c['fluid review-preflight']['max_intents'] = 1024
    else:
        c['fluid review-register']['dataset_schema']['version'] = 2
    with pytest.raises(ValueError, match='declare|Unsupported'):
        backend.StudyReader(workspace).check_fluid_review_preflight(data['summary'], drafts(data))
    assert len(calls) == 1 and calls[0][0][-2:] == ['contract','--json']


def test_workspace_repoint_refuses_before_second_operation(workspace, monkeypatch, data):
    calls, _, _ = cli_stub(workspace, monkeypatch, data)
    previous = backend.subprocess.run
    def run(args, **kwargs):
        result = previous(args, **kwargs)
        if 'review-register' in args:
            workspace.config.write_text(workspace.config.read_text().replace(str(workspace.database), '/missing.db'))
        return result
    monkeypatch.setattr(backend.subprocess, 'run', run)
    with pytest.raises(ValueError):
        backend.StudyReader(workspace).check_fluid_review_preflight(data['summary'], drafts(data))
    assert calls[-1][0][4] == 'review-register'
