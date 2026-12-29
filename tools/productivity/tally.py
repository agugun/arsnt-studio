"""Totals of an SPE1 action list (#285): actions, context switches, engineering and administrative, per step.

    python tools/productivity/tally.py docs/productivity/spe1-actions-1.2.csv

The list is the protocol's actions in order (docs/productivity/spe1-protocol.md). A context switch is counted each
time the application of an action differs from the one before; the engineer starts in the terminal.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter

COLUMNS = ('step', 'app', 'action', 'class', 'reason', 'evidence')
CLASSES = ('engineering', 'administrative')
EVIDENCE = ('run', 'driven', 'verified', 'code')


def read(path: str) -> list[dict]:
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for i, row in enumerate(rows, 2):
        if tuple(row) != COLUMNS or row['class'] not in CLASSES or row['evidence'] not in EVIDENCE \
                or not row['action'].strip():
            raise ValueError(f'{path}:{i}: not an action row: {row}')
    return rows


def tally(rows: list[dict]) -> dict:
    """{'steps': [(step, counts)], 'total': counts}; counts: actions, switches, engineering, administrative,
    reasons (administrative ones)."""
    steps: dict[str, Counter] = {}
    app = 'terminal'
    for row in rows:
        c = steps.setdefault(row['step'], Counter())
        c['actions'] += 1
        c[row['class']] += 1
        if row['class'] == 'administrative':
            c[f"reason:{row['reason']}"] += 1
        if row['app'] != app:
            c['switches'] += 1
            app = row['app']
    total = sum(steps.values(), Counter())
    return {'steps': list(steps.items()), 'total': total}


def table(result: dict) -> str:
    head = '| Step | Actions | Context switches | Engineering | Administrative |\n|---|---:|---:|---:|---:|'
    line = '| {} | {actions} | {switches} | {engineering} | {administrative} |'
    keys = ('actions', 'switches', 'engineering', 'administrative')
    rows = [line.format(s, **{k: c[k] for k in keys}) for s, c in result['steps']]
    t = result['total']
    rows.append(line.format('**Total**', **{k: t[k] for k in keys}))
    return '\n'.join([head, *rows])


def reasons(result: dict) -> str:
    t = result['total']
    return '\n'.join(f'- {k[7:]}: {v}' for k, v in sorted(t.items()) if k.startswith('reason:'))


if __name__ == '__main__':
    r = tally(read(sys.argv[1]))
    print(table(r))
    print()
    print('Administrative actions by reason:')
    print(reasons(r))
