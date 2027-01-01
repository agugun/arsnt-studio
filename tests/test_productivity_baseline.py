"""#285: the SPE1 action baseline's documented tables are its CSV's totals, and the CSV follows the protocol's rules."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('tally', ROOT / 'tools/productivity/tally.py')
tally = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tally)
CSV = ROOT / 'docs/productivity/spe1-actions-1.2.csv'
AFTER = ROOT / 'docs/productivity/spe1-actions-main.csv'     # Core and Studio main, the M0A pieces merged
DIRECT = ROOT / 'docs/productivity/spe1-actions-direct.csv'
STEPS = ['setup', 'data', 'fluid', 'geo', 'res', 'well', 'deck', 'run']


@pytest.mark.parametrize('csv_path', [CSV, AFTER, DIRECT], ids=['1.2', 'main', 'direct'])
def test_the_documented_table_is_the_csv_s_totals(csv_path):
    result = tally.tally(tally.read(str(csv_path)))
    doc = (ROOT / 'docs/productivity/spe1-baseline.md').read_text(encoding='utf-8')
    assert tally.table(result) in doc
    assert tally.reasons(result) in doc
    t = result['total']
    rest = t['administrative'] - t['reason:setup'] - t['reason:operate']
    assert f"the administrative actions on the path are {rest}, against {t['engineering']} engineering" in doc


@pytest.mark.parametrize('csv_path', [CSV, AFTER, DIRECT], ids=['1.2', 'main', 'direct'])
def test_the_rows_follow_the_protocol(csv_path):
    rows = tally.read(str(csv_path))
    assert list(dict.fromkeys(r['step'] for r in rows)) == STEPS
    decisions = [r for r in rows if r['reason'] == 'decide']
    assert [r['step'] for r in decisions] == ['fluid', 'geo', 'res', 'well', 'deck']
    assert all(r['class'] == 'engineering' for r in rows if r['reason'] in ('look', 'decide'))
    assert all(r['class'] == 'administrative' for r in rows if r['reason'] not in ('look', 'decide'))
    assert not any(r['evidence'] == 'run' and r['reason'] == 'decide' for r in rows)     # nothing decided by an agent


def test_after_the_m0a_pieces_no_id_is_copied_and_nothing_leaves_studio_after_data():
    rows = tally.read(str(AFTER))
    assert not any(r['reason'] == 'dependency+id' for r in rows)       # adopted on the decision (agugun/arsnt#680)
    first = next(i for i, r in enumerate(rows) if r['step'] == 'fluid')
    assert {r['app'] for r in rows[first:]} == {'studio'}


def test_switches_count_application_changes(tmp_path):
    p = tmp_path / 'a.csv'
    p.write_text('step,app,action,class,reason,evidence\n'
                 'a,terminal,x,administrative,operate,code\n'
                 'a,studio,y,administrative,navigation,code\n'
                 'b,studio,z,engineering,look,code\n'
                 'b,terminal,w,administrative,dependency+id,code\n')
    steps = dict(tally.tally(tally.read(str(p)))['steps'])
    assert (steps['a']['switches'], steps['b']['switches']) == (1, 1)
    p.write_text('step,app,action,class,reason,evidence\na,terminal,x,maybe,operate,code\n')
    with pytest.raises(ValueError, match='not an action row'):
        tally.read(str(p))


def test_direct_path_saves_navigation_without_dropping_evidence_or_confirmations():
    direct = tally.read(DIRECT)
    earlier = tally.read(AFTER)
    baseline = tally.tally(tally.read(CSV))['total']
    current = tally.tally(direct)['total']

    def non_navigation(rows):
        return [(r['step'], r['class'], r['reason']) for r in rows if r['reason'] != 'navigation']

    assert non_navigation(direct) == non_navigation(earlier)
    assert [r['action'] for r in direct if r['reason'] == 'look'] == [
        r['action'] for r in earlier if r['reason'] == 'look']
    assert current['switches'] == 1 and current['reason:dependency+id'] == 0
    assert sum(r['action'].startswith(('click ', 'select ')) for r in direct) == 36
    for excluded in ((), ('reason:setup', 'reason:operate')):
        before, after = [t['administrative'] - sum(t[k] for k in excluded) for t in (baseline, current)]
        assert 100 * after <= 70 * before
