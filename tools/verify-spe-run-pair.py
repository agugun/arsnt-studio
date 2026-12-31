"""Opt-in: real OPM Flow simulation runs, stored by Core and read by Studio's own parsers (#314, #316).

SPE1 and SPE9 run to their end. SPE1 is also killed partway, killed and settled by a new session, stopped with
`arsnt runs stop`, and refused by Flow. Uses the pinned Core
checkout's public test templates, with the suite's QC report stand-ins and test-only model and initial-state approvals
in disposable workspaces: not an engineering acceptance, a native desktop check or a productivity measurement.
"""
from __future__ import annotations

import argparse
import json
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

pair = runpy.run_path(str(Path(__file__).with_name('verify-spe-flow-pair.py')))
CUT = 'simulation_did_not_reach_its_end'
git_head, snapshot, csv_rows = pair['git_head'], pair['snapshot'], pair['csv_rows']


def workspace(root, build):
    """A disposable workspace with the case's deck, its initial state accepted by the check itself: (config, deck id)."""
    from arsnt.core import config as cfgmod
    from arsnt.core import db
    from arsnt.deck.init_review import accept
    from tests import template

    root.mkdir()
    built = template._with_qc(build, root)
    assert built.get('init_view') and not built.get('init_view_error'), built.get('init_view_error')
    config = root / 'arsnt.toml'
    config.write_text(f'[paths]\ndatabase = {json.dumps(str(root / "opm.db"))}\n'
                      f'file_store = {json.dumps(str(root / "files"))}\n', encoding='utf-8')
    cfg = cfgmod.load(str(config))
    con = db.connect(cfg.database)
    try:
        accept(cfg, con, built['deck_id'], 'automated-check')
    finally:
        con.close()
    return cfg, config, built['deck_id']


def run(cfg, deck_id, stop_at_step=None, how='kill', config=None):
    """Run the deck in Flow through Core's service, to its end or until its log reaches a report step. Then `how`:
    'kill' kills it, 'new session' also leaves it to another service to settle, 'command' uses `arsnt runs stop`."""
    from arsnt import cli
    from arsnt.servers.sim_server import SimService
    from arsnt.sim import runner

    sim = SimService(cfg)
    try:
        run_id = sim.run_simulation(deck_id)['run_id']
        if stop_at_step is not None:
            proc, log, end = sim.procs[run_id], sim._run(run_id)['log_path'], time.monotonic() + 120
            while runner.progress(log).get('report_step', 0) < stop_at_step:
                assert proc.poll() is None and time.monotonic() < end, 'Flow ended before it could be killed'
                time.sleep(0.005)
            if how == 'command':
                try:
                    cli.main(['--config', str(config), 'runs', 'stop', str(run_id)])
                except SystemExit as e:
                    assert e.code == 0, ('arsnt runs stop', e.code)
            else:
                proc.kill()
            if how != 'kill':
                proc.wait(30)
                other = SimService(cfg)
                try:
                    answer = other.wait(run_id, timeout_s=60)
                    row = other._run(run_id)
                finally:
                    other.con.close()
                assert row['status'] == 'failed', row
                return row, answer
        answer = sim.wait(run_id, timeout_s=900)
        row = sim._run(run_id)
        assert row['status'] in ('stored', 'failed'), row
        return row, answer
    finally:
        sim.con.close()


def compare(data, smspec):
    """Every vector Studio reads equals Flow's own summary file. Returns (vectors, points)."""
    from opm.io.ecl import ESmry

    flow = ESmry(str(smspec))
    days = [float(x) for x in flow['TIME']]
    points = 0
    for name, series in data['series'].items():
        want = [(d, float(v)) for d, v in zip(days, flow[name], strict=True) if v == v]    # NaN isn't stored
        got = list(zip(series['time_days'], series['values'], strict=True))
        assert got == want, (name, 'differs from the summary file')
        points += len(got)
    want = {k for k in flow.keys() if any(v == v for v in flow[k])} - {'TIME', 'YEARS', 'DAY', 'MONTH', 'YEAR',
                                                                       'TIMESTEP'}
    assert set(data['series']) == want, sorted(want ^ set(data['series']))[:20]
    return len(data['series']), points


def read(root, config, row, complete):
    """What Studio reads of the run, with every stored file unchanged by it."""
    from arsnt_studio import sim_data, sim_state_data
    from arsnt_studio.backend import Connection, parse_contract

    connection, run_id = Connection.load(config), row['id']

    def cli(*args):
        return subprocess.run([sys.executable, '-c', 'import sys; from arsnt.cli import main; main(sys.argv[1:])',
                               '--config', str(config), *args, '--json'],
                              cwd=root, text=True, capture_output=True, timeout=120)

    def parse(parser, proc, *args, **kwargs):
        return parser(proc.stdout, proc.returncode, *args, stderr=proc.stderr, **kwargs)

    before = snapshot(root)
    proc = cli('contract')
    contract = parse_contract(proc.stdout, proc.returncode, connection, stderr=proc.stderr)
    sim_data.check_declaration(contract)
    sim_state_data.check_state_declaration(contract)
    data = parse(sim_data.parse_dataset, cli('results', 'qc-data', str(run_id)), run_id)
    evq = data['execution_vs_qc']
    assert data['run']['status'] == row['status'] and evq['returncode'] == row['returncode']
    assert evq['qc_evaluated'] is False and evq['human_review_required'] is True
    out = {'status': row['status'], 'returncode': row['returncode'], 'log_state': data['log_diagnostics'].get('state'),
           'report_step': data['log_diagnostics'].get('report_step'),
           'report_steps': data['log_diagnostics'].get('report_steps'), 'scope_gaps': data['scope_gaps']}
    if complete:
        assert row['status'] == 'stored' and row['returncode'] == 0 and out['log_state'] == 'finished', out
        out['vectors'], out['points'] = compare(data, row['smspec_path'])
        assert data['numerical_diagnostics']['status'] == 'available'
        assert evq['simulation_ended'] is True and CUT not in data['scope_gaps'], out
        out['material_balance'] = {p['phase']: p['status'] for p in data['material_balance']['phases']}
        # tested, whatever the verdict: that is the engineer's to read
        assert {'oil', 'water', 'gas'} <= {p for p, s in out['material_balance'].items() if s != 'not_tested'}, out
        out['csv_data_rows'] = {k: csv_rows(f(data)) for k, f in (
            ('numerical', sim_data.export_numerical_csv), ('material_balance', sim_data.export_material_balance_csv),
            ('summary_checks', sim_data.export_summary_checks_csv),
            ('controls', sim_data.export_operational_controls_csv))}
        listing = parse(sim_state_data.parse_listing, cli('results', 'state', str(run_id)), run_id)
        last = listing['steps'][-1]['index']
        sl = parse(sim_state_data.parse_slice, cli('results', 'state', str(run_id), '--step', str(last), '--kw',
                                                   'PRESSURE', '--layer', '1'),
                   run_id, last, 'PRESSURE', 'layer', 1)
        assert sl['stats']['count'] > 0
        out['restart_steps'], out['grid'] = len(listing['steps']), listing['grid']
    else:                                    # an execution that failed is never shown as results
        assert row['status'] == 'failed' and row['returncode'] != 0 and out['log_state'] != 'finished', out
        assert data['series'] == {} and data['counts']['total_points'] == 0
        assert 'no_summary_results' in data['scope_gaps']
        assert evq['simulation_ended'] is False and CUT in data['scope_gaps'], out
    after = snapshot(root)
    assert before == after, ('Studio reads changed files', sorted(k for k in before.keys() | after.keys()
                                                                  if before.get(k) != after.get(k)))
    return {**out, 'read_only': True, 'engineering_acceptance': 'not_evaluated'}


def refusing_flow(root, flow):
    """Real Flow given an option it refuses, after the options Core records and checks."""
    script = root / 'flow-refusing'
    script.write_text(f'#!/bin/sh\nexec {json.dumps(flow)} "$@" --arsnt-no-such-option=1\n', encoding='utf-8')
    script.chmod(0o755)
    return str(script)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', required=True, type=Path, help='Clean, editable Core checkout')
    parser.add_argument('--core-sha', required=True, help='Expected full Core commit SHA')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Do not disable Python assertions')
    core, studio = args.core.resolve(strict=True), Path(__file__).resolve().parents[1]
    if git_head(core) != args.core_sha:
        parser.error('Core commit differs from the pin')
    for repo in (core, studio):
        if subprocess.check_output(['git', '-C', str(repo), 'status', '--porcelain', '--untracked-files=no'],
                                   text=True).strip():
            parser.error(f'Tracked changes in {repo}; use a clean checkout')
    flow = shutil.which('flow')
    if not flow:
        parser.error('Real OPM Flow is required; no simulated/skipped pass')
    version = subprocess.check_output([flow, '--version'], stderr=subprocess.STDOUT, text=True, timeout=30).strip()
    import arsnt
    import arsnt_studio
    import opm.io.ecl  # noqa: F401 - fail if the actual output reader is unavailable
    assert Path(arsnt.__file__).resolve().is_relative_to(core)
    assert Path(arsnt_studio.__file__).resolve().is_relative_to(studio)
    sys.path.insert(0, str(core))
    from tests import spe1_template, spe9_template
    print(json.dumps({'core': git_head(core), 'studio': git_head(studio), 'flow': version}), flush=True)

    def show(case, started, result):
        print(json.dumps({'case': case, 'seconds': round(time.monotonic() - started, 1), **result}, sort_keys=True),
              flush=True)

    with tempfile.TemporaryDirectory(prefix='arsnt-run-pair-') as tmp:
        for name, build in (('SPE1', spe1_template._build), ('SPE9', spe9_template._build)):
            t0, root = time.monotonic(), Path(tmp) / name
            cfg, config, deck_id = workspace(root, build)
            row, _ = run(cfg, deck_id)
            show(f'{name} complete', t0, read(root, config, row, complete=True))
            if name == 'SPE1':
                t0 = time.monotonic()
                row, answer = run(cfg, deck_id, stop_at_step=3)
                assert answer['ok'] is False
                show('SPE1 killed partway', t0, read(root, config, row, complete=False))
                for case, how, note in (('SPE1 killed, settled by a new session', 'new session', 'it stopped before'),
                                        ('SPE1 stopped with arsnt runs stop', 'command', 'stopped by')):
                    t0 = time.monotonic()
                    row, answer = run(cfg, deck_id, stop_at_step=3, how=how, config=config)
                    assert note in (row['note'] or ''), row['note']
                    show(case, t0, read(root, config, row, complete=False))
                t0, cfg.flow_bin = time.monotonic(), refusing_flow(root, flow)
                row, answer = run(cfg, deck_id)
                assert answer['ok'] is False
                show('SPE1 refused by Flow', t0, read(root, config, row, complete=False))


if __name__ == '__main__':
    main()
