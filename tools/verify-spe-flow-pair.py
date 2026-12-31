"""Opt-in real Flow initialization-to-Studio check; no native UI or acceptance.

Uses the pinned Core checkout's existing public SPE1/SPE9 test templates with the suite's
QC-report stand-ins. Flow itself is real. Only disposable fixture model approvals are
performed by those templates. The initial-state review must remain pending.
"""
from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def git_head(repo):
    return subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(root):
    # SQLite WAL readers may update the transient WAL-index/read-lock bytes in
    # the database's shared-memory sidecar without modifying database content.
    # Exclude only that exact sidecar: the database, WAL, rollback journal,
    # and every stored engineering artifact remain subject to byte comparison.
    # Core's test templates leave connections open in this process. Close them first: closed by the garbage collector
    # between two snapshots, the last one would fold the WAL into the database. With none open, a read-only reader
    # leaves an empty WAL behind: no content, so no change. A WAL that holds anything is compared (#322).
    gc.collect()
    shm, wal = root / 'opm.db-shm', root / 'opm.db-wal'
    return {str(p.relative_to(root)): sha(p) for p in root.rglob('*')
            if p.is_file() and p != shm and not (p == wal and p.stat().st_size == 0)}


def csv_rows(text):
    rows = list(csv.reader(io.StringIO(text)))
    assert len(rows) > 1 and all(len(row) == len(rows[0]) for row in rows)
    return len(rows) - 1


def check_case(root, build, name):
    from tests import template
    from arsnt_studio import init_data, init_zones_data, mobile_water_data, sim_state_data, well_data
    from arsnt_studio.backend import Connection, parse_contract

    root.mkdir()
    result = template._with_qc(build, root)
    assert result.get('init_view') and not result.get('init_view_error'), result.get('init_view_error')
    assert result['init_review'] == 'waiting'
    deck_id = result['deck_id']
    well_id = result['models']['well']
    config = root / 'arsnt.toml'
    config.write_text(
        f'[paths]\ndatabase = {json.dumps(str(root / "opm.db"))}\n'
        f'file_store = {json.dumps(str(root / "files"))}\n', encoding='utf-8')
    connection = Connection.load(config)

    def cli(*args):
        proc = subprocess.run(
            [sys.executable, '-c', 'import sys; from arsnt.cli import main; main(sys.argv[1:])',
             '--config', str(config), *args, '--json'],
            cwd=root, text=True, capture_output=True, timeout=120)
        assert proc.returncode == 0, (args, proc.returncode, proc.stderr[-3000:])
        return proc

    def parse(parser, proc, *args, **kwargs):
        return parser(proc.stdout, proc.returncode, *args, stderr=proc.stderr, **kwargs)

    before = snapshot(root)
    proc = cli('contract')
    contract = parse_contract(proc.stdout, proc.returncode, connection, stderr=proc.stderr)
    assert contract['contract'] == 1
    for check in (init_data.check_declaration, well_data.check_declaration,
                  init_zones_data.check_zones_declaration, mobile_water_data.check_mobile_water_declaration):
        check(contract)
    sim_state_data.check_state_declaration(contract, owner='deck')

    deck = str(deck_id)
    data = parse(init_data.parse_dataset, cli('deck', 'qc-data', deck), deck_id)
    assert data['init_view']['status'] == 'available' and data['init_view']['current'] is True
    assert data['init_review']['state'] == 'pending'
    for key in ('independent_fip', 'depth_profiles', 'region_references', 'table_coverage', 'completions'):
        assert data[key]['status'] == 'available', (name, key, data[key].get('reason'))
    exports = {key: csv_rows(export(data)) for key, export in (
        ('fip', init_data.export_fip_csv), ('independent_fip', init_data.export_independent_fip_csv),
        ('profiles', init_data.export_depth_profiles_csv), ('connections', init_data.export_connections_csv),
        ('deck_checks', init_data.export_deck_checks_csv))}

    listing = parse(sim_state_data.parse_listing, cli('deck', 'init-state', deck), deck_id, owner='deck')
    assert listing['view_current'] is True
    assert listing['steps'][0]['index'] == 0 and 'PRESSURE' in listing['steps'][0]['keywords']
    flow_files = {}
    for suffix in ('INIT', 'EGRID', 'UNRST'):
        path = Path(listing['files'][suffix]['path'])
        assert path.is_relative_to(connection.file_store) and path.is_file() and path.stat().st_size > 0
        flow_files[suffix] = sha(path)
    sl = parse(sim_state_data.parse_slice,
               cli('deck', 'init-state', deck, '--kw', 'PRESSURE', '--layer', '1'),
               deck_id, 0, 'PRESSURE', 'layer', 1, owner='deck')
    assert sl['view_sha256'] == listing['view_sha256'] and sl['stats']['count'] > 0

    zones = parse(init_zones_data.parse_zones, cli('deck', 'init-zones', deck), deck_id)
    assert zones['view_sha256'] == listing['view_sha256'] and zones['view_current'] is True
    assert zones['layers']['status'] == 'available' and zones['layers']['rows']
    exports['by_layer_and_zone'] = csv_rows(init_zones_data.export_csv(zones, init_zones_data.fluid_table))

    water = parse(mobile_water_data.parse_mobile_water, cli('deck', 'init-mobile-water', deck), deck_id)
    assert water['view_sha256'] == listing['view_sha256'] and water['view_current'] is True
    assert water['judged'] is False and water['regions']
    exports['mobile_water'] = csv_rows(mobile_water_data.export_csv(water))

    well = parse(well_data.parse_dataset, cli('well', 'qc-data', str(well_id)), well_id)
    exports['wells'] = csv_rows(well_data.export_wells_csv(well))
    exports['well_completions'] = csv_rows(well_data.export_completions_csv(well))

    after = snapshot(root)
    assert before == after, ('Read-only files changed', sorted(k for k in before.keys() | after.keys()
                                                               if before.get(k) != after.get(k)))
    return {'case': name, 'contract': contract['contract'], 'schema': contract['schema'],
            'grid': listing['grid'], 'flow_output_sha256': flow_files, 'csv_data_rows': exports,
            'sqlite_sha256': sha(connection.database), 'read_only': True,
            'initialization_review': 'pending', 'engineering_acceptance': 'not_evaluated'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', required=True, type=Path, help='Clean, editable Core checkout')
    parser.add_argument('--core-sha', required=True, help='Expected full Core commit SHA')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Do not disable Python assertions')
    core = args.core.resolve(strict=True)
    studio = Path(__file__).resolve().parents[1]
    if git_head(core) != args.core_sha:
        parser.error('Core commit differs from the approved pin')
    for repo in (core, studio):
        if subprocess.check_output(['git', '-C', str(repo), 'status', '--porcelain', '--untracked-files=no'],
                                   text=True).strip():
            parser.error(f'Tracked changes in {repo}; use a clean checkout')
    flow = shutil.which('flow')
    if not flow:
        parser.error('Real OPM Flow is required; no simulated/skipped pass')
    version = subprocess.check_output([flow, '--version'], stderr=subprocess.STDOUT, text=True, timeout=30).strip()
    import opm.io.ecl  # noqa: F401 - fail if the actual output reader is unavailable
    import arsnt
    import arsnt_studio
    assert Path(arsnt.__file__).resolve().is_relative_to(core)
    assert Path(arsnt_studio.__file__).resolve().is_relative_to(studio)
    sys.path.insert(0, str(core))
    from tests import spe1_template, spe9_template
    print(json.dumps({'core': git_head(core), 'studio': git_head(studio), 'flow': version}), flush=True)
    with tempfile.TemporaryDirectory(prefix='arsnt-flow-pair-') as tmp:
        for name, build in (('SPE1', spe1_template._build), ('SPE9', spe9_template._build)):
            print(json.dumps(check_case(Path(tmp) / name, build, name), sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
