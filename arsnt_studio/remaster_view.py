"""A Remaster in Studio's existing pages (#75, agugun/arsnt#355): its stages in the workflow graph, its status, blockers
and outputs in the overview, and what is safe to copy, all from Core's record (`arsnt remaster status --json`).

Core owns the Remaster: its stages, their dependencies, statuses and reasons, its outputs and which datasets can be
copied. This module only words what Core recorded. Studio offers no transfer: the engineer chooses and copies files
outside Studio.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from . import graph as gm
from .evidence import Evidence
from .overview import Line

STAGE_STATE = {'done': 'complete', 'failed': 'failed', 'skipped': 'skipped', 'unavailable': 'unavailable'}
TONE = {'failed': 'fail', 'skipped': 'warn', 'unavailable': 'warn'}
PACKAGE_ONLY = ('pvt', 'scal', 'completions')


@dataclass(frozen=True)
class ComparisonVerdict:
    """Core's recorded comparison outcome, kept separate from stage execution (#80)."""
    kind: str       # 'match' | 'differs' | 'partial' | 'not-run' | 'unavailable' | 'failed' | 'unverified'
    tone: str       # 'ok' | 'warn' | 'fail'
    icon: str       # '✓' | '✕' | '⚠' | '⤼' | '⊘'
    badge: str      # concise label for the header next to completion progress
    summary: str    # explanation for the Comparison section
    levels: tuple[Line, ...] = ()


def _format_failure_detail(detail, reason: str | None) -> str:
    parts = []
    if reason:
        parts.append(str(reason))
    if isinstance(detail, dict):
        if detail.get('error'):
            parts.append(str(detail['error']))
        failed = detail.get('failed')
        if isinstance(failed, list) and failed:
            shown = ', '.join(str(x) for x in failed[:8])
            if len(failed) > 8:
                shown += f' (+{len(failed) - 8} more)'
            parts.append(f'failed: {shown}')
    elif isinstance(detail, list) and detail:
        names = [str(s.get('section', s)) if isinstance(s, dict) else str(s) for s in detail[:6]]
        shown = ', '.join(names)
        if len(detail) > 6:
            shown += f' (+{len(detail) - 6} more)'
        parts.append(f'sections: {shown}')
    return '; '.join(parts)


def _record_days(rec) -> int | float | None:
    """Return Core's recorded restart time in days (plural `days`, or legacy singular `day`), preserving 0/0.0."""
    if not isinstance(rec, dict):
        return None
    for key in ('days', 'day'):
        val = rec.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return val
    return None


def _format_match_detail(detail) -> str:
    if not isinstance(detail, dict):
        return ''
    parts = []
    recs = detail.get('records')
    if isinstance(recs, dict):
        src = recs.get('source') or recs.get('original')
        reb = recs.get('rebuilt')
        src_days, reb_days = _record_days(src), _record_days(reb)
        if src_days is not None and reb_days is not None:
            parts.append(f'day {src_days} vs {reb_days}')
        if recs.get('from') and recs['from'] != 'the runs':
            parts.append(str(recs['from']))
    if isinstance(detail.get('vectors_compared'), int) and isinstance(detail.get('times_compared'), int):
        parts.append(f"{detail['vectors_compared']} vectors across {detail['times_compared']} times")
    return '; '.join(parts)


def _verdict_from_checks(checks: list[dict], *, explicit_fail: bool = False,
                         explicit_incomplete: bool = False) -> ComparisonVerdict:
    matched, differed, skipped, unavailable, unverified = [], [], [], [], []
    level_lines = []
    for c in checks:
        name = c['check']
        cst = c.get('status')
        passed = c.get('passed')
        creason = c.get('reason')
        cdetail = c.get('detail')
        if passed is False or cst == 'failed':
            differed.append(name)
            extra = _format_failure_detail(cdetail, creason)
            level_lines.append(Line(f'{name} — ✕ differs' + (f': {extra}' if extra else ''),
                                    ('stage', 'compare'), tone='fail'))
        elif cst == 'done' and passed is True:
            matched.append(name)
            extra = _format_match_detail(cdetail)
            level_lines.append(Line(f'{name} — ✓ match' + (f' ({extra})' if extra else ''),
                                    ('stage', 'compare'), tone='ok'))
        elif cst == 'skipped':
            skipped.append(name)
            level_lines.append(Line(f"{name} — ⤼ skipped: {creason or 'no reason recorded'}",
                                    ('stage', 'compare'), tone='warn'))
        elif cst == 'unavailable':
            unavailable.append(name)
            level_lines.append(Line(f"{name} — ⊘ unavailable: {creason or 'no reason recorded'}",
                                    ('stage', 'compare'), tone='warn'))
        else:
            unverified.append(name)
            level_lines.append(Line(f"{name} — ? unverified: {creason or 'no result recorded'}",
                                    ('stage', 'compare'), tone='warn'))

    if differed or explicit_fail:
        tail = []
        if skipped:
            tail.append(f"{len(skipped)} skipped ({', '.join(skipped)})")
        if unavailable:
            tail.append(f"{len(unavailable)} unavailable ({', '.join(unavailable)})")
        if unverified:
            tail.append(f"{len(unverified)} unverified ({', '.join(unverified)})")
        head = f"differs ({', '.join(differed)})" if differed else 'differs'
        badge = f"✕ Comparison: {head}" + (f"; {', '.join(tail)}" if tail else '')
        summary_parts = [f"Differences recorded at {', '.join(differed)}" if differed
                         else 'Core recorded a comparison failure']
        if skipped:
            summary_parts.append(f"skipped: {', '.join(skipped)}")
        if unavailable:
            summary_parts.append(f"unavailable: {', '.join(unavailable)}")
        if unverified:
            summary_parts.append(f"unverified: {', '.join(unverified)}")
        summary = '; '.join(summary_parts) + '. Stage completion does not mean the rebuilt deck matches the source.'
        return ComparisonVerdict('differs', 'fail', '✕', badge, summary, tuple(level_lines))

    if skipped or unavailable or unverified or explicit_incomplete:
        counts = []
        if matched:
            counts.append(f'{len(matched)} matched')
        if unavailable:
            counts.append(f'{len(unavailable)} unavailable')
        if skipped:
            counts.append(f'{len(skipped)} skipped')
        if unverified:
            counts.append(f'{len(unverified)} unverified')
        gaps = []
        if unavailable:
            gaps.append(f"{len(unavailable)} unavailable ({', '.join(unavailable)})")
        if skipped:
            gaps.append(f"{len(skipped)} skipped ({', '.join(skipped)})")
        if unverified:
            gaps.append(f"{len(unverified)} unverified ({', '.join(unverified)})")
        badge = f"⚠ Comparison: partial ({', '.join(counts)})" if counts else '⚠ Comparison: incomplete'
        gap_text = f"; {', '.join(gaps)}" if gaps else ''
        summary = (f"Only {len(matched)} of {len(checks)} recorded levels matched{gap_text}. "
                   f"Remaining levels are not verified.")
        return ComparisonVerdict('partial', 'warn', '⚠', badge, summary, tuple(level_lines))

    total = len(checks)
    badge = f'✓ Comparison: match ({len(matched)} of {total} levels)'
    summary = f"All {total} recorded comparison levels matched ({', '.join(matched)})."
    return ComparisonVerdict('match', 'ok', '✓', badge, summary, tuple(level_lines))


def comparison_verdict(r: dict) -> ComparisonVerdict:
    """Word Core's recorded comparison verdict and per-level checks without ever inferring a match from stage completion.
    Reads Core's top-level `comparison` block (agugun/arsnt#393) when present, and falls back to `compare.detail.checks`
    for records from Core 01979ac or earlier."""
    compare = _stage(r, 'compare')
    rebuild = _stage(r, 'rebuild')

    cmp = r.get('comparison')
    if isinstance(cmp, dict) and isinstance(cmp.get('verdict'), str):
        v = cmp['verdict']
        reason = cmp.get('reason')
        raw_checks = cmp.get('checks')
        checks = [c for c in raw_checks if isinstance(c, dict) and isinstance(c.get('check'), str)] \
            if isinstance(raw_checks, list) else []
        if v == 'not_recorded':
            why = reason or 'This Remaster was run before ARSNT recorded a comparison verdict.'
            return ComparisonVerdict(
                kind='unverified', tone='warn', icon='⚠',
                badge='⚠ Comparison: unverified (not recorded)',
                summary=f'Not verified: {why}',
            )
        if v == 'not_run':
            if compare is not None and compare.get('status') == 'failed':
                why = compare.get('reason') or reason or 'no reason recorded'
                return ComparisonVerdict(
                    kind='failed', tone='fail', icon='✕',
                    badge='✕ Comparison: failed',
                    summary=f'Comparison stage failed: {why}.',
                    levels=(Line(f'compare — ✕ failed: {why}', ('stage', 'compare'), tone='fail'),),
                )
            if compare is not None and compare.get('status') == 'unavailable':
                why = compare.get('reason') or reason or 'no reason recorded'
                return ComparisonVerdict(
                    kind='unavailable', tone='warn', icon='⊘',
                    badge='⊘ Comparison: unavailable',
                    summary=f'Not verified: comparison unavailable ({why}).',
                    levels=(Line(f'compare — ⊘ unavailable: {why}', ('stage', 'compare'), tone='warn'),),
                )
            why = reason or (compare.get('reason') if compare else None) or 'nothing was compared'
            no_rebuild = r.get('rebuild') is False or 'rebuild' in why.lower() and '--rebuild' in why.lower()
            if no_rebuild:
                return ComparisonVerdict(
                    kind='not-run', tone='warn', icon='⤼',
                    badge='⤼ Comparison: not run (no --rebuild)',
                    summary='Not verified: rebuild and comparison were not run (run with --rebuild to verify deck, '
                            'static, init and dynamic equivalence).',
                    levels=(Line(f'compare — ⤼ skipped: {why}', ('stage', 'compare'), tone='warn'),),
                )
            return ComparisonVerdict(
                kind='not-run', tone='warn', icon='⤼',
                badge=f'⤼ Comparison: not run ({why})',
                summary=f'Not verified: comparison was not run ({why}).',
                levels=(Line(f'compare — ⤼ skipped: {why}', ('stage', 'compare'), tone='warn'),),
            )
        if checks:
            return _verdict_from_checks(checks, explicit_fail=(v == 'differs'),
                                        explicit_incomplete=(v == 'incomplete'))
        return ComparisonVerdict(
            kind='unverified', tone='warn', icon='⚠',
            badge='⚠ Comparison: unverified (no level results recorded)',
            summary='Not verified: Core recorded no per-level comparison checks. Stage completion does not mean the '
                    'rebuilt deck matches the source.',
        )

    if compare is None:
        return ComparisonVerdict(
            kind='unverified', tone='warn', icon='⚠',
            badge='⚠ Comparison: unverified (no compare stage recorded)',
            summary='Not verified: no compare stage was recorded in this Remaster.',
        )

    st = compare.get('status')
    reason = compare.get('reason')
    if st == 'failed':
        why = reason or 'no reason recorded'
        return ComparisonVerdict(
            kind='failed', tone='fail', icon='✕',
            badge='✕ Comparison: failed',
            summary=f'Comparison stage failed: {why}.',
            levels=(Line(f'compare — ✕ failed: {why}', ('stage', 'compare'), tone='fail'),),
        )
    if st == 'unavailable':
        why = reason or 'no reason recorded'
        return ComparisonVerdict(
            kind='unavailable', tone='warn', icon='⊘',
            badge='⊘ Comparison: unavailable',
            summary=f'Not verified: comparison unavailable ({why}).',
            levels=(Line(f'compare — ⊘ unavailable: {why}', ('stage', 'compare'), tone='warn'),),
        )
    if st == 'skipped':
        why = reason or 'no reason recorded'
        no_rebuild = r.get('rebuild') is False or (
            rebuild is not None and rebuild.get('status') == 'skipped'
            and 'rebuild' in (rebuild.get('reason') or '').lower()
        )
        if no_rebuild:
            return ComparisonVerdict(
                kind='not-run', tone='warn', icon='⤼',
                badge='⤼ Comparison: not run (no --rebuild)',
                summary='Not verified: rebuild and comparison were not run (run with --rebuild to verify deck, static, '
                        'init and dynamic equivalence).',
                levels=(Line(f'compare — ⤼ skipped: {why}', ('stage', 'compare'), tone='warn'),),
            )
        return ComparisonVerdict(
            kind='not-run', tone='warn', icon='⤼',
            badge=f'⤼ Comparison: skipped ({why})',
            summary=f'Not verified: comparison was skipped ({why}).',
            levels=(Line(f'compare — ⤼ skipped: {why}', ('stage', 'compare'), tone='warn'),),
        )
    if st != 'done':
        return ComparisonVerdict(
            kind='unverified', tone='warn', icon='⚠',
            badge=f'⚠ Comparison: unverified (status {st or "unknown"})',
            summary='Not verified: comparison stage status is unknown. Stage completion does not imply a match.',
        )

    detail = compare.get('detail')
    raw_checks = detail.get('checks') if isinstance(detail, dict) else None
    checks = [c for c in raw_checks if isinstance(c, dict) and isinstance(c.get('check'), str)] \
        if isinstance(raw_checks, list) else []
    if not checks:
        return ComparisonVerdict(
            kind='unverified', tone='warn', icon='⚠',
            badge='⚠ Comparison: unverified (no level results recorded)',
            summary='Not verified: this record contains no per-level comparison results (older record or incomplete '
                    'evidence). Stage completion does not mean the rebuilt deck matches the source.',
        )

    explicit_fail = isinstance(detail, dict) and detail.get('passed') is False
    return _verdict_from_checks(checks, explicit_fail=explicit_fail)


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
    if name == 'compare':
        verdict = comparison_verdict(r)
        lines.append(Line('Comparison', heading=True))
        lines.append(Line(verdict.badge, tone=verdict.tone))
        lines.append(Line(verdict.summary, tone=verdict.tone))
        lines += list(verdict.levels)
    lines.append(Line('Evidence', heading=True))
    lines += [Line(f'Open {e}', ('remaster-file', e)) for e in stage.get('evidence') or []] or [Line('None recorded.')]
    return lines


def _source(r: dict) -> str:
    src = r.get('source') or {}
    sha = (src.get('sha256') or '')[:12]
    return f"{src.get('name') or 'unknown deck'}" + (f' (sha256 {sha}…)' if sha else '')


def summary(r: dict) -> str:
    done = sum(1 for s in r['stages'] if s['status'] == 'done')
    verdict = comparison_verdict(r)
    return (f"{r['name']}  |  Remaster  |  {r['status']}  |  {done} of {len(r['stages'])} stages done\n"
            f"Source: {_source(r)}  |  {verdict.badge}")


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
    verdict = comparison_verdict(r)
    lines = [Line(f"Remaster {r['name']} of {_source(r)} — {r['status']}", heading=True)]
    failed = [s for s in r['stages'] if s['status'] == 'failed']
    lines += [Line(f"{s['name']} failed: {s.get('reason') or 'no reason recorded'}", ('stage', s['name']), tone='fail')
              for s in failed]
    if not failed:
        lines.append(Line('No stage failed (execution).'))
    lines.append(Line('Comparison', heading=True))
    report_target = ('remaster-report',) if (r.get('outputs') or {}).get('report') else None
    lines.append(Line(verdict.summary, report_target, tone=verdict.tone))
    lines += list(verdict.levels)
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
    verdict = comparison_verdict(r)
    if stage:
        s = _stage(r, stage) or {}
        facts['stage'] = {k: s.get(k) for k in ('name', 'status', 'reason', 'depends_on', 'evidence')}
        if stage == 'compare':
            facts['comparison'] = {'verdict': verdict.kind, 'summary': verdict.badge,
                                   'checks': (s.get('detail') or {}).get('checks') if isinstance(s.get('detail'), dict) else None}
        label = f"Remaster {r['name']} stage {stage} ({s.get('status')})"
    else:
        facts['stages'] = [{k: s.get(k) for k in ('name', 'status', 'reason')} for s in r['stages']]
        facts['comparison'] = {'verdict': verdict.kind, 'summary': verdict.badge}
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
