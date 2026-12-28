"""Presentation-only validation of Core's draft fluid review transport v1.

Do not calculate severity, QC eligibility, or approvals in Studio. Digest
checks associate received bytes and identities, not authenticate source data.
"""
from __future__ import annotations

import hashlib
import json
import re

from .fluid_data import _no_constant, _strict_float, _unique_object

SUMMARY = {'name': 'arsnt.fluid_review_summary', 'version': 1}
EVIDENCE = {'name': 'arsnt.fluid_review_evidence', 'version': 1}
COMMANDS = {
    'fluid review-data': (SUMMARY, '<version_id> --review-id ID --json',
                          frozenset(('schema', 'inventory', 'inventory_sha256'))),
    'fluid review-evidence': (EVIDENCE, '<version_id> --review-id ID --scope SCOPE --inventory-sha256 SHA256 --json',
                              frozenset(('schema', 'version_id', 'review_id', 'revision_sha256',
                                         'inventory_sha256', 'engineering_acceptance', 'evidence'))),
}
SCOPES = (
    ('fluid.stored_presence_numeric.preview', 'arsnt.fluid_stored_policy_preview.v1', 'fluid-preview:'),
    ('fluid.stored_curves.preview', 'arsnt.fluid_curve_policy_preview.v1', 'fluid-curve-preview:'),
    ('fluid.stored_region_depth.preview', 'arsnt.fluid_region_depth_policy_preview.v1', 'fluid-region-depth-preview:'),
    ('fluid.stored_pvtg_structure.preview', 'arsnt.fluid_pvtg_policy_preview.v1', 'fluid-pvtg-preview:'),
    ('fluid.stored_plausibility.preview', 'arsnt.fluid_plausibility_policy_preview.v1', 'fluid-plausibility-preview:'),
    ('fluid.captured_lab_fit_diagnostic.preview', 'arsnt.fluid_lab_policy_preview.v1', 'fluid-lab-preview:'),
)
_BY_SCOPE = {scope: (schema, prefix) for scope, schema, prefix in SCOPES}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('ascii')


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _strict(raw):
    return json.loads(raw, parse_constant=_no_constant, parse_float=_strict_float,
                      object_pairs_hook=_unique_object)


def _schema(value, expected):
    return (isinstance(value, dict) and value.get('name') == expected['name']
            and type(value.get('version')) is int and value['version'] == expected['version'])


def check_declaration(contract):
    commands = contract.get('commands', {})
    for name, (schema, args, fields) in COMMANDS.items():
        command = commands.get(name) if isinstance(commands, dict) else None
        _require(isinstance(command, dict), f'Core does not declare {name}. Existing fluid views remain available.')
        _require(_schema(command.get('dataset_schema'), schema), f'Unsupported {name} schema.')
        declared = command.get('json')
        _require(command.get('args') == args and isinstance(declared, list)
                 and all(isinstance(k, str) for k in declared) and fields <= set(declared),
                 f'Unsupported {name} declaration.')


def check_target(version_id, review_id):
    _require(type(version_id) is int and version_id > 0, 'Invalid fluid revision ID.')
    _require(isinstance(review_id, str) and bool(review_id.strip()), 'Invalid review ID.')


def _response(stdout, code, stderr, schema, fields):
    if code != 0:
        raise ValueError(f'Core refused fluid review (exit {code}): {stderr.strip()[:1500] or "no diagnostic returned"}')
    data = _strict(stdout)
    _require(isinstance(data, dict) and fields <= data.keys() and _schema(data.get('schema'), schema),
             'Unsupported or incomplete fluid review response.')
    return data


def _pointer_tokens(anchor):
    _require(isinstance(anchor, str) and anchor.startswith('/'), 'Invalid evidence pointer.')
    parts = anchor[1:].split('/')
    _require(all(not re.search(r'~(?![01])', token) for token in parts), 'Invalid evidence pointer escape.')
    return [token.replace('~1', '/').replace('~0', '~') for token in parts]


def resolve_pointer(document, anchor):
    node = document
    try:
        for token in _pointer_tokens(anchor):
            if isinstance(node, list):
                _require(re.fullmatch(r'0|[1-9][0-9]*', token) is not None, 'Invalid evidence array index.')
                node = node[int(token)]
            elif isinstance(node, dict):
                node = node[token]
            else:
                raise ValueError('Unresolved evidence pointer.')
    except (KeyError, IndexError) as exc:
        raise ValueError('Unresolved evidence pointer.') from exc
    return node


def validate_summary(data, version_id, review_id):
    """Also validate already-decoded summary before requesting its evidence."""
    check_target(version_id, review_id)
    try:
        _require(_schema(data['schema'], SUMMARY), 'Unsupported fluid review summary.')
        inv = data['inventory']
        _require(inv['schema'] == 'arsnt.fluid_review_inventory.v1'
                 and inv['engineering_acceptance'] == 'not_evaluated' and 'eligible' not in inv,
                 'Unexpected engineering acceptance state.')
        _require(type(inv['version_id']) is int and inv['version_id'] == version_id
                 and inv['review_id'] == review_id, 'Core returned another fluid revision or review.')
        _require(_sha(inv['revision_sha256']) and _sha(data['inventory_sha256'])
                 and _digest(_canonical(inv)) == data['inventory_sha256'], 'Fluid review inventory digest mismatch.')
        scopes = inv['scopes']
        _require(isinstance(scopes, list) and [s['scope'] for s in scopes] == [s[0] for s in SCOPES],
                 'Unexpected or duplicate fluid review scopes.')
        seen_findings = set()
        for scope, (_, _, prefix) in zip(scopes, SCOPES):
            _require(scope['capture_state'] == 'recorded' and scope['run_execution'] == 'complete'
                     and scope['run_blocker'] is None, 'Incomplete fluid review capture.')
            _require(all(_sha(scope[k]) for k in ('run_sha256', 'snapshot_sha256', 'catalog_sha256',
                                                 'profile_sha256', 'evidence_sha256', 'dependencies_sha256')),
                     'Invalid scope identity.')
            findings = scope['findings']
            _require(isinstance(findings, list) and bool(findings), 'Missing scope findings.')
            rules = set()
            for finding in findings:
                rule, assessment, refs = finding['rule'], finding['assessment'], finding['evidence']
                rule_id, digest = rule['rule_id'], assessment['finding_sha256']
                _require(isinstance(rule_id, str) and rule_id and rule_id not in rules
                         and assessment['rule_id'] == rule_id and type(rule['version']) is int
                         and rule['version'] > 0 and type(assessment['rule_version']) is int
                         and assessment['rule_version'] == rule['version']
                         and isinstance(rule['description'], str), 'Invalid or duplicate rule identity.')
                _require(_sha(digest) and digest not in seen_findings, 'Invalid or duplicate finding identity.')
                rules.add(rule_id)
                seen_findings.add(digest)
                _require(assessment['category'] == rule['category']
                         and assessment['category'] in ('physical', 'structural', 'engineering_comparison', 'diagnostic')
                         and assessment['severity'] in ('mandatory', 'material', 'advisory')
                         and assessment['outcome'] in ('pass', 'fail', 'not_applicable', 'not_evaluated',
                                                        'material_warning', 'advisory')
                         and assessment['applicability'] in ('applicable', 'not_applicable', 'unknown')
                         and assessment['execution'] in ('complete', 'interrupted', 'error')
                         and assessment['result'] in ('pass', 'fail', 'not_evaluated')
                         and isinstance(assessment['reason'], str)
                         and (assessment['blocker'] is None or isinstance(assessment['blocker'], str))
                         and assessment['acknowledged'] is False and assessment['acknowledgment_sha256'] is None,
                         'Invalid draft finding state.')
                _require(isinstance(refs, list), 'Invalid finding references.')
                if assessment['result'] in ('pass', 'fail') or assessment['applicability'] == 'not_applicable':
                    _require(bool(refs), 'Missing finding evidence.')
                anchors = set()
                for ref in refs:
                    _require(ref['source'] == prefix + str(version_id)
                             and ref['sha256'] == scope['evidence_sha256'], 'Finding evidence identity mismatch.')
                    _pointer_tokens(ref['anchor'])
                    _require(ref['anchor'] not in anchors, 'Duplicate evidence anchor.')
                    anchors.add(ref['anchor'])
    except (KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed fluid review summary.') from exc
    return data


def parse_summary(stdout, code, version_id, review_id, stderr=''):
    data = _response(stdout, code, stderr, SUMMARY, COMMANDS['fluid review-data'][2])
    return validate_summary(data, version_id, review_id)


def selected_scope(summary, scope):
    _require(isinstance(scope, str) and scope in _BY_SCOPE, 'Unknown fluid review scope.')
    return next(s for s in summary['inventory']['scopes'] if s['scope'] == scope)


def parse_evidence(stdout, code, summary, scope, stderr=''):
    try:
        inv = summary['inventory']
        validate_summary(summary, inv['version_id'], inv['review_id'])
        expected = selected_scope(summary, scope)
        schema, prefix = _BY_SCOPE[scope]
        data = _response(stdout, code, stderr, EVIDENCE, COMMANDS['fluid review-evidence'][2])
        _require(type(data['version_id']) is int and data['version_id'] == inv['version_id']
                 and data['review_id'] == inv['review_id'] and data['revision_sha256'] == inv['revision_sha256']
                 and data['inventory_sha256'] == summary['inventory_sha256']
                 and data['engineering_acceptance'] == 'not_evaluated', 'Stale or different fluid review evidence.')
        evidence = data['evidence']
        _require(evidence['scope'] == scope and evidence['source'] == prefix + str(inv['version_id'])
                 and evidence['sha256'] == expected['evidence_sha256']
                 and isinstance(evidence['canonical_json'], str), 'Scope evidence identity mismatch.')
        raw = evidence['canonical_json'].encode('ascii')
        _require(_digest(raw) == evidence['sha256'], 'Scope evidence digest mismatch.')
        doc = _strict(raw)
        _require(_canonical(doc) == raw and doc['schema'] == schema
                 and type(doc['revision']['id']) is int and doc['revision']['id'] == inv['version_id']
                 and doc['stored_source_fingerprint']['sha256'] == inv['revision_sha256']
                 and doc['dependencies']['scope'] == scope
                 and _digest(_canonical(doc['dependencies'])) == expected['dependencies_sha256'],
                 'Scope evidence source or manifest mismatch.')
        for finding in expected['findings']:
            for ref in finding['evidence']:
                resolve_pointer(doc, ref['anchor'])
    except (KeyError, TypeError, AttributeError, RecursionError, UnicodeError) as exc:
        raise ValueError('Malformed fluid review evidence.') from exc
    return data
