"""Presentation-only validation of Core's submission-owned draft evidence."""
from __future__ import annotations

import json

from . import fluid_preflight as fp
from .fluid_review_data import _require, _schema, _strict, validate_summary

COMMAND = 'fluid auto-review'
SCHEMA = {'name': 'arsnt.fluid_auto_review', 'version': 1}
ARGS = '<version_id> --json'
FIELDS = frozenset(('schema', 'version_id', 'state', 'receipt', 'summary', 'engineering_acceptance'))
EMPTY_STATES = ('not_submitted', 'not_registered', 'stale')


def check_declaration(contract):
    commands = (contract or {}).get('commands')
    cmd = commands.get(COMMAND) if isinstance(commands, dict) else None
    _require(isinstance(cmd, dict), 'Core does not declare fluid auto-review.')
    fields = cmd.get('json')
    _require(_schema(cmd.get('dataset_schema'), SCHEMA) and cmd.get('args') == ARGS
             and isinstance(fields, list) and all(isinstance(k, str) for k in fields)
             and FIELDS <= set(fields), 'Unsupported Core automatic fluid review declaration.')


def parse_capture(stdout, code, version_id):
    _require(type(version_id) is int and version_id > 0, 'Invalid fluid revision ID.')
    _require(code == 0, f'Core refused automatic fluid review (exit {code}).')
    try:
        data = _strict(stdout)
        _require(isinstance(data, dict) and data.keys() == FIELDS
                 and _schema(data['schema'], SCHEMA)
                 and type(data['version_id']) is int and data['version_id'] == version_id
                 and data['engineering_acceptance'] == 'not_evaluated',
                 'Unsupported automatic fluid review response.')
        if data['state'] in EMPTY_STATES:
            _require(data['summary'] is None and data['receipt'] is None,
                     'Unexpected evidence on unavailable automatic review.')
        else:
            _require(data['state'] == 'captured' and isinstance(data['summary'], dict)
                     and isinstance(data['receipt'], dict), 'Invalid automatic review state.')
            receipt = data['receipt']
            # Treat the review ID as an opaque Core-owned identity; do not derive it.
            summary = validate_summary(data['summary'], version_id, receipt['review_id'])
            fp.parse_receipt(json.dumps(receipt), 0, summary, register=False)
        return data
    except (KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError('Malformed Core automatic review response.') from exc


# Separate lifecycle schemas added by Core #624/#625. Discovery v1 remains
# compatible; never reconstruct Core's opaque review ID in Studio.
STATUS_COMMAND = 'fluid auto-qc-status'
RETRY_COMMAND = 'fluid retry-auto-qc'
STATUS_SCHEMA = {'name': 'arsnt.fluid_auto_qc_status', 'version': 1}
RETRY_SCHEMA = {'name': 'arsnt.fluid_auto_qc_retry', 'version': 1}
RETRY_ARGS = '<version_id> --report-id ID --submitted-at TIMESTAMP --json'
STATUS_FIELDS = frozenset(('schema', 'version_id', 'state', 'report_file_id', 'submitted_at',
                           'review_id', 'receipt', 'retry_allowed', 'engineering_acceptance'))
RETRY_FIELDS = frozenset(('schema', 'version_id', 'state', 'report_file_id', 'submitted_at',
                          'receipt', 'engineering_acceptance'))
RETRY_STATES = ('pending', 'failed', 'not_registered')


def check_lifecycle_declaration(contract, *, retry=False):
    name, schema, args, required = ((RETRY_COMMAND, RETRY_SCHEMA, RETRY_ARGS, RETRY_FIELDS) if retry else
                                    (STATUS_COMMAND, STATUS_SCHEMA, ARGS, STATUS_FIELDS))
    commands = (contract or {}).get('commands')
    command = commands.get(name) if isinstance(commands, dict) else None
    _require(isinstance(command, dict), f'Core does not declare {name}.')
    fields = command.get('json')
    _require(_schema(command.get('dataset_schema'), schema) and command.get('args') == args
             and isinstance(fields, list) and all(isinstance(k, str) for k in fields)
             and required <= set(fields), f'Unsupported {name} declaration.')


def _positive(value):
    return type(value) is int and value > 0


def _timestamp(value):
    import re
    from datetime import datetime
    if not isinstance(value, str) or re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d{1,6})?', value) is None:
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _receipt(receipt, version_id, review_id):
    from .fluid_review_data import _sha
    _require(isinstance(receipt, dict) and receipt.keys() == fp.RECEIPT_FIELDS
             and _schema(receipt.get('schema'), fp.RECEIPT)
             and _positive(receipt['version_id']) and receipt['version_id'] == version_id
             and receipt['review_id'] == review_id
             and _positive(receipt['file_id']) and _sha(receipt['inventory_sha256'])
             and _sha(receipt['file_sha256']) and receipt['source_check'] == 'not_checked'
             and receipt['engineering_acceptance'] == 'not_evaluated'
             and receipt['acceptance_enabled'] is False,
             'Invalid automatic QC lifecycle receipt.')


def _envelope(data, version_id, schema, fields):
    _require(_positive(version_id) and isinstance(data, dict) and data.keys() == fields
             and _schema(data.get('schema'), schema)
             and _positive(data.get('version_id')) and data['version_id'] == version_id
             and data['engineering_acceptance'] == 'not_evaluated',
             'Unsupported or mismatched automatic QC lifecycle response.')


def validate_status(data, version_id):
    _envelope(data, version_id, STATUS_SCHEMA, STATUS_FIELDS)
    state = data['state']
    _require(state in (*EMPTY_STATES, *RETRY_STATES, 'captured')
             and type(data['retry_allowed']) is bool, 'Invalid automatic QC state.')
    if state == 'not_submitted':
        _require(all(data[k] is None for k in ('report_file_id', 'submitted_at', 'review_id', 'receipt'))
                 and not data['retry_allowed'], 'Unexpected submission identity.')
    else:
        _require(_positive(data['report_file_id']) and _timestamp(data['submitted_at'])
                 and isinstance(data['review_id'], str) and bool(data['review_id'].strip()),
                 'Invalid automatic QC submission identity.')
        if state == 'captured':
            _receipt(data['receipt'], version_id, data['review_id'])
        else:
            _require(data['receipt'] is None, 'Unexpected automatic QC receipt.')
        _require(not data['retry_allowed'] or state in RETRY_STATES,
                 'Core returned retry permission for an unsupported state.')
    return data


def parse_status(stdout, code, version_id):
    _require(code == 0, f'Core refused automatic QC status (exit {code}).')
    return validate_status(_strict(stdout), version_id)


def retry_args(status):
    _require(isinstance(status, dict), 'Missing automatic QC status.')
    validate_status(status, status.get('version_id'))
    _require(status['retry_allowed'], 'Core has not offered retry for this submission.')
    return ['fluid', 'retry-auto-qc', str(status['version_id']), '--report-id', str(status['report_file_id']),
            '--submitted-at', status['submitted_at'], '--json']


def parse_retry(stdout, code, status):
    retry_args(status)
    _require(code == 0, f'Core refused or failed automatic QC retry (exit {code}). Refresh review.')
    data = _strict(stdout)
    _envelope(data, status['version_id'], RETRY_SCHEMA, RETRY_FIELDS)
    _require(data['state'] == 'captured' and _positive(data['report_file_id'])
             and data['report_file_id'] == status['report_file_id']
             and data['submitted_at'] == status['submitted_at'],
             'Core retry returned a different submission. Refresh review.')
    _receipt(data['receipt'], status['version_id'], status['review_id'])
    return data
