"""Transport validation for draft fluid receipts and preflight (Core #603/#605).

No engineering decisions are made here: compare Core's responses with the
displayed inventory and the exact confirmed local drafts. All writes belong
to the explicit Core registration command.
"""
from __future__ import annotations

import json

from .fluid_review_data import (
    _canonical, _digest, _require, _schema, _sha, _strict, validate_summary,
)

RECEIPT = {'name': 'arsnt.fluid_review_receipt', 'version': 1}
REQUEST = {'name': 'arsnt.fluid_preflight_request', 'version': 1}
PREFLIGHT = {'name': 'arsnt.fluid_preflight', 'version': 1}
RECEIPT_ARGS = '<version_id> --review-id ID --inventory-sha256 SHA256 --json'
PREFLIGHT_ARGS = '--request-stdin --json'
MAX_REQUEST_BYTES = 262144
MAX_INTENTS = 512
RECEIPT_FIELDS = frozenset(('schema', 'version_id', 'review_id', 'inventory_sha256',
                            'file_id', 'file_sha256', 'source_check', 'engineering_acceptance',
                            'acceptance_enabled'))
PREFLIGHT_FIELDS = frozenset(('schema', 'version_id', 'review_id', 'revision_sha256',
                              'inventory_sha256', 'receipt', 'source_check', 'intent_batch_sha256',
                              'bound_intents', 'legacy', 'blockers', 'engineering_acceptance',
                              'acceptance_enabled'))
COMMANDS = {
    'fluid review-register': (RECEIPT, RECEIPT_ARGS, RECEIPT_FIELDS),
    'fluid review-receipt': (RECEIPT, RECEIPT_ARGS, RECEIPT_FIELDS),
    'fluid review-preflight': (PREFLIGHT, PREFLIGHT_ARGS, PREFLIGHT_FIELDS),
}


def check_declaration(contract, *names):
    commands = (contract or {}).get('commands')
    for name in names:
        schema, args, fields = COMMANDS[name]
        cmd = commands.get(name) if isinstance(commands, dict) else None
        _require(isinstance(cmd, dict), f'Core does not declare {name}. Existing fluid views remain available.')
        declared = cmd.get('json')
        _require(_schema(cmd.get('dataset_schema'), schema) and cmd.get('args') == args
                 and isinstance(declared, list) and all(isinstance(k, str) for k in declared)
                 and fields <= set(declared), f'Unsupported {name} declaration.')
        if name == 'fluid review-preflight':
            _require(_schema(cmd.get('request_schema'), REQUEST)
                     and type(cmd.get('max_request_bytes')) is int
                     and cmd['max_request_bytes'] == MAX_REQUEST_BYTES
                     and type(cmd.get('max_intents')) is int and cmd['max_intents'] == MAX_INTENTS,
                     'Unsupported Core fluid preflight request declaration.')


def _identity(summary):
    try:
        inv = summary['inventory']
        validate_summary(summary, inv['version_id'], inv['review_id'])
        return {'version_id': inv['version_id'], 'review_id': inv['review_id'],
                'inventory_sha256': summary['inventory_sha256']}
    except (KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed displayed fluid review.') from exc


def receipt_args(summary, register):
    identity = _identity(summary)
    return ['fluid', 'review-register' if register else 'review-receipt',
            str(identity['version_id']), '--review-id=' + identity['review_id'],
            '--inventory-sha256', identity['inventory_sha256'], '--json']


def _object(value, fields):
    return isinstance(value, dict) and value.keys() == set(fields)


def _positive(value):
    return type(value) is int and value > 0


def _response(stdout, code, schema, fields):
    # Never copy process diagnostics: stderr/stdout could contain draft text.
    _require(code == 0, f'Core refused fluid draft review (exit {code}). Refresh review or check Core diagnostics.')
    try:
        data = _strict(stdout)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError('Malformed Core fluid draft review response.') from exc
    _require(_object(data, fields) and _schema(data['schema'], schema)
             and data['engineering_acceptance'] == 'not_evaluated'
             and data['acceptance_enabled'] is False, 'Unsupported Core fluid draft review response.')
    return data


def _match_identity(data, identity):
    _require(_positive(data['version_id']) and all(data[k] == v for k, v in identity.items()),
             'Core fluid draft review identity mismatch. Refresh review.')


def parse_receipt(stdout, code, summary, *, register):
    identity = _identity(summary)
    data = _response(stdout, code, RECEIPT, RECEIPT_FIELDS)
    _match_identity(data, identity)
    _require(_positive(data['file_id']) and _sha(data['file_sha256'])
             and data['source_check'] == ('matched_at_capture' if register else 'not_checked'),
             'Invalid Core draft review receipt.')
    return data


def _bindings(summary, drafts):
    identity = _identity(summary)
    inv = summary['inventory']
    _require(isinstance(drafts, tuple) and len(drafts) <= MAX_INTENTS, 'Too many or invalid draft intents.')
    scopes = {s['scope']: s for s in inv['scopes']}
    warnings = []
    seen = set()
    for draft in drafts:
        try:
            req = draft.evidence
            key = req.finding_sha256
            scope = scopes.get(req.scope)
            _require((req.version_id, req.review_id, req.inventory_sha256, req.revision_sha256) ==
                     (identity['version_id'], identity['review_id'], identity['inventory_sha256'], inv['revision_sha256'])
                     and scope is not None and key not in seen, 'Stale or duplicate draft intent.')
            matches = [f for f in scope['findings'] if f['assessment']['finding_sha256'] == key]
            _require(len(matches) == 1, 'Unknown draft warning identity.')
            finding = matches[0]
            assessment = finding['assessment']
            _require(assessment['outcome'] == 'material_warning'
                     and assessment['blocker'] == 'material_warning_unacknowledged'
                     and bool(finding['evidence'])
                     and req.rule_id == finding['rule']['rule_id']
                     and req.evidence_refs == tuple((r['source'], r['sha256'], r['anchor'])
                                                   for r in finding['evidence']),
                     'Draft intent does not match displayed warning evidence.')
            _require(draft.confirmed is True and isinstance(draft.justification, str)
                     and bool(draft.justification.strip()), 'Draft warning requires a confirmed justification.')
            warnings.append({'intent': {'scope': req.scope, 'finding_sha256': key,
                                       'justification': draft.justification, 'confirmed': True},
                             'rule_id': req.rule_id, 'rule_version': finding['rule']['version'],
                             'run_sha256': scope['run_sha256'], 'snapshot_sha256': scope['snapshot_sha256'],
                             'evidence': finding['evidence']})
            seen.add(key)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError('Malformed draft warning intent.') from exc
    warnings.sort(key=lambda w: (w['intent']['scope'], w['intent']['finding_sha256']))
    return dict(identity, revision_sha256=inv['revision_sha256'], warnings=warnings)


def prepare_request(summary, drafts):
    """Bound exact UTF-8 stdin, not command arguments or files."""
    batch = _bindings(summary, drafts)
    request = {'schema': REQUEST, **_identity(summary), 'intents': [w['intent'] for w in batch['warnings']]}
    try:
        raw = json.dumps(request, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Draft justification must be valid Unicode.') from exc
    _require(len(raw) <= MAX_REQUEST_BYTES, 'Draft review request exceeds Core size limit.')
    return raw, batch


def _legacy(value):
    _require(_object(value, ('status', 'report_file_id', 'report_sha256', 'submitted_at',
                             'guard_passed', 'reason', 'open_change_comments'))
             and isinstance(value['status'], str) and bool(value['status'])
             and (value['report_file_id'] is None or _positive(value['report_file_id']))
             and (value['report_sha256'] is None or _sha(value['report_sha256']))
             and (value['submitted_at'] is None or isinstance(value['submitted_at'], str))
             and type(value['guard_passed']) is bool
             and (value['reason'] is None or isinstance(value['reason'], str))
             and (value['guard_passed'] or bool(value['reason']))
             and isinstance(value['open_change_comments'], list)
             and all(_positive(i) for i in value['open_change_comments']),
             'Invalid Core legacy guard observation.')


def _expected_blockers(summary, batch, legacy):
    # Verify preservation of reported blockers; never infer engineering QC
    # outcomes from source data or allow a draft to waive a blocker.
    def blocker(code, scope=None, rule=None, finding=None):
        return dict(code=code, scope=scope, rule_id=rule, finding_sha256=finding,
                    draft_intent_supplied=finding is not None and finding in proposed)
    proposed = {w['intent']['finding_sha256'] for w in batch['warnings']}
    expected = [blocker(code) for code in ('approved_policy_unavailable',
                'complete_engineering_coverage_unverified', 'human_authorization_required')]
    if not legacy['guard_passed']:
        expected.append(blocker('legacy:' + legacy['reason']))
    for scope in summary['inventory']['scopes']:
        if scope['run_blocker']:
            expected.append(blocker(scope['run_blocker'], scope['scope']))
        for finding in scope['findings']:
            a = finding['assessment']
            if a['blocker']:
                expected.append(blocker(a['blocker'], scope['scope'], a['rule_id'], a['finding_sha256']))
    return expected


def parse_preflight(stdout, code, summary, receipt, batch):
    data = _response(stdout, code, PREFLIGHT, PREFLIGHT_FIELDS)
    identity = _identity(summary)
    _match_identity(data, identity)
    _require(data['revision_sha256'] == summary['inventory']['revision_sha256']
             and data['source_check'] == 'matched_at_capture'
             and _canonical(data['receipt']) == _canonical(
                 {'file_id': receipt['file_id'], 'file_sha256': receipt['file_sha256']}),
             'Preflight source or receipt identity mismatch. Refresh review.')
    expected_bound = [{**{k: v for k, v in w.items() if k != 'intent'},
                       'scope': w['intent']['scope'], 'finding_sha256': w['intent']['finding_sha256']}
                      for w in batch['warnings']]
    _require(_canonical(data['bound_intents']) == _canonical(expected_bound)
             and data['intent_batch_sha256'] == _digest(_canonical(
                 {'domain': 'arsnt.fluid.warning_intents', 'schema': 1, 'record': batch})),
             'Core preflight warning binding mismatch.')
    _legacy(data['legacy'])
    _require(isinstance(data['blockers'], list)
             and sorted(map(_canonical, data['blockers'])) ==
                 sorted(map(_canonical, _expected_blockers(summary, batch, data['legacy']))),
             'Core preflight blockers do not match displayed findings.')
    return data
