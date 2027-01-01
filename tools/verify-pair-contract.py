"""Exact-pair live CLI contract and fresh workspace parity check (#330).

Uses only a disposable database, initialized by Core; no study or approval writes.
The fixture's historical version_line and variable workspace paths are not parity keys.
"""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def head(repo: Path) -> str:
    return subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()


def check_contract(actual: dict, expected: dict) -> None:
    """Compare the stable contract declarations and fresh workspace state."""
    for key in ('arsnt', 'contract', 'schema', 'commands', 'review_api', 'reads'):
        if key not in actual or key not in expected or actual[key] != expected[key]:
            raise ValueError(f'Live Core contract differs from the fixture: {key}')
    for key in ('schema', 'schema_by', 'pending', 'state'):
        if key not in actual['workspace'] or actual['workspace'][key] != expected['workspace'][key]:
            raise ValueError(f'Live workspace differs from the fixture: {key}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', required=True, type=Path)
    parser.add_argument('--core-sha', required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Do not disable Python assertions')
    core = args.core.resolve(strict=True)
    studio = Path(__file__).resolve().parents[1]
    if head(core) != args.core_sha:
        parser.error('Core commit differs from the approved pin')
    for repo in (core, studio):
        if subprocess.check_output(['git', '-C', str(repo), 'status', '--porcelain', '--untracked-files=no'],
                                   text=True).strip():
            parser.error(f'Tracked changes in {repo}; use a clean checkout')
    import arsnt
    import arsnt_studio
    from arsnt.core import db
    from arsnt_studio.backend import Connection, parse_contract, declared
    from arsnt_studio.adoption import OPTIONS
    assert Path(arsnt.__file__).resolve().is_relative_to(core)
    assert Path(arsnt_studio.__file__).resolve().is_relative_to(studio)
    expected = json.loads((studio / 'tests/fixtures/contract-1-schema-29.json').read_text(encoding='utf-8'))

    with tempfile.TemporaryDirectory(prefix='arsnt-contract-pair-') as tmp:
        root = Path(tmp)
        database, store, config = root / 'opm.db', root / 'files', root / 'arsnt.toml'
        store.mkdir()
        db.init_db(database)
        config.write_text(f'[paths]\ndatabase = {json.dumps(str(database))}\n'
                          f'file_store = {json.dumps(str(store))}\n', encoding='utf-8')
        connection = Connection.load(config)
        before = hashlib.sha256(database.read_bytes()).hexdigest()
        result = subprocess.run(
            [sys.executable, '-c', 'import sys; from arsnt.cli import main; main(sys.argv[1:])',
             '--config', str(config), 'contract', '--json'],
            cwd=root, text=True, capture_output=True, timeout=60,
        )
        live = parse_contract(result.stdout, result.returncode, connection, stderr=result.stderr)
        check_contract(live, expected)
        assert all(declared(live, 'study adopt', option) for option in OPTIONS)
        assert hashlib.sha256(database.read_bytes()).hexdigest() == before
        print(json.dumps({'core': head(core), 'studio': head(studio),
                          'core_package': version('arsnt'), 'studio_package': version('arsnt-studio'),
                          'contract': live['contract'], 'schema': live['schema'],
                          'commands': len(live['commands']), 'read_tables': len(live['reads']),
                          'review_endpoints': len(live['review_api']),
                          'guarded_adoption': True, 'workspace': live['workspace']['state'], 'read_only': True},
                         sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
