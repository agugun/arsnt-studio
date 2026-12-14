"""Small, deliberately read-only adapter. No engineering rules are implemented here."""
from __future__ import annotations
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .artifacts import MODEL_KINDS, read_catalog
from .collaboration import TASK_ORDER, read_reviews

REVIEW_SEVERITIES = ('change', 'question', 'note')

CORE_VERSION = '1.1.0'
SCHEMA_VERSION = 24
# Objects that Core v1.1.0 checks in db.pending() before deciding whether to migrate.
MIGRATION_MARKERS = frozenset({
    'runs', 'studies', 'data_sources', 'data_files', 'data_deck', 'review_feedback',
    'data_scal', 'init_reviews', 'hm_studies', 'hm_proposals', 'study_tasks_match',
    'review_messages', 'model_proposals', 'review_sessions', 'review_previews',
    'model_proposals_res', 'data_contacts_eqlnum', 'data_wells_kb', 'data_tops_md',
    'well_events_inj_phase', 'swfn', 'scenarios', 'study_tasks_forecast', 'arsnt_meta',
})


def check_schema(con):
    version = con.execute('PRAGMA user_version').fetchone()[0]
    if version != SCHEMA_VERSION:
        raise ValueError(f'Unsupported ARSNT database schema {version}. Studio supports schema {SCHEMA_VERSION}.')
    meta = con.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='arsnt_meta'").fetchone()
    recorded_version = None
    if meta:
        row = con.execute("SELECT value FROM arsnt_meta WHERE key='schema_by'").fetchone()
        if row:
            recorded_version = row['value']
    if recorded_version != CORE_VERSION:
        raise ValueError(f'Unsupported ARSNT database version ({recorded_version or "unknown"}). '
                         f'Studio supports databases recorded by ARSNT {CORE_VERSION}.')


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

    def inventory_args(self, study: str, *, raw_inbox: bool = False) -> list[str]:
        if not study or study.startswith('-'):
            raise ValueError('Unsupported study name for CLI invocation.')
        return ['--config', str(self.config), 'data', 'check' if raw_inbox else 'show', study, '--json']

    def review_comment_args(self, kind: str, version_id: int, text: str, *,
                            item: str | None = None, severity: str = 'change') -> list[str]:
        if kind not in MODEL_KINDS:
            raise ValueError(f'Unsupported model kind: {kind}')
        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Model version ID must be a positive integer.')
        if severity not in REVIEW_SEVERITIES:
            raise ValueError(f'Unsupported review severity: {severity}')
        clean_text = text.strip()
        if not clean_text:
            raise ValueError('Review comment cannot be empty.')
        args = ['--config', str(self.config), 'review', 'comment', kind, str(version_id),
                clean_text, '--severity', severity]
        if item and item.strip():
            args.extend(['--item', item.strip()])
        return args

    def review_reply_args(self, feedback_id: int, reply: str) -> list[str]:
        if type(feedback_id) is not int or feedback_id <= 0:
            raise ValueError('Feedback ID must be a positive integer.')
        clean_reply = reply.strip()
        if not clean_reply:
            raise ValueError('Reply message cannot be empty.')
        return ['--config', str(self.config), 'review', 'thread', str(feedback_id), '--reply', clean_reply]

    def review_decision_args(self, review_type: str, kind: str, target_id: int, action: str, *,
                             comment: str | None = None) -> list[str]:
        if type(target_id) is not int or target_id <= 0:
            raise ValueError('Review target ID must be a positive integer.')
        clean_comment = (comment or '').strip()
        if review_type == 'Model QC':
            if kind not in MODEL_KINDS:
                raise ValueError(f'Unsupported model kind: {kind}')
            if action not in ('approve', 'reject'):
                raise ValueError(f'Unsupported model decision: {action}')
            if action == 'reject' and not clean_comment:
                raise ValueError('Rejecting a model version requires a comment.')
            args = ['--config', str(self.config), 'review', action, kind, str(target_id)]
        elif review_type == 'Initial state':
            if action not in ('accept-init', 'reject-init'):
                raise ValueError(f'Unsupported initial-state decision: {action}')
            if action == 'reject-init' and not clean_comment:
                raise ValueError('Rejecting an initial state requires a comment.')
            args = ['--config', str(self.config), 'review', action, str(target_id)]
        else:
            raise ValueError(f'Unsupported review type: {review_type}')
        if clean_comment:
            args.extend(['--comment', clean_comment])
        return args

    def review_workbench_args(self, kind: str, version_id: int, *,
                              no_open: bool = False, port: int | None = None) -> list[str]:
        if kind not in MODEL_KINDS:
            raise ValueError(f'Unsupported model kind: {kind}')
        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Model version ID must be a positive integer.')
        args = ['--config', str(self.config), 'review', 'open', kind, str(version_id)]
        if port is not None:
            if type(port) is not int or port < 0 or port > 65535:
                raise ValueError('Port must be an integer between 0 and 65535.')
            args.extend(['--port', str(port)])
        if no_open:
            args.append('--no-open')
        return args

    def resinsight_args(self, *, study: str | None = None, run_id: int | None = None,
                        deck_id: int | None = None, geo_version_id: int | None = None) -> list[str]:
        chosen = sum(x is not None for x in (study, run_id, deck_id, geo_version_id))
        if chosen != 1:
            raise ValueError('Specify exactly one ResInsight target (study, run_id, deck_id, or geo_version_id).')
        args = ['--config', str(self.config), 'results', 'open']
        if study is not None:
            if not study or study.startswith('-'):
                raise ValueError('Unsupported study name for ResInsight launch.')
            args.extend(['--study', study])
        elif run_id is not None:
            if type(run_id) is not int or run_id <= 0:
                raise ValueError('Run ID must be a positive integer.')
            args.extend(['--run', str(run_id)])
        elif deck_id is not None:
            if type(deck_id) is not int or deck_id <= 0:
                raise ValueError('Deck ID must be a positive integer.')
            args.extend(['--deck', str(deck_id), '--init'])
        elif geo_version_id is not None:
            if type(geo_version_id) is not int or geo_version_id <= 0:
                raise ValueError('Geo version ID must be a positive integer.')
            args.extend(['--geo', str(geo_version_id)])
        return args

    def workflow_action_args(self, study: str, task: str, action: str) -> list[str]:
        if not study or study.startswith('-'):
            raise ValueError('Unsupported study name for workflow action.')
        if task not in TASK_ORDER:
            raise ValueError(f'Unsupported workflow task: {task}')
        base = ['--config', str(self.config)]
        if action == 'data_load' and task == 'data':
            return [*base, 'data', 'load', study, '--complete']
        if action == 'build' and task in (*MODEL_KINDS, 'deck'):
            return [*base, 'study', 'build', task, study, '--complete']
        if action == 'run' and task == 'run':
            return [*base, 'study', 'run', study]
        if action == 'report' and task == 'view':
            return [*base, 'study', 'report', study]
        if action == 'reopen':
            return [*base, 'study', 'task', study, task, 'reopen']
        raise ValueError(f'Unsupported workflow action {action!r} for task {task!r}.')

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
            check_schema(con)
            return rows(con, 'SELECT id, name, status, folder FROM studies ORDER BY id DESC')

    def snapshot(self, study_id: int, *, include_artifacts: bool = False, include_reviews: bool = False,
                 feedback_id: int | None = None):
        with readonly(self.connection.database) as con:
            check_schema(con)
            study = rows(con, 'SELECT id, name, status, folder, requirement, spec_json FROM studies WHERE id=?',
                         (study_id,))
            if not study:
                raise ValueError('Study no longer exists. Reconnect to refresh the list.')
            tasks = rows(con, 'SELECT id, task, status, depends_on, note, result_json '
                              'FROM study_tasks WHERE study_id=? ORDER BY id', (study_id,))
            tasks.sort(key=lambda t: TASK_ORDER.index(t['task']) if t['task'] in TASK_ORDER else len(TASK_ORDER))
            request_history = rows(con, 'SELECT id, from_task, to_task, kind, message, status, resolution, '
                                        'created_at, resolved_at FROM study_requests WHERE study_id=? ORDER BY id',
                                   (study_id,))
            requests = [{key: row[key] for key in ('id', 'from_task', 'to_task', 'kind', 'message', 'status')}
                        for row in request_history if row['status'] == 'open']
            events = rows(con, 'SELECT id, at, task, event, actor, detail FROM study_events '
                               'WHERE study_id=? ORDER BY id DESC LIMIT 100', (study_id,))
            # Keep the read projection aligned with Core v1.1.0 study status.
            spec = json.loads(study[0]['spec_json'])
            models = spec.get('models', {})
            feedback = rows(con, """
                SELECT id, model_kind, model_name, version_id, item, comment, severity,
                       COALESCE((SELECT author_role FROM review_messages m
                                 WHERE m.feedback_id = f.id ORDER BY m.id DESC LIMIT 1),
                                'reviewer') = 'reviewer' AS waits_on_modeler
                FROM review_feedback f
                WHERE status = 'open' AND ((model_kind = 'fluid' AND model_name = ?)
                                       OR (model_kind = 'geo' AND model_name = ?)
                                       OR (model_kind = 'well' AND model_name = ?))
                ORDER BY id
                """, (models.get('fluid'), models.get('geo'), models.get('well')))
            snapshot = {'study': study[0], 'tasks': tasks, 'requests': requests, 'events': events,
                        'open_feedback': feedback, 'request_history': request_history}
            if include_artifacts:
                snapshot['artifacts'] = read_catalog(con, study[0], tasks, spec)
            if include_reviews:
                snapshot['reviews'] = read_reviews(con, study[0], tasks, spec, feedback_id)
            return snapshot

    def _verified_cli(self) -> str:
        executable = shutil.which('arsnt')
        if executable is None:
            raise ValueError('ARSNT CLI was not found on PATH.')
        executable = os.path.abspath(executable)
        try:
            result = subprocess.run([executable, '--version'], cwd=self.connection.working_dir,
                                    capture_output=True, text=True, timeout=2, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Unable to check the installed ARSNT CLI version.') from exc
        version = result.stdout.strip()
        if version not in {f'arsnt {CORE_VERSION}', f'arsnt {CORE_VERSION} (release v{CORE_VERSION})'}:
            raise ValueError(f'Unsupported ARSNT CLI ({version or "unknown"}). '
                             f'Studio supports the ARSNT {CORE_VERSION} release.')

        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration before running ARSNT CLI.')
        with readonly(self.connection.database) as con:
            check_schema(con)
            missing = MIGRATION_MARKERS - {row['name'] for row in con.execute('SELECT name FROM sqlite_schema')}
            if missing:
                raise ValueError('ARSNT database has pending migrations or is incomplete. '
                                 'Studio cannot run ARSNT CLI against this workspace.')
        return executable

    def inventory_command(self, study: str, *, raw_inbox: bool = False) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        if raw_inbox:
            with readonly(self.connection.database) as con:
                row = con.execute('SELECT folder FROM studies WHERE name = ?', (study,)).fetchone()
                if row is None:
                    raise ValueError('Study no longer exists. Refresh the study list.')
                folder = study_folder(self.connection, row['folder'])
                if not (folder / 'inbox').is_dir():
                    raise ValueError('The study inbox is unavailable.')
        return executable, self.connection.inventory_args(study, raw_inbox=raw_inbox)

    def review_comment_command(self, kind: str, version_id: int, text: str, *,
                               item: str | None = None, severity: str = 'change') -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.review_comment_args(kind, version_id, text, item=item, severity=severity)

    def review_reply_command(self, feedback_id: int, reply: str) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.review_reply_args(feedback_id, reply)

    def review_decision_command(self, review_type: str, kind: str, target_id: int, action: str, *,
                                comment: str | None = None) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.review_decision_args(
            review_type, kind, target_id, action, comment=comment,
        )

    def review_workbench_command(self, kind: str, version_id: int, *,
                                 no_open: bool = True, port: int = 0) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.review_workbench_args(
            kind, version_id, no_open=no_open, port=port,
        )

    def resinsight_command(self, *, study: str | None = None, run_id: int | None = None,
                           deck_id: int | None = None, geo_version_id: int | None = None) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.resinsight_args(
            study=study, run_id=run_id, deck_id=deck_id, geo_version_id=geo_version_id,
        )

    def workflow_action_command(self, study: str, task: str, action: str) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.workflow_action_args(study, task, action)

    def review_decision_shell_command(self, review_type: str, kind: str, target_id: int, action: str, *,
                                      comment: str | None = None) -> str:
        args = self.connection.review_decision_args(review_type, kind, target_id, action, comment=comment)
        return shlex.join(['arsnt', *args])

    def review_workbench_shell_command(self, kind: str, version_id: int) -> str:
        args = self.connection.review_workbench_args(kind, version_id)
        return shlex.join(['arsnt', *args])


def study_folder(connection: Connection, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('Relative study folder is not supported by this prototype.')
    path = path.resolve(strict=True)
    root = (connection.file_store / 'studies').resolve(strict=True)
    if not path.is_dir() or not path.is_relative_to(root):
        raise ValueError('Study folder is not within the configured studies directory.')
    return path


def parse_inventory(stdout: str, returncode: int, *, raw_inbox: bool = False) -> dict:
    """ARSNT returns 2 for an incomplete inventory, which is a valid result."""
    if returncode not in (0, 2):
        raise ValueError(f'ARSNT exited with {returncode}.')
    data = json.loads(stdout)
    if (not isinstance(data, dict)
            or not isinstance(data.get('ready'), dict)
            or not isinstance(data.get('issues'), list)
            or not isinstance(data.get('datasets'), dict)
            or not isinstance(data.get('all_ready'), bool)):
        raise ValueError('Unsupported ARSNT inventory response.')
    if (data['all_ready'] != (returncode == 0)
            or not all(isinstance(value, bool) for value in data['ready'].values())
            or not all(isinstance(issue, dict) and all(isinstance(issue.get(field), str)
                      for field in ('modeler', 'severity', 'item', 'message')) for issue in data['issues'])
            or not all(isinstance(dataset, dict) and type(dataset.get('rows')) is int
                       for dataset in data['datasets'].values())):
        raise ValueError('Unsupported ARSNT inventory response.')
    if raw_inbox and data.get('loaded') is not False:
        raise ValueError('ARSNT did not identify this response as an inbox check.')
    if not raw_inbox and 'loaded' in data:
        raise ValueError('ARSNT did not return a loaded inventory response.')
    return data
