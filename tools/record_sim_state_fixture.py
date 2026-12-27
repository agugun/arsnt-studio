"""Record Core's own `arsnt results state` answers for Studio's restart state tab (#219, agugun/arsnt#546).

Needs an ARSNT Core checkout at agugun/arsnt#550 or later, importable (`pip install -e <arsnt checkout>`), with its
tests folder: the run is Core's own synthetic one (tests/test_results_state.py `write_run`: a 3 x 2 x 2 EGRID with
one inactive cell, a METRIC UNRST with PRESSURE at report steps 0 and 1 and SWAT at step 1, written with opm.io's
EclOutput), registered as a run in a scratch workspace (one per case) as Core's sim QC tests do. Each answer is
Core's CLI, run in-process: exit code, stdout and stderr. Temporary paths are replaced by <workspace>.

Each run's deck names a geo version, set up by Core's own #550 test helper (`_geo`), so the listing carries Core's
comparison of the grids (#222):
  the main run (all the slices): a 3 x 2 x 2 geo version with no ACTNUM registered, every cell active, so cell
    (2, 2, 1) is active in the geo model only;
  `same`: the run's own ACTNUM registered on its geo version;
  `dims`: a 2 x 2 x 2 geo version, so the dimensions differ.

The main run's restart file also has wells (#226, agugun/arsnt#558): Core's own test wells (tests/test_results_state.py
`WELLS`: PROD connected open at (1, 1, 1) and shut at (1, 1, 2), INJ open at (3, 2, 2)), so each slice carries Core's
connections in it. `unread`: a run whose ICON is missing, so Core says why it doesn't read the connections.

The main run also has Core's own test INIT file (#228, agugun/arsnt#573; tests/test_results_state.py `write_init`:
FIPNUM 1 in columns I 1-2 and 2 in column I 3, SATNUM 1 everywhere), so its listing gives Core's regions, and the
region slices are Core's answers to `--region`, each beside the whole slice of the same plane. The other runs have
no INIT file, so their listings give Core's reason.

The main run's geo version also has Core's own test QC summary (#231, agugun/arsnt#578; tests/test_results_state.py
`FINDINGS`, written by `_summary` where the geo QC run writes it): a fail finding with cells (1, 1, 1) and (3, 2, 2),
a warn finding on layer K 2, a warn finding listing 1 of 1,500 cells (truncated) on layer K 1, and findings Core leaves
out (pass, n/a, wells only, no identity). `same` has no summary; `dims` has other dimensions.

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
REGION_ASKS = [                                               # #228: each plane's whole slice is in ASKS
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '1', '--region', 'FIPNUM=2'],
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '1', '--region', 'FIPNUM=1'],
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '1', '--region', 'SATNUM=1'],
    ['--step', '1', '--kw', 'PRESSURE', '--layer', '1', '--region', 'FIPNUM=2'],
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '2', '--region', 'FIPNUM=2'],
    ['--step', '0', '--kw', 'PRESSURE', '--row', '1', '--region', 'FIPNUM=2'],
    ['--step', '0', '--kw', 'PRESSURE', '--row', '1', '--region', 'FIPNUM=1'],
    ['--step', '0', '--kw', 'PRESSURE', '--column', '2', '--region', 'FIPNUM=2'],    # no cell of it here
    ['--step', '1', '--kw', 'SWAT', '--layer', '1', '--region', 'FIPNUM=2'],
    ['--step', '0', '--kw', 'PRESSURE', '--layer', '1', '--region', 'FIPNUM=7'],     # Core refuses, with the reason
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
    from tests.test_results_state import (RUN_ACT, WELLS, _drop_icon, _geo, _summary, _writer, write_init,
                                          write_run)

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)

        def workspace(name, wells=None, init=False, qc=False, **kw):  # Core's seed: one deck per workspace
            ws = tmp / name
            ws.mkdir()
            cfg = Config(database=ws / 'opm.db', file_store=ws / 'files')
            db.init_db(cfg.database)
            run_id = _geo(cfg, ws, **kw)
            if wells is not None:
                write_run(ws / 'run1', wells=wells)     # the same run, its restart file written with wells
            if init:
                write_init(ws / 'run1')                 # #228: the run's INIT file, with Core's test regions
            if qc:
                _summary(cfg, run_id)                   # #231: the geo version's QC summary, Core's test findings
            toml = ws / 'arsnt.toml'
            toml.write_text(f'[paths]\ndatabase = "{cfg.database}"\nfile_store = "{cfg.file_store}"\n')
            return toml, run_id

        def answer(toml, run_id, ask):
            code, stdout, stderr = _cli(['--config', str(toml), 'results', 'state', str(run_id), '--json', *ask])
            return {'args': ask, 'code': code, 'stdout': stdout.replace(d, '<workspace>'),
                    'stderr': stderr.replace(d, '<workspace>')}
        toml, run_id = workspace('main', wells=WELLS, init=True, qc=True)
        calls = [answer(toml, run_id, ask) for ask in ASKS + REGION_ASKS]
        geo_runs = {}
        for name, kw in (('same', {'actnum': RUN_ACT}), ('dims', {'dims': (2, 2, 2)})):
            toml_n, run_n = workspace(name, **kw)
            geo_runs[name] = {'run_id': run_n, 'listing': answer(toml_n, run_n, [])}
        toml_u, run_u = workspace('unread', wells=_writer(_drop_icon))
        slices = {'unread': {'run_id': run_u, 'slice': answer(toml_u, run_u, ASKS[1])}}
    body = {'core': arsnt.__version__, 'run_id': run_id,
            'contract': {'results state': contract.COMMANDS['results state']}, 'calls': calls, 'geo_runs': geo_runs,
            'slices': slices}
    with gzip.open(dest, 'wt', encoding='utf-8') as f:
        json.dump(body, f, indent=1, sort_keys=True)
    return len(calls) + len(geo_runs) + len(slices)


if __name__ == '__main__':
    n = record(Path(sys.argv[1]))
    print(f'{n} answers recorded to {sys.argv[1]}')
