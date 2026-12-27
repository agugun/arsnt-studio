"""The study overview above the workflow (#31): progress, what needs attention, what can run next and why the rest
waits. Everything here is read from the board snapshot. The rules are Core's (arsnt/core/studies.py) and only
restated here: a task is ready when all it depends on is done; `match` and `forecast` are optional, and a study
completes without them if they were never started; `match` can be completed as skipped (no production history).
Engineering decisions stay in Core: this module explains the board, it decides nothing.
"""
from __future__ import annotations

import json
import shlex
from dataclasses import dataclass, field
from . import review_decision as rd

OPTIONAL = ('match', 'forecast')            # Core's OPTIONAL
UNTOUCHED = ('waiting', 'ready')            # Core: an optional task in these states was never started

FLOW_NOTE = ("Counts the study's workflow tasks. A simulation's own progress in OPM Flow is not part of it: see the "
             'run task.')


@dataclass(frozen=True)
class Progress:
    done: int
    applicable: int
    total: int
    excluded: tuple = ()        # (task, why) left out of the applicable count

    @property
    def text(self) -> str:
        if self.applicable == 0:
            return f'No applicable tasks ({self.total} recorded): nothing to count yet.'
        return f'{self.done} of {self.applicable} applicable tasks done'

    @property
    def definition(self) -> str:
        """What the denominator is, in words."""
        base = f'Applicable: the study\'s {self.total} recorded tasks'
        if not self.excluded:
            return base + ', none left out. ' + FLOW_NOTE
        left = '; '.join(f'{task} ({why})' for task, why in self.excluded)
        return f'{base}, less {left}. ' + FLOW_NOTE


@dataclass(frozen=True)
class Line:
    """One line of the overview: a heading, or an item that can link to its target."""
    text: str
    target: tuple | None = None         # ('task', name) | ('request', id) | ('review', review, kind, core_id)
                                        # | ('feedback', id) | ('copy', command); None for a heading or plain text
    heading: bool = False
    tone: str = ''                      # '', 'warn' or 'fail', for the item's status colour


def _result(task: dict) -> dict:
    try:
        value = json.loads(task.get('result_json') or '{}')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def is_complete(snapshot) -> bool:
    """Core's completion condition on the tasks as they are now: every task done, or optional and never started.
    Core marks a study complete when it holds, but can reopen work afterwards and leave the mark (#31 review)."""
    return snapshot['study'].get('status') == 'complete' and all(
        t['status'] == 'done' or (t['task'] in OPTIONAL and t['status'] in UNTOUCHED) for t in snapshot['tasks'])


def progress(snapshot) -> Progress:
    tasks = snapshot['tasks']
    complete = is_complete(snapshot)
    excluded = []
    for t in tasks:
        if t['status'] == 'done' and _result(t).get('skipped'):
            excluded.append((t['task'], f"skipped: {_result(t)['skipped']}"))
        elif complete and t['task'] in OPTIONAL and t['status'] in UNTOUCHED:
            excluded.append((t['task'], 'optional, never started: the study completed without it'))
    left_out = {task for task, _ in excluded}
    counted = [t for t in tasks if t['task'] not in left_out]
    return Progress(sum(t['status'] == 'done' for t in counted), len(counted), len(tasks), tuple(excluded))


def _open_comments(snapshot) -> list[dict]:
    """Open review comments on the study's models: the Reviews data, which covers fluid, geo, res and well. Core's
    status summary leaves res out, so it is only the fallback."""
    pending = snapshot.get('pending_reviews') or {}
    if 'feedback' in pending:
        return [f for f in pending['feedback'] if (f.get('status') or 'open') == 'open']
    return list(snapshot.get('open_feedback') or [])


def _waits_on_modeler(comment: dict) -> bool:
    if 'waiting_on' in comment:             # the Reviews data
        return comment['waiting_on'] == 'Modeler'
    return bool(comment.get('waits_on_modeler'))       # Core's status projection


def _blocked_by(task: dict, requests: list) -> str:
    """The requests the task still waits on; Core's note can name one already resolved (#31 review)."""
    mine = [r for r in requests if r['from_task'] == task['task']]
    if mine:
        return ': waiting for ' + ', '.join(f"request #{r['id']} ({r['to_task']})" for r in mine)
    return f": {task['note']}" if task.get('note') else ' by an open request'


def attention(snapshot) -> list[Line]:
    """What needs a person or an answer now: human reviews, review comments the modeler owes, failed tasks, blocked
    tasks and open requests."""
    lines = []
    pending = snapshot.get('pending_reviews') or {}
    reviews = [Line(f"{m['kind']} {m['model_name']} v{m['version']} (version ID {m['version_id']}) is QC ready: "
                    f'waiting for your review', ('review', 'Model QC', m['kind'], m['version_id']), tone='warn')
               for m in pending.get('models') or []]
    reviews += [Line(f"Initial state of deck #{d['id']} ({d['name']}) is waiting for your decision"
                     + (f" again: accepted by {d.get('was') or 'someone'}, but since then {d['since']}; "
                        f"{rd.next_step(d)}"
                        if d.get('since') else ''),                   # its acceptance no longer the deck's (#73)
                     ('review', 'Initial state', 'deck', d['id']), tone='warn')
                for d in pending.get('decks') or []]
    comments = _open_comments(snapshot)
    reviews += [Line(f"Feedback #{f['id']} on {f['model_kind']} {f['model_name']} (version ID {f['version_id']}) "
                     f'waits on the reviewer', ('feedback', f['id']), tone='warn')
                for f in comments if not _waits_on_modeler(f)]
    if reviews:
        lines += [Line('Human reviews', heading=True), *reviews]
    modeler = [Line(f"Feedback #{f['id']} on {f['model_kind']} {f['model_name']} (version ID {f['version_id']}) "
                    f'waits on the modeler', ('feedback', f['id']))
               for f in comments if _waits_on_modeler(f)]
    if modeler:
        lines += [Line('Review comments waiting on the modeler', heading=True), *modeler]
    failed = [Line(f"{t['task']} failed" + (f": {t['note']}" if t.get('note') else ''), ('task', t['task']),
                   tone='fail') for t in snapshot['tasks'] if t['status'] == 'failed']
    if failed:
        lines += [Line('Failed tasks', heading=True), *failed]
    requests = snapshot.get('requests') or []
    blocked = [Line(f"{t['task']} is blocked" + _blocked_by(t, requests), ('task', t['task']), tone='warn')
               for t in snapshot['tasks'] if t['status'] == 'blocked']
    asks = [Line(f"Request #{r['id']}: {r['from_task']} asks {r['to_task']} ({r['kind']}): {r['message']}",
                 ('request', r['id'])) for r in requests]
    if blocked or asks:
        lines += [Line('Agent requests', heading=True), *blocked, *asks]
    return lines


MODEL_REVIEW_NAMES = {'fluid': 'fluid', 'geo': 'geological', 'res': 'reservoir', 'well': 'well'}


def pending_model_actions(snapshot) -> list[Line]:
    """Only the existing pending-review projection supplies navigation targets."""
    actions = []
    for model in (snapshot.get('pending_reviews') or {}).get('models') or []:
        name = MODEL_REVIEW_NAMES.get(model['kind'])
        if name is not None:
            actions.append(Line(f"Review {name} model: {model['model_name']} v{model['version']} "
                                f"(version ID {model['version_id']})",
                                ('review', 'Model QC', model['kind'], model['version_id'])))
    return actions


def direct_model_review(snapshot) -> Line | None:
    """One unambiguous navigation shortcut, not a decision or a new readiness gate."""
    models = (snapshot.get('pending_reviews') or {}).get('models') or []
    actions = pending_model_actions(snapshot)
    return actions[0] if len(models) == len(actions) == 1 else None


ENGINEERING_COMPONENTS = (('geo', 'Geological'), ('fluid', 'Fluid'), ('res', 'Rock'), ('well', 'Well'))


@dataclass(frozen=True)
class ModelReviewRow:
    component: str
    revision: str
    state: str
    report: str
    action: Line | None = None


def engineering_model_reviews(snapshot) -> list[ModelReviewRow]:
    """Present recorded revisions; neither latest nor approved implies an adopted baseline."""
    versions = snapshot.get('model_versions')
    if versions is None:
        return [ModelReviewRow(name, 'Unavailable', 'Unknown', 'Unknown')
                for _, name in ENGINEERING_COMPONENTS]
    pending = {action.target[2:]: action for action in pending_model_actions(snapshot)}
    rows = []
    for kind, name in ENGINEERING_COMPONENTS:
        linked = [m for m in versions if m['kind'] == kind]
        if not linked:
            rows.append(ModelReviewRow(name, 'No linked revision', 'Not recorded', 'Not recorded'))
            continue
        for m in linked:
            report = m.get('has_qc_report')
            rows.append(ModelReviewRow(
                name, f"{m['model_name']} v{m['version']} (ID {m['version_id']})",
                m.get('status') or 'Unknown',
                'Recorded' if report else 'Not recorded' if report is not None else 'Unknown',
                pending.get((kind, m['version_id'])),
            ))
    return rows


def next_steps(snapshot) -> list[Line]:
    """Ready tasks, then each waiting task and what it waits for."""
    tasks = snapshot['tasks']
    if is_complete(snapshot):
        return [Line('The study is complete.')]
    status = {t['task']: t['status'] for t in tasks}
    lines = []
    ready = [Line(f"{t['task']} is ready to start" + (' (optional)' if t['task'] in OPTIONAL else ''),
                  ('task', t['task'])) for t in tasks if t['status'] == 'ready']
    running = [Line(f"{t['task']} is in progress", ('task', t['task'])) for t in tasks if t['status'] == 'in_progress']
    if ready or running:
        lines += [Line('Next', heading=True), *running, *ready]
    waiting = []
    for t in tasks:
        if t['status'] != 'waiting':
            continue
        deps = [d for d in (t.get('depends_on') or '').split(',') if d]
        open_deps = [f'{d} ({status.get(d, "not recorded")})' for d in deps if status.get(d) != 'done']
        if open_deps:
            why = 'waits for ' + ', '.join(open_deps)
        else:       # its dependencies are done: Core holds it for another reason, given in its note
            why = t.get('note') or 'waits: its dependencies are done, but Core has not made it ready'
        waiting.append(Line(f"{t['task']} {why}" + (' (optional)' if t['task'] in OPTIONAL else ''),
                            ('task', t['task'])))
    if waiting:
        lines += [Line('Waiting', heading=True), *waiting]
    if not lines:
        lines.append(Line('Nothing can start now: see what needs attention above.'))
    return lines


def empty_workspace(working_dir: str, config: str) -> list[Line]:
    """Guidance for a connected workspace with no study yet."""
    return [Line('This workspace has no study yet', heading=True),
            Line('To learn ARSNT on sample data, create a sample study in a terminal, then refresh:'),
            Line(f'cd {shlex.quote(working_dir)} && arsnt --config {shlex.quote(config)} study init SPE1 --sample spe1',
                 ('copy', f'cd {shlex.quote(working_dir)} && arsnt --config {shlex.quote(config)} study init SPE1 --sample spe1')),
            Line('Other samples: spe9, norne and spe10; arsnt samples studies says what each teaches and downloads.'),
            Line('Or ask your AI client in this workspace to start a study from your own data.')]


def not_connected() -> list[Line]:
    return [Line('No workspace connected', heading=True),
            Line('Open Config… (Ctrl+O) and choose the arsnt.toml of an ARSNT workspace.'),
            Line('No workspace yet? Create one with ARSNT Core: arsnt setup <folder>.')]
