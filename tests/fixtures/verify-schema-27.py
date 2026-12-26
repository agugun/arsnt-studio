"""Generate schema-27 contract recordings and verify actual Core-to-Studio reads.

Run against source checkouts of Core #525 (6b00984) and schema-26 Core #494
(351df14). No Flow run, field-model validation, or production workspace.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import site
import sys
import tempfile

from arsnt.core import db, models
from arsnt_studio.backend import Connection, StudyReader, readonly, check_schema
from arsnt_studio import fluid_data, rock_data, well_data, sim_data, init_data


def cli(config, *args):
    return subprocess.run([sys.executable, '-m', 'arsnt.cli', '--config', str(config), *args],
                          capture_output=True, text=True, check=False)


def recording(config, path, expected_exit):
    r = cli(config, 'contract', '--json')
    assert r.returncode == expected_exit, r.stderr
    value = json.loads(r.stdout)
    # Only disposable paths are replaced. The command declarations and
    # workspace state are the actual Core response, including its recovery.
    text = json.dumps(value, indent=2).replace(str(config.parent), '{workspace}') + '\n'
    path.write_text(text)
    return value


def seed(database, store):
    with closing(db.connect(database)) as con:
        fluid = models.create_version(con, 'fluid', 'Synthetic fluid',
                                      dict(unit_system='METRIC', phases='OIL,WATER,GAS'))['version_id']
        geo = models.create_version(con, 'geo', 'Synthetic grid', dict(unit_system='METRIC',
            grid_type='cartesian', nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))['version_id']
        rock = models.create_version(con, 'res', 'Synthetic rock',
                                     dict(unit_system='METRIC', geo_version_id=geo))['version_id']
        well = models.create_version(con, 'well', 'Synthetic well',
                                     dict(unit_system='METRIC', geo_version_id=geo))['version_id']
        models.write_tables(con, 'res', rock, 'swof', [
            dict(satnum=1, sw=.2, krw=0, krow=1, pcow=0),
            dict(satnum=1, sw=.8, krw=.5, krow=0, pcow=0)])
        # Synthetic approvals solely to satisfy deck FK/state constraints, as in
        # Core's test_init_qc_dataset. No actual engineering acceptance.
        report = store/'synthetic-qc.html'
        report.write_text('Synthetic fixture only')
        rep_id = con.execute("INSERT INTO files(path,sha256,kind,size_bytes) VALUES (?,?,?,?)",
                             (str(report), hashlib.sha256(report.read_bytes()).hexdigest(),
                              'qc_report', report.stat().st_size)).lastrowid
        for kind, vid in (('fluid', fluid), ('geo', geo), ('well', well), ('res', rock)):
            con.execute(f"UPDATE {kind}_model_versions SET status='qc_ready', qc_json='{{}}', "
                        "qc_report_file_id=? WHERE id=?", (rep_id, vid))
            con.execute("INSERT INTO approvals(model_kind,version_id,decision,reviewer,comment,qc_report_file_id)"
                        " VALUES (?,?,'approved','fixture','Synthetic only',?)", (kind, vid, rep_id))
        deck = models.create_deck(con, 'Synthetic deck', 'Synthetic smoke', {}, fluid, geo, well, rock)['id']
        run_dir = store/'synthetic-run'
        run_dir.mkdir()
        run = con.execute("INSERT INTO runs(deck_id,status,out_dir) VALUES (?, 'stored', ?)",
                          (deck, str(run_dir))).lastrowid
        con.execute("INSERT INTO results(run_id,vector,time_days,value) VALUES (?,?,?,?)",
                    (run, 'FOPR', 0, 12))
        (store/'studies'/'Synthetic').mkdir(parents=True)
        study = con.execute("INSERT INTO studies(name,requirement,spec_json,folder) VALUES (?,?,?,?)",
                            ('Synthetic', 'Synthetic smoke', '{}', str(store/'studies'/'Synthetic'))).lastrowid
        con.commit()
    return fluid, rock, well, run, deck, study


def digest(database, store):
    return (hashlib.sha256(database.read_bytes()).hexdigest(),
            [(str(f.relative_to(store)), hashlib.sha256(f.read_bytes()).hexdigest())
             for f in sorted(store.rglob('*')) if f.is_file()])


def verify(config, ids):
    connection = Connection.load(config)
    before = digest(connection.database, connection.file_store)
    reader = StudyReader(connection)
    reader._verified_cli()
    assert reader.contract['schema'] == 27 and reader.contract['workspace']['state'] == 'current'
    fluid, rock, well, run, deck, study = ids
    for module, method, identity in (
        (fluid_data, reader.read_fluid_qc_data, fluid),
        (rock_data, reader.read_rock_qc_data, rock),
        (well_data, reader.read_well_qc_data, well),
        (sim_data, reader.read_sim_qc_data, run),
        (init_data, reader.read_init_qc_data, deck),
    ):
        data = method(identity)
        assert data['schema'] == module.SCHEMA
        print(method.__name__, 'actual CLI payload accepted')
    assert reader.list_studies()[0]['name'] == 'Synthetic'
    assert reader.snapshot(study)['study']['name'] == 'Synthetic'
    with readonly(connection.database) as con:
        assert check_schema(con) == 27
    assert before == digest(connection.database, connection.file_store)
    print('Board and five real readers; unchanged database/store')


def main():
    assert db.schema_version() == 27
    old_core = Path(sys.argv[1]).resolve()
    fixtures = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root/'home'
        home.mkdir()
        # Preserve the active interpreter's already-installed user-site extras
        # while isolating Core's backup/config paths in the disposable HOME.
        user_site = site.getusersitepackages()
        os.environ['PYTHONPATH'] = os.pathsep.join(filter(None, (os.environ.get('PYTHONPATH'), user_site)))
        os.environ['HOME'] = str(home)
        os.environ['XDG_DATA_HOME'] = str(home/'data')
        os.environ['XDG_CONFIG_HOME'] = str(home/'config')
        launcher = root/'arsnt'
        launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n')
        launcher.chmod(0o755)
        os.environ['PATH'] = str(root) + os.pathsep + os.environ['PATH']
        for name in ('fresh', 'upgraded'):
            p = root/name
            p.mkdir()
            database, store, config = p/'opm.db', p/'store', p/'arsnt.toml'
            store.mkdir()
            config.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
            if name == 'fresh':
                db.init_db(database)
                ids = seed(database, store)
                recording(config, fixtures/'contract-1-schema-27.json', 0)
            else:
                env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(old_core), user_site)))
                subprocess.run([sys.executable, '-c',
                                'from arsnt.core import db; import sys; assert db.schema_version()==26; db.init_db(sys.argv[1])',
                                str(database)], env=env, check=True)
                # Seed on the older schema using that Core's models, not
                # simulated PRAGMA changes. Seed helper uses only older APIs.
                env['PYTHONPATH'] += os.pathsep + str(fixtures.parents[1])
                ids = tuple(json.loads(subprocess.check_output(
                    [sys.executable, '-c',
                     'import runpy,sys,json; from pathlib import Path; '
                     'm=runpy.run_path(sys.argv[1]); print(json.dumps(m["seed"](Path(sys.argv[2]),Path(sys.argv[3]))))',
                     str(Path(__file__).resolve()), str(database), str(store)], env=env, text=True)))
                before = digest(database, store)
                # Verify the matching older pair before changing only Core.
                current_path = os.environ['PYTHONPATH']
                try:
                    os.environ['PYTHONPATH'] = env['PYTHONPATH']
                    legacy = StudyReader(Connection.load(config))
                    legacy._verified_cli()
                    assert legacy.contract['schema'] == 26
                    assert legacy.read_fluid_qc_data(ids[0])['schema'] == fluid_data.SCHEMA
                    assert legacy.read_rock_qc_data(ids[1])['schema'] == rock_data.SCHEMA
                    assert legacy.snapshot(ids[-1])['study']['name'] == 'Synthetic'
                finally:
                    os.environ['PYTHONPATH'] = current_path
                assert before == digest(database, store)
                print('Matching legacy schema 26: actual board, fluid and rock reads unchanged')
                state = recording(config, fixtures/'contract-1-upgrade-schema-27.json', 2)
                assert state['workspace']['state'] == 'upgrade' and state['workspace']['schema'] == 26
                try:
                    StudyReader(Connection.load(config))._verified_cli()
                except ValueError as exc:
                    assert 'schema 27' in str(exc), exc
                else:
                    raise AssertionError('pending schema migration was accepted')
                assert before == digest(database, store)
                # Only Core performs the real migration on this disposable DB.
                result = cli(config, 'study', 'list')
                assert result.returncode == 0, result.stderr
                assert 'res_lab_scal' in result.stderr and 'backed up' in result.stderr, result.stderr
                assert list(home.rglob('*.tar.gz')), 'Core migration backup missing'
                with closing(db.connect(database, upgrade=False)) as con:
                    assert db.schema_version() == con.execute('PRAGMA user_version').fetchone()[0]
                    assert not db.pending(con)
                    for table in ('rock_lab_series', 'rock_lab_points'):
                        assert con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone()

                print('Pending upgrade refused without writes; actual Core migration applied')
            print(name)
            verify(config, ids)


if __name__ == '__main__':
    main()
