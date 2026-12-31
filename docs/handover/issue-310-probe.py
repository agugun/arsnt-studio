"""Audit driver: pinned Core and Studio code, no Qt; disposable fixture only."""
import ast
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from arsnt.core import db
from arsnt_studio.backend import Connection, parse_contract
from arsnt_studio import (
    fluid_data, rock_data, well_data, sim_data, init_data, sim_state_data,
    init_zones_data, mobile_water_data, fluid_review_data,
)

STUDIO = Path('arsnt-studio')
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def cli(config, *args):
    return subprocess.run([sys.executable, '-c',
        'import sys; from arsnt.cli import main; main(sys.argv[1:])',
        '--config', str(config), *args, '--json'], capture_output=True,
        text=True, timeout=60)

def refuse(callback):
    try:
        callback()
    except ValueError:
        return
    raise AssertionError('expected explicit refusal')

# Use only the existing test suite's exact fixture builder, without importing
# pytest/Qt: this driver is not a run of the existing Qt test suite.
source = STUDIO / 'tests/test_m5_live_core_pair.py'
tree = ast.parse(source.read_text())
seed = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
            and node.name == '_seed_disposable_workspace')
ns = {'Connection': Connection, 'Path': Path, 'json': json}
exec(compile(ast.Module(body=[seed], type_ignores=[]), str(source), 'exec'), ns)

with tempfile.TemporaryDirectory(prefix='arsnt-pair-audit-') as d:
    root = Path(d)
    conn, w, run, deck = ns[seed.name](root, db)
    before = sha(conn.database)
    p = cli(conn.config, 'contract')
    print('contract exit', p.returncode)
    c = parse_contract(p.stdout, p.returncode, conn, stderr=p.stderr)
    f = json.loads((STUDIO / 'tests/fixtures/contract-1-schema-29.json').read_text())
    for field in ('arsnt', 'contract', 'schema', 'commands', 'reads', 'review_api'):
        assert c[field] == f[field], field
    print('fixture parity: contract', c['contract'], 'schema', c['schema'],
          'commands', len(c['commands']), 'read tables', len(c['reads']),
          'review endpoints', len(c['review_api']))
    for mod in (fluid_data, rock_data, well_data, sim_data, init_data, fluid_review_data):
        mod.check_declaration(c)
    sim_state_data.check_state_declaration(c)
    sim_state_data.check_state_declaration(c, owner='deck')
    init_zones_data.check_zones_declaration(c)
    mobile_water_data.check_mobile_water_declaration(c)
    print('paired declaration check: 10 readers/checks')
    cases = (('deck init-state', lambda spec: sim_state_data.check_state_declaration(spec, owner='deck')),
             ('deck init-zones', init_zones_data.check_zones_declaration),
             ('deck init-mobile-water', mobile_water_data.check_mobile_water_declaration))
    for command, checker in cases:
        older = copy.deepcopy(c)
        del older['commands'][command]
        try:
            checker(older)
        except sim_state_data.NotDeclared:
            pass
        else:
            raise AssertionError(command)
        for mod in (fluid_data, rock_data, well_data, sim_data, init_data):
            mod.check_declaration(older)
    print('older contract: 3 independent NotDeclared refusals, 5 readers retained each')
    unsupported = copy.deepcopy(c)
    unsupported['schema'] = 30
    refuse(lambda: parse_contract(json.dumps(unsupported), 0, conn))
    wrong_db = copy.deepcopy(c)
    wrong_db['workspace']['database'] = str(root / 'other.sqlite')
    refuse(lambda: parse_contract(json.dumps(wrong_db), 0, conn))
    print('synthetic transport: schema 30 and different database refused')
    for args, ident, parser in ((('well', 'qc-data'), w, well_data.parse_dataset),
                                (('results', 'qc-data'), run, sim_data.parse_dataset),
                                (('deck', 'qc-data'), deck, init_data.parse_dataset)):
        p = cli(conn.config, *args, str(ident))
        print('dataset', *args, 'exit', p.returncode, p.stderr[-240:])
        result = parser(p.stdout, p.returncode, ident, stderr=p.stderr)
        assert result['schema']['version'] == 1
        print('dataset parsed:', result['schema']['name'])
    for args, parser in ((('results','qc-data'), sim_data.parse_dataset),
                         (('deck','qc-data'), init_data.parse_dataset)):
        p=cli(conn.config,*args,'999999')
        assert p.returncode != 0
        refuse(lambda: parser(p.stdout,p.returncode,999999,stderr=p.stderr))
    print('missing run/deck IDs refused')
    assert sha(conn.database) == before
    print('fresh/read-only SQLite SHA-256 byte-identical')
    # A failed synthetic run is stored by the fixture setup, not a simulator.
    failed_output = root / 'failed'
    failed_output.mkdir()
    failed_log = failed_output / 'run.log'
    failed_log.write_text('Error: solver diverged at step 1\n')
    sql = db.connect(conn.database)
    try:
        failed_id = sql.execute(
            "INSERT INTO runs (deck_id, status, engine, out_dir, returncode, log_path, smspec_path, note) "
            "VALUES (?, 'failed', 'flow', ?, 1, ?, NULL, 'failed run gate')",
            (deck, str(failed_output), str(failed_log)),
        ).lastrowid
        sql.commit()
    finally:
        sql.close()
    before = sha(conn.database)
    p = cli(conn.config, 'results', 'qc-data', str(failed_id))
    if p.returncode == 0:
        data = sim_data.parse_dataset(p.stdout,p.returncode,failed_id,stderr=p.stderr)
        assert data['run']['status'] == 'failed'
        print('failed synthetic run: parsed status=failed')
    else:
        refuse(lambda: sim_data.parse_dataset(p.stdout,p.returncode,failed_id,stderr=p.stderr))
        print('failed synthetic run: explicit refusal')
    assert sha(conn.database) == before
    print('failed run read SQLite SHA-256 byte-identical')

with tempfile.TemporaryDirectory(prefix='arsnt-schema-audit-') as d:
    root = Path(d)
    path = root / 'opm.db'
    store = root / 'store'
    store.mkdir()
    cfg = root / 'arsnt.toml'
    cfg.write_text(f'[paths]\ndatabase = "{path}"\nfile_store = "{store}"\n')
    con = db.connect(path, upgrade=False, create=True)
    try:
        con.executescript(db.schema_sql())
        for name, sql in db.MIGRATIONS[:26]:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (name,)).fetchone():
                for stmt in db._statements(sql):
                    con.execute(stmt)
        con.execute('PRAGMA user_version = 26')
        con.execute("INSERT OR REPLACE INTO arsnt_meta(key,value) VALUES ('schema_by','1.2.0')")
        con.commit()
    finally:
        con.close()
    conn = Connection.load(cfg)
    before = sha(path)
    p = cli(cfg, 'contract')
    assert p.returncode == 2
    assert json.loads(p.stdout)['workspace']['state'] == 'upgrade'
    refuse(lambda: parse_contract(p.stdout,p.returncode,conn,stderr=p.stderr))
    assert sha(path) == before
    print('pre-upgrade schema 26 refused, byte-identical')
    con = db.connect(path, upgrade=True)
    try:
        assert con.execute('PRAGMA user_version').fetchone()[0] == 29
    finally:
        con.close()
    before = sha(path)
    p = cli(cfg, 'contract')
    assert parse_contract(p.stdout,p.returncode,conn,stderr=p.stderr)['workspace']['state'] == 'current'
    assert sha(path) == before
    print('explicit Core upgrade 26 -> 29, Studio accepted; post-upgrade read byte-identical')
print('ALL PROBES PASS')
