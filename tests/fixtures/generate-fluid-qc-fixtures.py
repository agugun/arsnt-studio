"""Reproduce #111's synthetic v1 CLI fixtures with merged Core #468 (or compatible Core).

From Studio root, with Core importable in this interpreter:
    python tests/fixtures/generate-fluid-qc-fixtures.py
No private model, source report or lab artifact; intentionally inconsistent
fixture properties are for plotting/diagnostic tests, not engineering UAT.
"""
from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from arsnt.core import db, models


def main():
    output = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        store = folder / 'store'
        store.mkdir()
        database = folder / 'workspace.sqlite'
        db.init_db(database)
        config = folder / 'arsnt.toml'
        config.write_text(f'[paths]\ndatabase = "{database.as_posix()}"\nfile_store = "{store.as_posix()}"\n')
        with closing(db.connect(database)) as con:
            for unit in ('METRIC', 'FIELD'):
                vid = models.create_version(con, 'fluid', f'Synthetic {unit}', {
                    'unit_system': unit, 'phases': 'OIL,WATER,GAS',
                    'has_disgas': 1, 'has_vapoil': 1,
                })['version_id']
                for region in (1, 2):
                    for rs, pb in ((20., 100.), (40., 200.)):
                        for p, bo, mu, sat in ((pb, 1.25, .8, 1), (pb+50, 1.2, .9, 0),
                                               (pb+100, 1.1, 1., 0)):
                            con.execute('INSERT INTO pvto VALUES (?,?,?,?,?,?,?)',
                                        (vid, region, rs, p, bo, mu, sat))
                    for p, bg in ((100., .01), (200., .005)):
                        con.execute('INSERT INTO pvdo VALUES (?,?,?,?,?)', (vid, region, p, 1.2, .6))
                        con.execute('INSERT INTO pvdg VALUES (?,?,?,?,?)', (vid, region, p, bg, .02))
                        for rv, sat in ((.001, 0), (.002, 1)):
                            con.execute('INSERT INTO pvtg VALUES (?,?,?,?,?,?,?)',
                                        (vid, region, p, rv, bg, .02, sat))
                    con.execute('INSERT INTO pvtw (version_id,pvtnum,p_ref,bw,cw,mu_w) VALUES (?,?,?,?,?,?)',
                                (vid, region, 100., 1.02, .00004, .4))
                    con.execute('INSERT INTO density VALUES (?,?,?,?,?)', (vid, region, 850., 1000., 1.2))
                con.execute('INSERT INTO rsvd VALUES (?,?,?,?)', (vid, 1, 1000., 30.))
                con.execute('INSERT INTO pbvd VALUES (?,?,?,?)', (vid, 1, 1000., 150.))
        before = hashlib.sha256(database.read_bytes()).hexdigest()
        for vid, unit in enumerate(('metric', 'field'), 1):
            result = subprocess.run([sys.executable, '-m', 'arsnt.cli', '--config', str(config),
                                     'fluid', 'qc-data', str(vid), '--json'],
                                    capture_output=True, text=True, check=True)
            data = json.loads(result.stdout)
            # No workspace paths are exposed in this synthetic envelope.
            compact = json.dumps(data, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
            assert str(folder) not in compact
            (output / f'fluid-qc-v1-{unit}.json.gz').write_bytes(gzip.compress(compact.encode(), mtime=0))
        assert hashlib.sha256(database.read_bytes()).hexdigest() == before
        assert not list(store.rglob('*'))
        print('Wrote two real Core CLI response fixtures; database and file store unchanged.')


if __name__ == '__main__':
    main()
