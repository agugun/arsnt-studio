"""Presentation binding for explicit study baseline replacement; Core owns the write and its policy."""
from __future__ import annotations

from dataclasses import dataclass
import json

KINDS = ('geo', 'fluid', 'res', 'well')
STATES = ('done', 'ready', 'in_progress')
OPTIONS = ('--json', '--expected-study-id', '--expected-adopted-version', '--expected-task-status')


def positive(value):
    return type(value) is int and value > 0


def candidate(row):
    """Only offer the action for a distinct, Core-reported accepted latest revision with a known baseline."""
    if not isinstance(row, dict) or row.get('component') not in KINDS or row.get('status') != 'accepted':
        return None
    old, new, approved = (row.get(k) for k in ('adopted', 'latest', 'latest_approved'))
    if not all(isinstance(v, dict) for v in (old, new, approved)):
        return None
    before, after, state = old.get('version_id'), new.get('version_id'), old.get('task_status')
    if (not positive(before) or not positive(after) or before == after or state not in STATES
            or new.get('status') != 'approved' or approved.get('status') != 'approved'
            or approved.get('version_id') != after):
        return None
    return before, after, state


@dataclass(frozen=True)
class Target:
    study_id: int
    study: str
    kind: str
    before: int
    after: int
    state: str

    def args(self, config):
        if (not isinstance(self.study, str) or not self.study or self.study.startswith('-')
                or self.kind not in KINDS or not all(positive(v) for v in (self.study_id, self.before, self.after))
                or self.before == self.after or self.state not in STATES):
            raise ValueError('Incomplete guarded adoption target. Refresh Readiness.')
        return ['--config', str(config), 'study', 'adopt', self.study, self.kind, str(self.after),
                '--json', '--expected-study-id', str(self.study_id), '--expected-adopted-version', str(self.before),
                '--expected-task-status', self.state]

    def confirmation(self):
        downstream = ('Geological changes can require Rock and Well to be rebuilt before the reservoir case. '
                      if self.kind == 'geo' else '')
        return (f'Study: {self.study} (ID {self.study_id})\n'
                f'Component: {self.kind}\nCurrent adopted version ID: {self.before} (task: {self.state})\n'
                f'New approved version ID: {self.after}\n\n'
                f'{downstream}The reservoir deck, initialization, simulation and dependent results may need rebuilding '
                'or rerunning. Core determines which tasks change; no new calculation starts here. '
                'Historical cases and runs are retained.\n\nUpdate the study baseline?')


def bind(data, row, board):
    """Bind the selected readiness observation to the same board and its recorded component task."""
    ids = candidate(row)
    if not ids or not isinstance(data, dict) or not isinstance(board, dict):
        return None
    study = board.get('study') or {}
    name, sid = study.get('name'), study.get('id')
    if (not positive(sid) or not isinstance(name, str) or not name or data.get('study') != name
            or row not in (data.get('components') or [])):
        return None
    before, after, state = ids
    task = next((t for t in board.get('tasks', []) if t.get('task') == row['component']), {})
    try:
        result = json.loads(task.get('result_json') or '{}')
    except (TypeError, ValueError):
        return None
    if (not isinstance(result, dict) or result.get('version_id') != before
            or task.get('status') != state):
        return None
    return Target(sid, name, row['component'], before, after, state)


def parse_result(stdout, target):
    """Only report success for the bound identity in Core's declared v1 result."""
    try:
        data = json.loads(stdout)
    except (TypeError, ValueError):
        raise ValueError('Core returned no valid adoption result.') from None
    if (not isinstance(data, dict) or data.get('schema') != {'name': 'arsnt.study_adoption', 'version': 1}
            or data.get('study') != target.study or data.get('kind') != target.kind
            or not isinstance(data.get('adopted'), dict)
            or not positive(data['adopted'].get('version_id'))
            or data['adopted']['version_id'] != target.after
            or not isinstance(data.get('waiting_again'), list)
            or not all(isinstance(v, str) for v in data['waiting_again'])):
        raise ValueError('Core returned an unexpected adoption identity or result shape.')
    return data['waiting_again']
