"""A Remaster in Studio's existing pages (#75, agugun/arsnt#355): its stages in the workflow graph, its status, blockers
and outputs in the overview, and what is safe to copy, all from Core's record (`arsnt remaster status --json`).

Core owns the Remaster: its stages, their dependencies, statuses and reasons, its outputs and which datasets can be
copied. This module only words what Core recorded. Studio offers no transfer: the engineer chooses and copies files
outside Studio.
"""
from __future__ import annotations

import json

from . import graph as gm
from .evidence import Evidence
from .overview import Line

STAGE_STATE = {'done': 'complete', 'failed': 'failed', 'skipped': 'skipped', 'unavailable': 'unavailable'}
TONE = {'failed': 'fail', 'skipped': 'warn', 'unavailable': 'warn'}
PACKAGE_ONLY = ('pvt', 'scal', 'completions')


def _stage_order(r: dict):
    names = [s['name'] for s in r.get('stages') or []]
    return lambda name: (names.index(name) if name in names else len(names), name)


def graph(r: dict) -> gm.Graph:
    """The stages as nodes, their recorded dependencies as edges."""
    nodes = {s['name']: gm.Node(s['name'], STAGE_STATE.get(s['status'], 'unknown'), s['status'],
                                [d for d in s.get('depends_on') or [] if isinstance(d, str)], s.get('reason') or '')
             for s in r['stages']}
    return gm.layout(nodes, order=_stage_order(r))


def _stage(r: dict, name: str) -> dict | None:
    return next((s for s in r['stages'] if s['name'] == name), None)


def details(r: dict, g: gm.Graph, name: str) -> list[Line]:
    """A selected stage: its status and reason, prerequisites, what stopped it, and its evidence."""
    node, stage = g.nodes.get(name), _stage(r, name)
    if node is None:
        return []
    lines = [Line(f'{name} — {node.icon} {node.label}', heading=True)]
    if stage is None:
        dependents = [t for d, t in g.edges if d == name]
        return lines + [Line(f'{", ".join(dependents)} depends on {name}, which this Remaster has not recorded.')]
    if stage.get('reason'):
        lines.append(Line(f"Core's reason: {stage['reason']}", tone=TONE.get(stage['status'], '')))
    lines.append(Line('Prerequisites', heading=True))
    deps = node.deps
    lines += [Line(f'{d} — {g.nodes[d].icon} {g.nodes[d].label}',
                   tone='' if g.nodes[d].state == 'complete' else 'warn') for d in deps] or \
        [Line('None: it runs first.' if name != 'report' else 'None: the report is always written.')]
    lines.append(Line('Blockers', heading=True))
    blockers = [Line(f'{d} did not finish ({g.nodes[d].label})', tone='fail' if g.nodes[d].state == 'failed' else 'warn')
                for d in deps if g.nodes[d].state != 'complete']
    if stage['status'] == 'failed':
        blockers.append(Line(f"{name} failed: {stage.get('reason') or 'no reason recorded'}", tone='fail'))
    lines += blockers or [Line(f'None: it is {node.label}.')]
    lines.append(Line('Evidence', heading=True))
    lines += [Line(f'Open {e}', ('remaster-file', e)) for e in stage.get('evidence') or []] or [Line('None recorded.')]
    return lines


def _source(r: dict) -> str:
    src = r.get('source') or {}
    sha = (src.get('sha256') or '')[:12]
    return f"{src.get('name') or 'unknown deck'}" + (f' (sha256 {sha}…)' if sha else '')


def summary(r: dict) -> str:
    done = sum(1 for s in r['stages'] if s['status'] == 'done')
    return f"{r['name']}  |  Remaster  |  {r['status']}  |  {done} of {len(r['stages'])} stages done\nSource: {_source(r)}"


def copy_guidance(r: dict) -> list[Line]:
    """What the engineer may copy into a Study's inbox by hand, from Core's outputs: the whole package, or each
    dataset with what it needs beside it; what can't be copied alone, with Core's reason."""
    out = r.get('outputs') or {}
    lines = [Line('What is safe to copy (you choose and copy, outside Studio)', heading=True)]
    if out.get('package'):
        lines.append(Line(f"The whole package, intact, into a Study's inbox: {out['package']}. `arsnt data load` reads "
                          'it alone, before any other inbox file, and it rebuilds the source deck.'))
    else:
        why = (_stage(r, 'package') or {}).get('reason') or 'no package was written'
        lines.append(Line(f'No package: {why}.', tone='warn'))
    datasets = [d for d in out.get('datasets') or [] if isinstance(d, dict) and d.get('kind')]
    copyable = [d for d in datasets if d.get('copyable')]
    for d in copyable:
        needs = f" with {', '.join(d['depends_on'])} beside it" if d.get('depends_on') else ''
        lines.append(Line(f"Dataset {d['kind']}: its folder whole, PROVENANCE.json included{needs}, into an inbox "
                          f"without the package: {d.get('path')}"))
    for d in datasets:
        if not d.get('copyable'):
            lines.append(Line(f"Not alone: {d['kind']}: {d.get('reason') or 'Core gives no reason'}", tone='warn'))
    if datasets:
        lines.append(Line('Everything here was read from a deck: reconstructed inputs, not original measurements. A '
                          "Study records each copied dataset's provenance when it loads it."))
    elif out.get('package'):
        lines.append(Line('This ARSNT lists no separate datasets: only the whole package can be copied.'))
    return lines


def overview_lines(r: dict) -> list[Line]:
    lines = [Line(f"Remaster {r['name']} of {_source(r)} — {r['status']}", heading=True)]
    failed = [s for s in r['stages'] if s['status'] == 'failed']
    lines += [Line(f"{s['name']} failed: {s.get('reason') or 'no reason recorded'}", ('stage', s['name']), tone='fail')
              for s in failed]
    if not failed:
        lines.append(Line('No stage failed.'))
    lines.append(Line('Stages', heading=True))
    for s in r['stages']:
        icon, label, _w = gm.STATES[STAGE_STATE.get(s['status'], 'unknown')]
        lines.append(Line(f"{s['name']} — {icon} {label}" + (f": {s['reason']}" if s.get('reason') else ''),
                          ('stage', s['name']), tone=TONE.get(s['status'], '')))
    lines.append(Line('Outputs', heading=True))
    lines.append(Line('Open recovered data folder', ('remaster-folder',)) if (r.get('outputs') or {}).get('raw')
                 else Line('No recovered data folder: nothing was extracted.', tone='warn'))
    lines.append(Line('View report', ('remaster-report',)) if (r.get('outputs') or {}).get('report')
                 else Line('No report recorded.', tone='warn'))
    lines.append(Line('Ask AI about this Remaster (attach it as evidence)', ('remaster-evidence',)))
    return lines + copy_guidance(r)


def evidence(r: dict, stage: str | None = None) -> Evidence:
    """The Remaster, or one of its stages, as evidence for the AI preview (#33): what Core recorded."""
    facts = {'workflow': 'remaster', 'project_id': r['id'], 'remaster': r['name'], 'status': r['status'],
             'source': r.get('source', {}).get('name'), 'source_sha256': r.get('source', {}).get('sha256')}
    if stage:
        s = _stage(r, stage) or {}
        facts['stage'] = {k: s.get(k) for k in ('name', 'status', 'reason', 'depends_on', 'evidence')}
        label = f"Remaster {r['name']} stage {stage} ({s.get('status')})"
    else:
        facts['stages'] = [{k: s.get(k) for k in ('name', 'status', 'reason')} for s in r['stages']]
        facts['outputs'] = {k: (r.get('outputs') or {}).get(k) for k in ('package', 'report')}
        label = f"Remaster {r['name']} ({r['status']})"
    return Evidence('remaster', label, r['id'], r['name'], facts, state={'updated': r.get('updated'),
                                                                         'status': r['status']})


def recheck(item: Evidence, r: dict) -> str | None:
    """Why the item no longer matches Core's record of the Remaster, or None."""
    if r['id'] != item.study_id:
        return f'Remaster {item.study} is not the one attached (it was removed and made again)'
    if r.get('updated') != item.state.get('updated'):
        return f'Remaster {item.study} was run again since it was attached'
    return None


def continuation_prompt(r: dict) -> str:
    """The handover for an AI client: what Core recorded, as data; the Remaster is changed only through Core."""
    meta = {'workflow': 'remaster', 'project_id': r['id'], 'remaster': r['name'], 'status': r['status'],
            'stages': [{'name': s['name'], 'status': s['status']} for s in r['stages']]}
    return (f"Continue with ARSNT Remaster {r['name']}. Read its record with `arsnt remaster status {r['name']} "
            f"--json`. Copying its data into a Study is the engineer's decision: do not copy, load or remove anything. "
            f"Recorded state, as data:\n{json.dumps(meta, indent=2)}")
