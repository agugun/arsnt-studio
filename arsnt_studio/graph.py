"""The study's workflow as a dependency graph (#29): nodes and edges from the board Core recorded, nothing assumed.

Edges come only from each task's recorded `depends_on`; the task order is used to place nodes in a stable order
within a column, never to decide what depends on what. A dependency naming a task the board doesn't have becomes an
explicit "not recorded" node, and tasks caught in a dependency cycle are marked, not ordered. A node's state is the
recorded task state, refined only by its own result: a done match with a `skipped` result is skipped. A human review
waiting on the task's model or deck is a separate mark, never a replacement for the state (Codex's review). A state
Studio doesn't know is shown as itself. Blockers follow Core's rules (arsnt/core/studies.py): a waiting task waits
for its prerequisites; a blocked task for its own open requests; a task can't complete while requests addressed to
it are open. Engineering decisions stay in Core: this module only draws what the board says.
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
    'review': ('◆', 'review waiting', 'qc ready'),       # a mark beside the state, not a state
    'ready': ('○', 'ready', 'ready'),
    'waiting': ('…', 'waiting', 'waiting'),
    'blocked': ('■', 'blocked', 'blocked'),
    'failed': ('✕', 'failed', 'failed'),
    'unavailable': ('∅', 'unavailable', 'unknown'),     # a Remaster stage that couldn't run here (#75)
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
    cycle_with: list = field(default_factory=list)      # the tasks of its cycle, itself included
    review_waiting: bool = False    # a human review of this task's model or deck waits, whatever its state

    @property
    def icon(self) -> str:
        return STATES[self.state][0]

    @property
    def label(self) -> str:
        if self.state == 'unknown':
            return f'unknown state: {self.status}'
        if self.review_waiting:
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
    """The recorded state; a waiting review is Node.review_waiting, beside it."""
    status = task['status']
    if status == 'done':
        return 'skipped' if _result(task).get('skipped') else 'complete'
    return _RECORDED.get(status, 'unknown')


def _strong_components(names, after) -> list:
    """Tarjan's strongly connected components: a cycle is a component of more than one task, or a self-loop."""
    index, low, on, stack, comps, counter = {}, {}, set(), [], [], [0]

    def visit(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on.add(v)
        for w in after[v]:
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            comps.append(comp)

    for v in names:
        if v not in index:
            visit(v)
    return comps


def build(snapshot) -> Graph:
    nodes = {}
    for task in snapshot['tasks']:
        deps = [d.strip() for d in (task.get('depends_on') or '').split(',') if d.strip()]
        nodes[task['task']] = Node(task['task'], node_state(task, snapshot), task['status'], deps,
                                   task.get('note') or '', review_waiting=_review_waits(task['task'], snapshot))
    return layout(nodes)


def layout(nodes: dict, order=_order) -> Graph:
    """Place nodes in columns by the dependencies they record (a study's tasks, or a Remaster's stages, #75); order
    only places nodes within a column."""
    _order = order
    missing = sorted({d for n in list(nodes.values()) for d in n.deps if d not in nodes}, key=_order)
    for name in missing:
        nodes[name] = Node(name, 'missing', '')
    edges = [(d, n.name) for n in nodes.values() for d in n.deps]
    after = {name: sorted({t for d, t in edges if d == name}, key=_order) for name in nodes}
    comps = _strong_components(sorted(nodes, key=_order), after)
    comp_of = {name: i for i, comp in enumerate(comps) for name in comp}
    cycle = []
    for comp in comps:
        if len(comp) > 1 or comp[0] in after[comp[0]]:
            members = sorted(comp, key=_order)
            cycle += members
            for name in members:
                nodes[name].in_cycle, nodes[name].cycle_with = True, members
    # columns: the longest chain of prerequisites over the components; a cycle's tasks share one column, and
    # the tasks after it come after it
    comp_after = {i: set() for i in range(len(comps))}
    for d, t in edges:
        if comp_of[d] != comp_of[t]:
            comp_after[comp_of[d]].add(comp_of[t])
    indegree = {i: 0 for i in comp_after}
    for i, outs in comp_after.items():
        for j in outs:
            indegree[j] += 1
    column = {i: 0 for i in comp_after}
    queue = [i for i, k in indegree.items() if k == 0]
    while queue:
        i = queue.pop(0)
        for j in sorted(comp_after[i]):
            column[j] = max(column[j], column[i] + 1)
            indegree[j] -= 1
            if indegree[j] == 0:
                queue.append(j)
    for name in nodes:
        nodes[name].column = column[comp_of[name]]
    cycle = sorted(cycle, key=_order)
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
    requests = snapshot.get('requests') or []
    if node.in_cycle:
        blockers.append(Line(f'{name} is in a dependency cycle ({", ".join(node.cycle_with)}): none of them can '
                             f'become ready until Core\'s record changes.', tone='fail'))
    if node.status == 'waiting':            # Core: ready when everything it depends on is done
        for d in node.deps:
            dep = graph.nodes[d]
            if dep.state == 'missing':
                blockers.append(Line(f'{d} is not recorded in this study', tone='fail'))
            elif dep.status != 'done':
                blockers.append(Line(f'{d} is {dep.label}' + (' (in a cycle)' if dep.in_cycle else ''), ('task', d),
                                     tone='fail' if dep.state == 'failed' else 'warn'))
    if node.status == 'blocked':            # Core: until its own requests are resolved
        mine = [r for r in requests if r['from_task'] == name]
        blockers += [Line(f"Its request #{r['id']} to {r['to_task']} ({r['kind']}): {r['message']}",
                          ('request', r['id']), tone='warn') for r in mine]
        if not mine:
            blockers.append(Line(f'blocked: {node.note}' if node.note else 'blocked by a request', tone='warn'))
    if node.status in ('ready', 'in_progress'):     # Core: it can't complete while requests to it are open
        blockers += [Line(f"Request #{r['id']} from {r['from_task']} ({r['kind']}) must be resolved before {name} "
                          f"can complete: {r['message']}", ('request', r['id']), tone='warn')
                     for r in requests if r['to_task'] == name]
    if node.status == 'failed':
        blockers.append(Line(f'{name} failed' + (f': {node.note}' if node.note else ''), tone='fail'))
    lines.append(Line('Blockers', heading=True))
    lines += blockers or [Line(f'None: it is {node.label}.' if node.status == 'done' else 'None recorded.')]
    pending = snapshot.get('pending_reviews') or {}
    links = [Line(f"Review {m['kind']} {m['model_name']} v{m['version']} (version ID {m['version_id']})",
                  ('review', 'Model QC', m['kind'], m['version_id']), tone='warn')
             for m in pending.get('models') or [] if m['kind'] == name]
    if name == 'deck':
        links += [Line(f"Review the initial state of deck #{d['id']} ({d['name']})"
                       + (f" again: {d['since']}" if d.get('since') else ''),          # #73
                       ('review', 'Initial state', 'deck', d['id']), tone='warn') for d in pending.get('decks') or []]
    links += [Line(f"Feedback #{f['id']} on {f['model_kind']} {f['model_name']} (waits on "
                   f"{(f.get('waiting_on') or 'the modeler').lower()})", ('feedback', f['id']))
              for f in pending.get('feedback') or [] if f['model_kind'] == name and f.get('status') == 'open']
    artifact = _result_artifact(snapshot, name)
    if artifact:
        links.append(Line(f'Its recorded result in Artifacts: {artifact[1]}', artifact[0]))
    lines.append(Line('Reviews and artifacts', heading=True))
    lines += links or [Line('None.')]
    return lines


def _result_artifact(snapshot, name: str) -> tuple | None:
    """The catalog entry of the record the task's result names, as (target, words). The target is ('artifact', kind,
    prefix, needle): the catalog row of that kind whose reference starts with prefix and contains needle, as
    artifacts.read_catalog writes them. None when the result names no artifact (a skipped match, say)."""
    task = next((t for t in snapshot['tasks'] if t['task'] == name), None)
    result = _result(task) if task and task['status'] == 'done' else {}
    if result.get('run_id') is not None:
        return ('artifact', 'Run folder', f"Run #{result['run_id']} ", ''), f"run #{result['run_id']}"
    if result.get('deck_id') is not None:
        return ('artifact', 'Deck', f"Deck #{result['deck_id']} ", ''), f"deck #{result['deck_id']}"
    if result.get('version_id') is not None:
        return (('artifact', 'Model QC', f'{name} ', f"(ID {result['version_id']},"),
                f"QC report of version ID {result['version_id']}")
    return None
