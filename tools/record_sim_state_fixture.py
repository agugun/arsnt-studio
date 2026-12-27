"""Record Core's own `arsnt results state` answers for Studio's restart state tab (#219, agugun/arsnt#546).

Needs an ARSNT Core checkout at agugun/arsnt#546 or later, importable (`pip install -e <arsnt checkout>`), with its
tests folder: the run is Core's own synthetic one (tests/test_results_state.py `write_run`: a 3 x 2 x 2 EGRID with
one inactive cell, a METRIC UNRST with PRESSURE at report steps 0 and 1 and SWAT at step 1, written with opm.io's
EclOutput), registered as a run in a scratch workspace as Core's sim QC tests do. Each answer is Core's CLI, run
in-process: exit code, stdout and stderr. Temporary paths are replaced by <workspace>.

Usage: python tools/record_sim_state_fixture.py tests/fixtures/sim-state.json.gz
"""
from __future__ import annotations

import contextlib
import gzip
import io
import json
import sys
import tempfile
from pathlib import Path

ASKS = [
    [],
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '1'],            # what the tab shows first
    ['--step', '1', '--kw', 'PRESSURE', '--layer', '1'],
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '2'],
    ['--step', '0', '--kw', 'PRESSURE', '--row', '1'],              # the first row, on switching to rows
    ['--step', '0', '--kw', 'PRESSURE', '--row', '2'],
    ['--step', '0', '--kw', 'PRESSURE', '--column', '2'],
    ['--step', '1', '--kw', 'SWAT', '--layer', '1'],
    ['--step', '1', '--kw', 'SOIL', '--layer', '1'],          # not written: Core refuses, with the reason
]


def _cli(argv: list[str]) -> tuple[int, str, str]:
    from arsnt.cli import main
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return code, out.getvalue(), err.getvalue()


def record(dest: Path) -> int:
    import arsnt
    from arsnt import contract
    from arsnt.core import db
    from arsnt.core.config import Config
    core = Path(arsnt.__file__).resolve().parent.parent
    sys.path.insert(0, str(core))
    from tests.test_results_state import write_run
    from tests.test_sim_qc_dataset import _seed_deck, _seed_run

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        cfg = Config(database=tmp / 'opm.db', file_store=tmp / 'files')
        db.init_db(cfg.database)
        out = write_run(tmp / 'run1')
        con = db.connect(cfg.database)
        run_id = _seed_run(con, _seed_deck(con), out_dir=str(out))
        con.close()
        toml = tmp / 'arsnt.toml'
        toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
        calls = []
        for ask in ASKS:
            code, stdout, stderr = _cli(['--config', str(toml), 'results', 'state', str(run_id), '--json', *ask])
            calls.append({'args': ask, 'code': code, 'stdout': stdout.replace(d, '<workspace>'),
                          'stderr': stderr.replace(d, '<workspace>')})
    body = {'core': arsnt.__version__, 'run_id': run_id,
            'contract': {'results state': contract.COMMANDS['results state']}, 'calls': calls}
    with gzip.open(dest, 'wt', encoding='utf-8') as f:
        json.dump(body, f, indent=1, sort_keys=True)
    return len(calls)


if __name__ == '__main__':
    n = record(Path(sys.argv[1]))
    print(f'{n} answers recorded to {sys.argv[1]}')
