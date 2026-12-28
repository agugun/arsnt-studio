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
