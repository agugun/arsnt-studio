"""The study's workflow as a dependency graph (#29): nodes and edges from the board Core recorded, nothing assumed.

Edges come only from each task's recorded `depends_on`; the task order is used to place nodes in a stable order
within a column, never to decide what depends on what. A dependency naming a task the board doesn't have becomes an
explicit "not recorded" node, and tasks caught in a dependency cycle are marked, not ordered. A node's state is the
recorded task state, refined by the board's own records: a done match with a `skipped` result is skipped, and a
model or deck task whose result waits on a human review is shown as pending review. A state Studio doesn't know is
shown as itself. Engineering decisions stay in Core: this module only draws what the board says.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .collaboration import TASK_ORDER
from .overview import Line

# state key -> (icon, label, status word for the theme's colours)
STATES = {
    'complete': ('✓', 'complete', 'done'),
    'skipped': ('⤼', 'skipped', 'unknown'),
    'running': ('▶', 'running', 'in_progress'),
    'review': ('◆', 'pending human review', 'qc ready'),
    'ready': ('○', 'ready', 'ready'),
    'waiting': ('…', 'waiting', 'waiting'),
    'blocked': ('■', 'blocked', 'blocked'),
    'failed': ('✕', 'failed', 'failed'),
    'missing': ('?', 'not recorded', 'missing'),
    'unknown': ('?', 'unknown state', 'unknown'),
}
_RECORDED = {'done': 'complete', 'in_progress': 'running', 'ready': 'ready', 'waiting': 'waiting',
             'blocked': 'blocked', 'failed': 'failed'}


@dataclass
class Node:
    name: str
    state: str                      # a key of STATES
    status: str                     # the recorded state, as Core wrote it ('' for a missing node)
    deps: list = field(default_factory=list)
    note: str = ''
    column: int = 0
    row: int = 0
    in_cycle: bool = False
    review_waiting: bool = False    # a human review of this task's model or deck waits, whatever its state

    @property
    def icon(self) -> str:
        return STATES[self.state][0]

    @property
    def label(self) -> str:
        if self.state == 'unknown':
            return f'unknown state: {self.status}'
        if self.review_waiting and self.state != 'review':
            return f"{STATES[self.state][1]} · {STATES['review'][0]} review waiting"
        return STATES[self.state][1]

    @property
    def summary(self) -> str:
        """One line for the accessible list and the node's tooltip."""
        text = f'{self.name} — {self.icon} {self.label}'
        if self.in_cycle:
            text += ' — in a dependency cycle'
        if self.deps:
            text += ' — after ' + ', '.join(self.deps)
        return text


@dataclass
class Graph:
    nodes: dict                     # name -> Node
    edges: list                     # (from, to): the dependency `from` comes before `to`
    cycle: list                     # names of tasks in a dependency cycle
    missing: list                   # names depended on but not recorded

    def at(self, column: int, row: int) -> Node | None:
        return next((n for n in self.nodes.values() if (n.column, n.row) == (column, row)), None)

    def column(self, column: int) -> list:
        return sorted((n for n in self.nodes.values() if n.column == column), key=lambda n: n.row)

    @property
    def columns(self) -> int:
        return 1 + max((n.column for n in self.nodes.values()), default=-1)


def _result(task: dict) -> dict:
    try:
        value = json.loads(task.get('result_json') or '{}')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _order(name: str) -> tuple:
    return (TASK_ORDER.index(name) if name in TASK_ORDER else len(TASK_ORDER), name)


def _review_waits(task_name: str, snapshot) -> bool:
    pending = snapshot.get('pending_reviews') or {}
    return task_name in {m['kind'] for m in pending.get('models') or []} or \
        (task_name == 'deck' and bool(pending.get('decks')))


def node_state(task: dict, snapshot) -> str:
    status = task['status']
    if status == 'done':
        return 'skipped' if _result(task).get('skipped') else 'complete'
    if status in ('in_progress', 'ready', 'blocked') and _review_waits(task['task'], snapshot):
        return 'review'
    return _RECORDED.get(status, 'unknown')


def build(snapshot) -> Graph:
    nodes = {}
    for task in snapshot['tasks']:
        deps = [d.strip() for d in (task.get('depends_on') or '').split(',') if d.strip()]
        nodes[task['task']] = Node(task['task'], node_state(task, snapshot), task['status'], deps,
                                   task.get('note') or '', review_waiting=_review_waits(task['task'], snapshot))
    missing = sorted({d for n in list(nodes.values()) for d in n.deps if d not in nodes}, key=_order)
    for name in missing:
        nodes[name] = Node(name, 'missing', '')
    edges = [(d, n.name) for n in nodes.values() for d in n.deps]
    # columns: the longest chain of dependencies before each task (Kahn's algorithm); what is left is in a cycle
    indegree = {name: len(set(n.deps)) for name, n in nodes.items()}
    after = {name: [] for name in nodes}
    for d, t in set(edges):
        after[d].append(t)
    queue = sorted((name for name, k in indegree.items() if k == 0), key=_order)
    placed = set()
    while queue:
        name = queue.pop(0)
        placed.add(name)
        for t in sorted(after[name], key=_order):
            nodes[t].column = max(nodes[t].column, nodes[name].column + 1)
            indegree[t] -= 1
            if indegree[t] == 0:
                queue.append(t)
    cycle = sorted((name for name in nodes if name not in placed), key=_order)
    if cycle:
        last = 1 + max((nodes[n].column for n in placed), default=-1)
        for name in cycle:
            nodes[name].in_cycle = True
            nodes[name].column = last
    for column in range(1 + max((n.column for n in nodes.values()), default=-1)):
        for row, node in enumerate(sorted((n for n in nodes.values() if n.column == column),
                                          key=lambda n: _order(n.name))):
            node.row = row
    return Graph(nodes, edges, cycle, missing)


def details(snapshot, graph: Graph, name: str) -> list[Line]:
    """What a selected node opens: the task, its prerequisites, what blocks it, and its review and artifact links."""
    node = graph.nodes.get(name)
    if node is None:
        return []
    lines = [Line(f'{node.name} — {node.icon} {node.label}', heading=True)]
    if node.state == 'missing':
        dependents = sorted((t for d, t in graph.edges if d == name), key=_order)
        return lines + [Line(f'{", ".join(dependents)} depends on {name}, which this study has not recorded. '
                             f'Core decides the dependencies: ask in the study why.')]
    if node.note:
        lines.append(Line(f'Core\'s note: {node.note}'))
    lines.append(Line('Open in the workflow table', ('task', name)))
    lines.append(Line('Prerequisites', heading=True))
    if node.deps:
        for d in node.deps:
            dep = graph.nodes[d]
            lines.append(Line(f'{d} — {dep.icon} {dep.label}', ('task', d) if dep.state != 'missing' else None,
                              tone='' if dep.state in ('complete', 'skipped') else 'warn'))
    else:
        lines.append(Line('None: it can start first.'))
    blockers = []
    finished = node.state in ('complete', 'skipped')        # its prerequisites no longer hold it up
    if node.in_cycle:
        blockers.append(Line(f'{name} is in a dependency cycle ({", ".join(graph.cycle)}): none of them can become '
                             f'ready until Core\'s record changes.', tone='fail'))
    for d in ([] if finished else node.deps):
        dep = graph.nodes[d]
        if dep.state == 'missing':
            blockers.append(Line(f'{d} is not recorded in this study', tone='fail'))
        elif dep.state not in ('complete', 'skipped'):
            blockers.append(Line(f'{d} is {dep.label}', ('task', d), tone='fail' if dep.state == 'failed' else 'warn'))
    for r in snapshot.get('requests') or []:
        if r['from_task'] == name:
            blockers.append(Line(f"Request #{r['id']} to {r['to_task']} ({r['kind']}): {r['message']}",
                                 ('request', r['id']), tone='warn'))
    if node.state == 'failed':
        blockers.append(Line(f'{name} failed' + (f': {node.note}' if node.note else ''), tone='fail'))
    lines.append(Line('Blockers', heading=True))
    lines += blockers or [Line(f'None: it is {node.label}.' if finished else 'None recorded.')]
    pending = snapshot.get('pending_reviews') or {}
    links = [Line(f"Review {m['kind']} {m['model_name']} v{m['version']} (version ID {m['version_id']})",
                  ('review', 'Model QC', m['kind'], m['version_id']), tone='warn')
             for m in pending.get('models') or [] if m['kind'] == name]
    if name == 'deck':
        links += [Line(f"Review the initial state of deck #{d['id']} ({d['name']})",
                       ('review', 'Initial state', 'deck', d['id']), tone='warn') for d in pending.get('decks') or []]
    links += [Line(f"Feedback #{f['id']} on {f['model_kind']} {f['model_name']} (waits on "
                   f"{(f.get('waiting_on') or 'the modeler').lower()})", ('feedback', f['id']))
              for f in pending.get('feedback') or [] if f['model_kind'] == name and f.get('status') == 'open']
    if node.state in ('complete', 'skipped') and _recorded_result(snapshot, name):
        links.append(Line(f'Its recorded result in Artifacts', ('artifacts',)))
    lines.append(Line('Reviews and artifacts', heading=True))
    lines += links or [Line('None.')]
    return lines


def _recorded_result(snapshot, name: str) -> bool:
    task = next((t for t in snapshot['tasks'] if t['task'] == name), None)
    return bool(task and _result(task))
