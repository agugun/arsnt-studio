"""Small, deliberately read-only adapter. No engineering rules are implemented here."""
from __future__ import annotations
import json
import os
import sqlite3
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

TASK_ORDER = ('data', 'fluid', 'geo', 'res', 'well', 'deck', 'run', 'view', 'match', 'forecast')

@dataclass(frozen=True)
class Connection:
    config: Path
    database: Path
    file_store: Path
    working_dir: Path

    @classmethod
    def load(cls, config: Path) -> 'Connection':
        # Relative paths in ARSNT are relative to its invocation directory, not TOML location.
        # Require absolute storage paths for this prototype instead of guessing.
        config = config.expanduser().resolve(strict=True)
        paths = tomllib.loads(config.read_text(encoding='utf-8'))['paths']
        db, store = (Path(os.path.expanduser(paths[key])) for key in ('database', 'file_store'))
        if not db.is_absolute() or not store.is_absolute():
            raise ValueError('Prototype requires absolute [paths] database and file_store in arsnt.toml.')
        if not db.is_file() or not store.is_dir():
            raise ValueError('Database or file store does not exist; verify the ARSNT workspace.')
        return cls(config, db.resolve(), store.resolve(), config.parent)

    def inventory_args(self, study: str) -> list[str]:
        if not study or study.startswith('-'):
            raise ValueError('Unsupported study name for CLI invocation.')
        return ['--config', str(self.config), 'data', 'show', study, '--json']

@contextmanager
def readonly(path: Path):
    con = sqlite3.connect(path.resolve(strict=True).as_uri() + '?mode=ro', uri=True, timeout=0.4)
    con.row_factory = sqlite3.Row
    try:
        con.execute('PRAGMA query_only = ON')
        con.execute('BEGIN')
        yield con
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args)]

class StudyReader:
    def __init__(self, connection: Connection):
        self.connection = connection

    def list_studies(self):
        with readonly(self.connection.database) as con:
            return rows(con, 'SELECT id, name, status, folder FROM studies ORDER BY id DESC')

    def snapshot(self, study_id: int):
        with readonly(self.connection.database) as con:
            study = rows(con, 'SELECT * FROM studies WHERE id=?', (study_id,))
            if not study:
                raise ValueError('Study no longer exists. Reconnect to refresh the list.')
            tasks = rows(con, 'SELECT * FROM study_tasks WHERE study_id=? ORDER BY id', (study_id,))
            tasks.sort(key=lambda t: TASK_ORDER.index(t['task']) if t['task'] in TASK_ORDER else len(TASK_ORDER))
            requests = rows(con, "SELECT * FROM study_requests WHERE study_id=? AND status='open' ORDER BY id", (study_id,))
            events = rows(con, 'SELECT * FROM study_events WHERE study_id=? ORDER BY id DESC LIMIT 100', (study_id,))
            # Do not infer that a task is approved just because it is done.
            return {'study': study[0], 'tasks': tasks, 'requests': requests, 'events': events}


def study_folder(connection: Connection, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('Relative study folder is not supported by this prototype.')
    path = path.resolve(strict=True)
    root = (connection.file_store / 'studies').resolve(strict=True)
    if not path.is_dir() or not path.is_relative_to(root):
        raise ValueError('Study folder is not within the configured studies directory.')
    return path


def parse_inventory(stdout: str, returncode: int) -> dict:
    """ARSNT returns 2 for an incomplete inventory, which is a valid result."""
    if returncode not in (0, 2):
        raise ValueError(f'ARSNT exited with {returncode}.')
    data = json.loads(stdout)
    if not isinstance(data, dict) or not isinstance(data.get('ready'), dict) or not isinstance(data.get('issues'), list) or not isinstance(data.get('datasets'), dict) or not isinstance(data.get('all_ready'), bool):
        raise ValueError('Unsupported ARSNT inventory response.')
    return data
