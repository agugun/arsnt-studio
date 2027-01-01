"""Small, deliberately read-only adapter. No engineering rules are implemented here."""
from __future__ import annotations
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import threading
import time
import tomllib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .artifacts import MODEL_KINDS, linked_decks, linked_model_versions, read_catalog, study_runs, task_result_id
from .collaboration import TASK_ORDER, init_view_file, init_view_sha256, read_reviews

REVIEW_SEVERITIES = ('change', 'question', 'note')

# What Studio relies on in ARSNT Core is declared by `arsnt contract --json` (agugun/arsnt#325): its contract
# revision and database schema are checked, never the version string. arsnt_meta.schema_by is the release that last
# migrated the schema (a release without a migration leaves it as it was), so it is shown, never compared.
SUPPORTED_CONTRACTS = frozenset({1})
SCHEMA_VERSION = 25  # legacy fixture/default
SUPPORTED_SCHEMAS = frozenset({25, 26, 27, 28, 29})
SUPPORTED_SCHEMAS_TEXT = '25, 26, 27, 28 and 29'
CONTRACT_TIMEOUT = 10
REVIEW_LIST_TIMEOUT = 30
WAITING_TTL = 60.0      # Core is asked again at least this often (s), and whenever what it checks may have changed
WAITING_RETRY = 15.0    # after Core failed to answer, the board stays stale this long before Core is asked again (s)
PROJECTS_TTL = 60.0     # Core is asked for the Remasters again at least this often (s), and when one's record changes
REMASTER_TIMEOUT = 30
REMASTER_STAGES = ('inspect', 'extract', 'package', 'rebuild', 'compare', 'report')
REMASTER_STATUSES = ('done', 'failed', 'skipped', 'unavailable')
WAITING_SCAN = 5000     # folders and entries looked at for the fingerprint; past it, WAITING_TTL decides


def check_schema(con):
    version = con.execute('PRAGMA user_version').fetchone()[0]
    if version not in SUPPORTED_SCHEMAS:
        raise ValueError(f'Unsupported ARSNT database schema {version}. Studio supports schemas {SUPPORTED_SCHEMAS_TEXT}. '
                         'Run `arsnt contract` in the workspace for the recovery.')
    return version


# What a terminal decision is told the engineer was shown (agugun/arsnt#339), by review type: the option for each.
SHOWN_OPTIONS = {'Model QC': {'qc_report': '--qc-report', 'submitted': '--submitted'},
                 'Initial state': {'view_sha256': '--view-sha256'}}


def declared(contract: dict | None, command: str, option: str) -> bool:
    """Whether Core's contract declares option for command. Additions don't bump the contract revision, so an older
    Core answers the same revision without it: Studio uses an option only once it is declared (agugun/arsnt#339,
    docs/studio-contract.md step 3)."""
    args = (((contract or {}).get('commands') or {}).get(command) or {}).get('args') or ''
    return re.search(rf'(?<![\w-]){re.escape(option)}(?![\w-])', args) is not None


def parse_contract(stdout: str, returncode: int, connection: 'Connection', *, stderr: str = '') -> dict:
    """Core's `arsnt contract --json` for this workspace: a supported contract and schema, the same database, and
    a current one; otherwise Core's own recovery message. Exit 2 is a valid answer (the workspace needs attention)."""
    try:
        data = json.loads(stdout) if returncode in (0, 2) else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        if 'invalid choice' in stderr and 'contract' in stderr:
            raise ValueError('The ARSNT CLI on PATH has no `arsnt contract` (ARSNT before 1.2.0). '
                             'Studio needs ARSNT 1.2.0 or later.')
        raise ValueError(f'Unable to read the ARSNT contract (exit {returncode}): '
                         f'{(stderr or stdout).strip()[:300] or "no output"}')
    contract, schema, ws = data.get('contract'), data.get('schema'), data.get('workspace')
    core = data.get('arsnt') or 'unknown'
    if type(contract) is not int or contract not in SUPPORTED_CONTRACTS:
        raise ValueError(f'ARSNT {core} has contract {contract}; this Studio supports contract '
                         f'{", ".join(map(str, sorted(SUPPORTED_CONTRACTS)))}. Install a matching Studio or ARSNT.')
    if type(schema) is not int or schema not in SUPPORTED_SCHEMAS:
        raise ValueError(f'ARSNT {core} uses database schema {schema}; this Studio reads schemas {SUPPORTED_SCHEMAS_TEXT}. '
                         'Install a matching Studio or ARSNT.')
    if not isinstance(ws, dict) or not isinstance(ws.get('state'), str):
        raise ValueError('ARSNT did not report this workspace in its contract.')
    database = ws.get('database')
    if not isinstance(database, str) or Path(database).expanduser().resolve() != connection.database:
        raise ValueError('ARSNT read a different database than Studio. Reopen the configuration.')
    if ws['state'] != 'current' or returncode != 0:
        raise ValueError(ws.get('message') or f'The ARSNT workspace database is {ws["state"]}.')
    return data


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

    def fluid_qc_data_args(self, version_id: int) -> list[str]:
        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Fluid version ID must be a positive integer.')
        return ['--config', str(self.config), 'fluid', 'qc-data', str(version_id), '--json']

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
                             comment: str | None = None, shown: dict | None = None,
                             justifications: dict[str, str] | None = None) -> list[str]:
        """justifications: why each material warning is acceptable, by Core's finding id (agugun/arsnt#815). shown: what the engineer was shown ({'qc_report', 'submitted'} or {'view_sha256'}), passed so Core refuses
        the decision if it changed (agugun/arsnt#339); only the options the caller found declared."""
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
        allowed = SHOWN_OPTIONS[review_type]
        for key, value in (shown or {}).items():
            if key not in allowed:
                raise ValueError(f'Unsupported option for a {review_type} decision: {key}')
            if value is None or str(value).strip() == '':
                continue                         # never passed empty: Core refuses an empty one
            args.extend([allowed[key], str(value)])
        if justifications and (review_type, action) != ('Model QC', 'approve'):
            raise ValueError('Only approving a model version takes justifications.')
        return args + self._justify_args(justifications)

    @staticmethod
    def _justify_args(justifications: dict[str, str] | None) -> list[str]:
        args = []
        for finding, text in (justifications or {}).items():
            if not re.fullmatch(r'[0-9a-f]{8,64}', finding) or not text.strip():
                raise ValueError('A justification needs its finding and a text.')
            text = text.strip()                      # with a space, Core doesn't read "-2 m is fine" as an option
            args += ['--justify', finding, f' {text}' if text.startswith('-') else text]
        return args

    def approve_together_args(self, versions: list[tuple], *, comment: str | None = None,
                              justifications: dict[str, str] | None = None) -> list[str]:
        """versions: (kind, version ID, QC report file ID, when submitted), as the engineer was shown them."""
        if len(versions) < 2:
            raise ValueError('Approving together takes two versions or more.')
        args = ['--config', str(self.config), 'review', 'approve-together']
        for kind, version_id, report, submitted in versions:
            if kind not in MODEL_KINDS or any(type(n) is not int or n <= 0 for n in (version_id, report)) \
                    or not submitted:
                raise ValueError(f'{kind} version {version_id}: its QC report or submission is not known.')
            args += ['--model', kind, str(version_id), str(report), str(submitted)]
        if (comment or '').strip():
            args += ['--comment', comment.strip()]
        return args + self._justify_args(justifications)

    def review_workbench_args(self, kind: str, version_id: int, *, no_open: bool = False,
                              port: int | None = None, json_line: bool = False) -> list[str]:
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
        if json_line:
            args.append('--json')
        return args

    def resinsight_args(self, *, study: str | None = None, run_id: int | None = None,
                        deck_id: int | None = None, geo_version_id: int | None = None) -> list[str]:
        chosen = sum(x is not None for x in (study, run_id, deck_id, geo_version_id))
        if chosen != 1:
            raise ValueError('Specify exactly one ResInsight target (study, run_id, deck_id, or geo_version_id).')
        args = ['--config', str(self.config), 'results', 'open', '--json']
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
            return [*base, 'study', 'run', study, '--timeout', str(RUN_WAIT_S)]
        if action == 'report' and task == 'view':
            return [*base, 'study', 'report', study]
        if action == 'reopen':
            return [*base, 'study', 'task', study, task, 'reopen']
        raise ValueError(f'Unsupported workflow action {action!r} for task {task!r}.')

RUN_WAIT_S = 30 * 24 * 3600      # how long Core waits for Flow: its own default, an hour, ends a longer run's task


def check_remaster(data: dict, name: str, home: Path) -> None:
    """Core's Remaster record in the form docs/studio-contract.md gives (agugun/arsnt#386, #388), or ValueError."""
    if data.get('type') != 'remaster' or data.get('name') != name or not isinstance(data.get('id'), str):
        raise ValueError(f'Core answered for another project than Remaster {name}')
    if data.get('status') not in ('done', 'failed') or not _inside(data.get('root'), home):
        raise ValueError(f'Remaster {name}: its status or folder is out of form')
    stages = data.get('stages')
    if not isinstance(stages, list) or not all(
            isinstance(s, dict) and isinstance(s.get('name'), str) and s.get('status') in REMASTER_STATUSES
            and isinstance(s.get('depends_on', []), list) and isinstance(s.get('evidence', []), list)
            for s in stages):
        raise ValueError(f'Remaster {name}: its stages are out of form')
    outputs = data.get('outputs')
    if not isinstance(outputs, dict) or not isinstance(outputs.get('datasets', []), list):
        raise ValueError(f'Remaster {name}: its outputs are out of form')
    for key in ('raw', 'package', 'report'):
        if outputs.get(key) is not None and not _inside(outputs[key], Path(data['root'])):
            raise ValueError(f'Remaster {name}: its {key} is outside its folder')


class CoreCancelled(Exception):
    """A Core read stopped because a newer ask replaced it (#252 D1): nothing to show."""


class CoreCancel:
    """Lets another thread stop one worker's Core reads (#252 D1): terminate, then kill if the process hasn't exited
    after STOP_GRACE seconds. A read asked after cancel() raises CoreCancelled without starting Core."""
    STOP_GRACE = 2.0

    def __init__(self):
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self.cancelled = False

    def attach(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._proc = proc
            stop = self.cancelled
        if stop:
            self._stop(proc)

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True
            proc = self._proc
        if proc is not None:
            self._stop(proc)

    def _stop(self, proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
        except OSError:
            return
        timer = threading.Timer(self.STOP_GRACE, lambda: proc.poll() is None and proc.kill())
        timer.daemon = True
        timer.start()


def run_core(cmd: list[str], cancel: CoreCancel | None = None, *, cwd, timeout: float) -> subprocess.CompletedProcess:
    """Core's CLI, its output as text. Without `cancel`, subprocess.run as before; with it (#252 D1), a process that
    `cancel` can stop from another thread, raising CoreCancelled."""
    if cancel is None:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    if cancel.cancelled:
        raise CoreCancelled()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding='utf-8')
    cancel.attach(proc)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    if cancel.cancelled:
        raise CoreCancelled()
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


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

VIEWER_TASKS = {'run': ('run', 'run_id'), 'deck': ('deck', 'deck_id'), 'geo': ('geo', 'version_id')}
UNSET = object()      # viewer_target: no board_recorded given (a launch from a list, not from the board)


class StudyReader:
    def __init__(self, connection: Connection):
        self.connection = connection
        self.contract: dict | None = None     # Core's last `arsnt contract --json`, from _verified_cli
        self._waiting: tuple | None = None    # (fingerprint, when, decks): Core's last `review list --json` (#73)
        self._waiting_failed: tuple | None = None   # (when, why): Core's last failure to answer it
        self._projects: tuple | None = None   # (fingerprint, when, remasters): Core's last `projects --json` (#75)
        self._projects_failed: tuple | None = None
        self._remasters: dict = {}            # name -> (fingerprint, when, status): `remaster status --json`
        self.remaster_support = ''            # 'yes', 'older-core' (not declared) or 'no-core' (no arsnt on PATH)

    def list_studies(self):
        with readonly(self.connection.database) as con:
            check_schema(con)
            return rows(con, 'SELECT id, name, status, folder FROM studies ORDER BY id DESC')

    def run_state(self, run_id: int) -> tuple[str, str]:
        """A run's recorded status and note, the note without the study's name it always has; '' when unreadable."""
        try:
            with readonly(self.connection.database) as con:
                row = con.execute('SELECT status, note FROM runs WHERE id = ?', (run_id,)).fetchone()
        except Exception:
            return '', ''
        if row is None:
            return '', ''
        return row['status'] or '', '; '.join(part for part in (row['note'] or '').split('; ')
                                              if part and not part.startswith('study '))

    # ------------------------------------------------------------ Remasters (#75, agugun/arsnt#355)
    def _remaster_home(self) -> Path:
        return self.connection.file_store / 'remaster'

    def _remaster_mtime(self, name: str) -> int | None:
        try:
            return (self._remaster_home() / name / 'remaster.json').stat().st_mtime_ns
        except OSError:
            return None

    def _remaster_fingerprint(self) -> tuple:
        """When to ask Core again: each Remaster folder's record time, read cheaply. Which Remasters there are, and
        what they hold, is Core's answer."""
        try:
            names = sorted(p.name for p in self._remaster_home().iterdir())[:WAITING_SCAN]
        except OSError:
            return ()
        return tuple((n, self._remaster_mtime(n)) for n in names)

    def _core_json(self, args: list[str], what: str, ok_codes=(0,)) -> dict:
        executable = shutil.which('arsnt')
        result = subprocess.run([executable, '--config', str(self.connection.config), *args],
                                cwd=self.connection.working_dir, capture_output=True, text=True,
                                timeout=REMASTER_TIMEOUT)
        data = None
        if result.returncode in ok_codes and result.stdout.strip():
            try:
                data = json.loads(result.stdout)
            except ValueError:
                data = None
        if not isinstance(data, dict):
            raise ValueError(f'Core could not {what}: '
                             f'{(result.stderr or result.stdout).strip()[-300:] or "exit " + str(result.returncode)}')
        self._same_workspace()                       # the config repointed while Core ran
        return data

    def list_projects(self, *, fresh: bool = False) -> list[dict]:
        """The workspace's Studies (the board) and Remasters (Core's answer), each {type, id, name, status, root}."""
        studies = [{'type': 'study', 'id': s['id'], 'name': s['name'], 'status': s['status'], 'root': s['folder']}
                   for s in self.list_studies()]
        return studies + self.remasters(fresh=fresh)

    def remasters(self, *, fresh: bool = False) -> list[dict]:
        """The Remasters Core lists (`arsnt projects --json`), asked as `review list` is (#73): the contract read again
        each time Core is asked, only once it declares the command; again when a Remaster's record changes or
        PROJECTS_TTL passes. No `arsnt` on PATH, or a Core without Remasters: none, Studies only, as before. Core
        failing, answering out of form or naming a folder outside the Remasters' home: ValueError (the board is
        marked stale, keeping what it showed)."""
        now = time.monotonic()
        if not fresh and self._projects_failed and now - self._projects_failed[0] < WAITING_RETRY:
            raise ValueError(self._projects_failed[1])
        key = self._remaster_fingerprint()
        cached = self._projects
        if not fresh and cached and cached[0] == key and now - cached[1] < PROJECTS_TTL:
            return cached[2]
        if shutil.which('arsnt') is None:
            self.remaster_support = 'no-core'
            return []
        try:
            self._verified_cli()
            if not declared(self.contract, 'projects', '--json'):
                self.remaster_support = 'older-core'
                self._projects, self._projects_failed = (key, now, []), None
                return []
            listed = self._core_json(['projects', '--json'], 'list the projects').get('projects')
            if not isinstance(listed, list) or not all(isinstance(p, dict) for p in listed):
                raise ValueError('Core could not list the projects: its answer has no list of projects')
            found = []
            for p in listed:
                if p.get('type') != 'remaster':
                    continue
                if not (isinstance(p.get('id'), str) and isinstance(p.get('name'), str)
                        and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', p['name'])
                        and isinstance(p.get('status'), str)):
                    raise ValueError('Core could not list the projects: a Remaster without an id, name or status')
                if not _inside(p.get('root'), self._remaster_home()):
                    raise ValueError(f"Core named Remaster {p['name']}'s folder outside {self._remaster_home()}")
                found.append({k: p[k] for k in ('type', 'id', 'name', 'status', 'root')})
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError) as exc:
            why = f'no answer in {REMASTER_TIMEOUT} s' if isinstance(exc, subprocess.TimeoutExpired) else exc
            self._projects_failed = (time.monotonic(), str(why))
            raise ValueError(str(why)) from exc
        self.remaster_support = 'yes'
        self._projects, self._projects_failed = (key, now, found), None
        return found

    def remaster(self, name: str, *, fresh: bool = False) -> dict:
        """A Remaster's record as Core gives it (`arsnt remaster status <name> --json`), asked again when its record
        changes or PROJECTS_TTL passes, and always when fresh. Exit 2 with its record is a run with a failed stage, a
        valid answer. A refusal (no such Remaster), an answer out of form, or a folder outside the Remasters' home:
        ValueError."""
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', name or ''):
            raise ValueError(f'Unsupported Remaster name: {name!r}')
        now, key = time.monotonic(), self._remaster_mtime(name)
        cached = self._remasters.get(name)
        if not fresh and cached and cached[0] == key and now - cached[1] < PROJECTS_TTL:
            return cached[2]
        if shutil.which('arsnt') is None:
            raise ValueError('ARSNT CLI was not found on PATH: Studio reads a Remaster through Core.')
        try:
            self._verified_cli()
            if not declared(self.contract, 'remaster status', '--json'):
                raise ValueError('this ARSNT has no Remasters (its contract declares no `remaster status`)')
            data = self._core_json(['remaster', 'status', name, '--json'], f'read Remaster {name}', ok_codes=(0, 2))
            check_remaster(data, name, self._remaster_home())
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError) as exc:
            why = f'no answer in {REMASTER_TIMEOUT} s' if isinstance(exc, subprocess.TimeoutExpired) else exc
            raise ValueError(str(why)) from exc
        self._remasters[name] = (key, now, data)
        return data

    def _fingerprint(self, con, decided: list[dict]) -> tuple:
        """What Core's answer on decided decks depends on, read cheaply: how many decisions each has, its main file,
        every study's spec (its Flow options), and the size and time of each file in its deck folder (the includes a
        run reads, symlinked folders followed; a symlinked main file's real folder too) and initialisation-view folder.
        Only tables and columns Core's contract lets Studio read. Past WAITING_SCAN folders and entries the rest isn't
        looked at (one folder is listed whole before the count is checked); a change Studio can't see (another file
        registered for the deck elsewhere) waits for WAITING_TTL. Only when to ask Core again: whether a deck waits is
        Core's answer (agugun/arsnt#341)."""
        ids = [d['id'] for d in decided]
        q = ','.join('?' for _ in ids)
        decks = rows(con, f"""SELECT d.id, d.name, d.deck_file_id, f.path, f.sha256,
                                     (SELECT COUNT(*) FROM init_reviews r WHERE r.deck_id = d.id) AS decisions
                              FROM decks d LEFT JOIN files f ON f.id = d.deck_file_id
                              WHERE d.id IN ({q}) ORDER BY d.id""", ids)
        specs = [r['spec_json'] for r in rows(con, 'SELECT spec_json FROM studies ORDER BY id')]
        folders = {Path(d['path']).parent for d in decks if d['path']} | {      # a symlinked main file: both
            Path(os.path.realpath(d['path'])).parent for d in decks if d['path']} | {
            init_view_file(self.connection.file_store, d).parent for d in decks}
        seen, walked, entries = [], set(), 0
        for folder in sorted(folders):
            for top, dirs, names in os.walk(folder, followlinks=True):
                entries += 1 + len(dirs) + len(names)     # every folder and entry seen, not only the files read
                if entries > WAITING_SCAN:
                    return (tuple(tuple(sorted(r.items())) for r in decks), tuple(specs), tuple(seen), 'capped')
                real = os.path.realpath(top)
                if real in walked:            # a symlink loop, or a folder reached twice
                    dirs[:] = []
                    continue
                walked.add(real)
                dirs.sort()
                for n in sorted(names):
                    try:
                        st = os.stat(os.path.join(top, n))
                    except OSError:
                        continue
                    seen.append((os.path.join(top, n), st.st_size, st.st_mtime_ns))
        return tuple(tuple(sorted(r.items())) for r in decks), tuple(specs), tuple(seen)

    def _same_workspace(self):
        if Connection.load(self.connection.config) != self.connection:   # Core would read another workspace
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')

    def waiting_again(self, con, decided: list[dict], *, fresh: bool = False) -> list[dict]:
        """The decided decks among `decided` that Core lists as waiting again (agugun/arsnt#345, #347), each with
        `since` (what changed), `was` (who accepted it) and, from a Core that gives them (agugun/arsnt#349),
        `decidable` and `next`. Core is asked (`review list --json`, after reading its contract again: Core may have
        been upgraded) when the fingerprint changes or WAITING_TTL passes, and always when fresh (just before a
        decision). A Core whose contract doesn't declare it: none, the board as before #73; so with no `arsnt` on
        PATH (Studio reads the board without Core's program). Core failing to answer or answering out of form, or the
        workspace's config repointed (Core's contract check, and again after it answers): ValueError, so the board is marked stale and keeps
        what it showed; Core isn't asked again for WAITING_RETRY after the failure, unless fresh."""
        if not decided:
            return []
        now = time.monotonic()
        if not fresh and self._waiting_failed and now - self._waiting_failed[0] < WAITING_RETRY:
            raise ValueError(self._waiting_failed[1])
        key = self._fingerprint(con, decided)
        cached = self._waiting
        if not fresh and cached and cached[0] == key and now - cached[1] < WAITING_TTL:
            decks = cached[2]
        elif shutil.which('arsnt') is None:      # no Core program: a read-only board, as before #73
            return []
        else:
            try:
                executable = self._verified_cli()            # the contract read again, each time Core is asked
                if not declared(self.contract, 'review list', '--json'):
                    self._waiting, self._waiting_failed = (key, now, None), None    # an older Core
                    return []
                result = subprocess.run([executable, '--config', str(self.connection.config), 'review', 'list',
                                         '--json'], cwd=self.connection.working_dir, capture_output=True, text=True,
                                        timeout=REVIEW_LIST_TIMEOUT)
                if result.returncode != 0:
                    raise ValueError((result.stderr or result.stdout).strip()[-300:] or f'exit {result.returncode}')
                listed = json.loads(result.stdout).get('decks')
                if not isinstance(listed, list) or not all(
                        isinstance(d, dict) and type(d.get('id')) is int and 'since' in d for d in listed):
                    raise ValueError('its answer has no list of decks, each with an id and a since')
                self._same_workspace()                       # the config repointed while Core ran
                decks = [d for d in listed if d['since']]
            except (OSError, subprocess.SubprocessError, ValueError, AttributeError) as exc:
                why = f'no answer in {REVIEW_LIST_TIMEOUT} s' if isinstance(exc, subprocess.TimeoutExpired) else exc
                self._waiting_failed = (time.monotonic(), f'Core could not list what waits for review: {why}')
                raise ValueError(self._waiting_failed[1]) from exc
            self._waiting, self._waiting_failed = (key, now, decks), None
        if decks is None:
            return []
        ids = {d['id'] for d in decided}
        return [{k: d.get(k) for k in ('id', 'name', 'since', 'was', 'decidable', 'next')}
                for d in decks if d.get('id') in ids]

    def snapshot(self, study_id: int, *, include_artifacts: bool = False, include_reviews: bool = False,
                 feedback_id: int | None = None, fresh_core: bool = False):
        """fresh_core: ask Core what waits again now, whatever it answered last (before a decision, #73)."""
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
            reviews = read_reviews(con, study[0], tasks, spec, feedback_id)
            again = self.waiting_again(con, reviews['decided_decks'], fresh=fresh_core)    # #73
            reviews['pending_decks'] = sorted(reviews['pending_decks'] + again, key=lambda d: -d['id'])
            for deck in reviews['pending_decks']:       # the evidence an initial-state decision is made on (#32)
                deck['init_view_sha256'] = init_view_sha256(self.connection.file_store, deck)
            # what waits on the human, on every refresh: the overview shows it on any page (#31)
            snapshot['pending_reviews'] = {'models': reviews['pending_models'], 'decks': reviews['pending_decks'],
                                           'feedback': [f for f in reviews['feedback'] if f['status'] == 'open']}
            # Reuse the already read model revision projection in Study Overview (no extra query).
            snapshot['model_versions'] = reviews['model_versions']
            if include_reviews:
                snapshot['reviews'] = reviews
            return snapshot

    def viewer_target(self, study_id: int, kind: str, target_id: int, *, board_recorded=UNSET) -> str:
        """Read again, just before a ResInsight launch: the run, deck or geo version still belongs to this study (and
        a run has finished). Returns what will open, e.g. "run #3 of deck SPE1, study SPE1"; ValueError says why
        not. Core opens any ID it is given, whatever the study, so this check is Studio's.

        board_recorded: for a launch from the board ("the study's run"), what the board showed its task recording
        (an ID, or None). If Core now records something else, the board is out of date and nothing opens (#58).
        A run's folder must resolve inside the workspace's file store (#58)."""
        if kind not in VIEWER_KINDS or type(target_id) is not int or target_id <= 0:
            raise ValueError(f'Unsupported ResInsight target: {kind} {target_id!r}.')
        with readonly(self.connection.database) as con:
            check_schema(con)
            study = rows(con, 'SELECT id, name, spec_json FROM studies WHERE id=?', (study_id,))
            if not study:
                raise ValueError('The study no longer exists. Reconnect to refresh the list.')
            study = study[0]
            name = study['name']
            spec = json.loads(study['spec_json'] or '{}')
            tasks = {t['task']: t for t in rows(con, 'SELECT task, status, result_json FROM study_tasks '
                                                     'WHERE study_id=?', (study_id,))}
            decks = {d['id']: d for d in linked_decks(con, study, tasks, spec)}
            if board_recorded is not UNSET:
                task, field = VIEWER_TASKS[kind]
                now = task_result_id(tasks, task, field)
                if now != board_recorded:
                    shown = f'#{board_recorded}' if board_recorded is not None else 'nothing'
                    recorded = f'#{now}' if now is not None else 'nothing'
                    raise ValueError(f"The board is out of date: study {name}'s {task} task now records {recorded}, "
                                     f'not {shown}.')
            if kind == 'run':
                run = con.execute('SELECT id, deck_id, status, out_dir FROM runs WHERE id=?', (target_id,)).fetchone()
                if (run is None or run['deck_id'] not in decks
                        or target_id not in study_runs(con, study, tasks, spec, decks.values())):
                    raise ValueError(f'Run #{target_id} is not a run of study {name}.')
                if run['status'] not in ('done', 'stored'):
                    raise ValueError(f"Run #{target_id} is {run['status']}, not finished: there is nothing to open "
                                     f'yet.')
                if not _inside(run['out_dir'], self.connection.file_store):
                    raise ValueError(f"Run #{target_id}'s folder resolves outside this workspace's file store "
                                     f'({self.connection.file_store}): Studio opens only cases inside it.')
                return f"run #{target_id} of deck {decks[run['deck_id']]['name']}, study {name}"
            if kind == 'deck':
                if target_id not in decks:
                    raise ValueError(f'Deck #{target_id} is not a deck of study {name}.')
                if decks[target_id]['path'] and not _inside(decks[target_id]['path'], self.connection.file_store):
                    raise ValueError(f"Deck #{target_id}'s file resolves outside this workspace's file store "
                                     f'({self.connection.file_store}): Studio opens only cases inside it.')
                return f"initial state of deck #{target_id} ({decks[target_id]['name']}), study {name}"
            versions = {v for v in linked_model_versions('geo', tasks, decks.values()) if v is not None}
            row = con.execute(f"""
                SELECT v.id, v.version, m.name FROM geo_model_versions v JOIN geo_models m ON m.id = v.geo_model_id
                WHERE v.id = ? AND (m.name = ? OR v.id IN ({','.join('?' for _ in versions) or 'NULL'}))
                """, (target_id, (spec.get('models') or {}).get('geo'), *versions)).fetchone()
            if row is None:
                raise ValueError(f'Geo version #{target_id} is not a geo model of study {name}.')
            return f"static grid of geo version #{target_id} ({row['name']} v{row['version']}), study {name}"

    def _verified_cli(self) -> str:
        executable = shutil.which('arsnt')
        if executable is None:
            raise ValueError('ARSNT CLI was not found on PATH.')
        executable = os.path.abspath(executable)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration before running ARSNT CLI.')
        try:   # read only in Core: it never creates, upgrades or write-locks the database
            result = subprocess.run([executable, '--config', str(self.connection.config), 'contract', '--json'],
                                    cwd=self.connection.working_dir, capture_output=True, text=True,
                                    timeout=CONTRACT_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Unable to check the installed ARSNT CLI.') from exc
        self.contract = parse_contract(result.stdout, result.returncode, self.connection, stderr=result.stderr)
        with readonly(self.connection.database) as con:
            if check_schema(con) != self.contract['schema']:
                raise ValueError('Core contract and workspace database schema disagree. Reopen the configuration.')
        return executable

    def read_review_readiness(self, target) -> dict:
        """Read Core's declared guard observation on a worker with its own reader."""
        from .readiness import KINDS, check_declaration, parse_readiness

        if target.kind not in KINDS or type(target.version_id) is not int or target.version_id <= 0:
            raise ValueError('Invalid model revision for readiness.')
        executable = self._verified_cli()
        check_declaration(self.contract)
        args = [executable, '--config', str(self.connection.config), 'review', 'readiness',
                target.kind, str(target.version_id), '--json']
        for option, value in (('--qc-report', target.report_id), ('--submitted', target.submitted)):
            if value is not None:
                if not declared(self.contract, 'review readiness', option):
                    raise ValueError(f'Core does not declare readiness option {option}.')
                args.extend([option, str(value)])
        if not declared(self.contract, 'review readiness', '--json'):
            raise ValueError('Core does not declare JSON readiness output.')
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run(args, cwd=self.connection.working_dir, capture_output=True,
                                    text=True, encoding='utf-8', timeout=30)
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            raise ValueError('Unable to read Core review readiness (read failed or timed out).') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return parse_readiness(result.stdout, result.returncode, target, result.stderr)

    def read_study_readiness(self, study: str) -> dict:
        """Read Core's study readiness (agugun/arsnt#660) on a worker with its own reader (#284)."""
        from .study_readiness import declared as readiness_declared, parse

        if not isinstance(study, str) or not study.strip():
            raise ValueError('Invalid study for readiness.')
        executable = self._verified_cli()
        if not readiness_declared(self.contract):
            raise ValueError('Core does not declare study readiness.')
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, '--config', str(self.connection.config), 'study', 'readiness',
                                     study, '--json'], cwd=self.connection.working_dir, capture_output=True,
                                    text=True, encoding='utf-8', timeout=60)
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            raise ValueError('Unable to read study readiness from ARSNT Core (read failed or timed out).') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return parse(result.stdout, result.returncode, study, result.stderr)

    def read_fluid_qc_data(self, version_id: int) -> dict:
        """Read one declared dataset. Run on a worker with its own StudyReader."""
        from .fluid_data import check_declaration, parse_dataset

        args = self.connection.fluid_qc_data_args(version_id)
        executable = self._verified_cli()
        check_declaration(self.contract)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, *args], cwd=self.connection.working_dir,
                                    capture_output=True, text=True, encoding='utf-8', timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Stored fluid QA/QC timed out. Refresh the selected revision to retry.') from exc
        except (OSError, UnicodeError) as exc:
            raise ValueError('Unable to read stored fluid QA/QC from ARSNT Core.') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return parse_dataset(result.stdout, result.returncode, version_id, result.stderr)

    def _read_fluid_review(self, args):
        """Own verified CLI read; only invoke commands declared by Core."""
        from .fluid_review_data import check_declaration

        executable = self._verified_cli()
        check_declaration(self.contract)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, '--config', str(self.connection.config), *args],
                                    cwd=self.connection.working_dir, capture_output=True,
                                    text=True, encoding='utf-8', timeout=60)
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            raise ValueError('Unable to read Core fluid review (read failed or timed out).') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return result

    def read_fluid_review_summary(self, version_id: int, review_id: str) -> dict:
        """Run on a worker with an independent StudyReader."""
        from .fluid_review_data import check_target, parse_summary

        check_target(version_id, review_id)
        result = self._read_fluid_review(['fluid', 'review-data', str(version_id),
                                          '--review-id', review_id, '--json'])
        return parse_summary(result.stdout, result.returncode, version_id, review_id, result.stderr)

    def read_fluid_review_evidence(self, summary: dict, scope: str) -> dict:
        """Read selected evidence only against the displayed summary identity."""
        from .fluid_review_data import validate_summary, selected_scope, parse_evidence

        try:
            inv = summary['inventory']
            version_id, review_id = inv['version_id'], inv['review_id']
        except (KeyError, TypeError) as exc:
            raise ValueError('Invalid fluid review summary.') from exc
        validate_summary(summary, version_id, review_id)
        selected_scope(summary, scope)
        result = self._read_fluid_review(['fluid', 'review-evidence', str(version_id),
                                          '--review-id', review_id, '--scope', scope,
                                          '--inventory-sha256', summary['inventory_sha256'], '--json'])
        return parse_evidence(result.stdout, result.returncode, summary, scope, result.stderr)

    def _fluid_draft_operation(self, executable, args, *, request=None):
        """Run only a verified, declared draft operation; never log intent text."""
        self._same_workspace()
        try:
            result = subprocess.run([executable, '--config', str(self.connection.config), *args],
                                    cwd=self.connection.working_dir, capture_output=True,
                                    input=request, timeout=60)
            stdout = result.stdout.decode('utf-8')
        except (OSError, UnicodeError, subprocess.SubprocessError):
            raise ValueError('Core fluid draft operation failed or timed out. Refresh review.') from None
        self._same_workspace()
        return stdout, result.returncode

    def read_fluid_auto_review(self, version_id):
        """Discover current submission evidence without registration or writes."""
        from . import fluid_auto_review as auto

        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Invalid fluid revision ID.')
        executable = self._verified_cli()
        auto.check_declaration(self.contract)
        stdout, code = self._fluid_draft_operation(
            executable, ['fluid', 'auto-review', str(version_id), '--json'])
        return auto.parse_capture(stdout, code, version_id)

    def read_fluid_auto_qc_status(self, version_id):
        """Read exact status and whether the installed Core declares compatible retry."""
        from . import fluid_auto_review as auto

        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Invalid fluid revision ID.')
        executable = self._verified_cli()
        auto.check_lifecycle_declaration(self.contract)
        stdout, code = self._fluid_draft_operation(
            executable, ['fluid', 'auto-qc-status', str(version_id), '--json'])
        status = auto.parse_status(stdout, code, version_id)
        try:
            auto.check_lifecycle_declaration(self.contract, retry=True)
        except ValueError:
            return status, False
        return status, True

    def retry_fluid_auto_qc(self, status):
        """Only explicit user action; use exact status identity and verify the reply."""
        from . import fluid_auto_review as auto

        args = auto.retry_args(status)
        executable = self._verified_cli()
        auto.check_lifecycle_declaration(self.contract, retry=True)
        stdout, code = self._fluid_draft_operation(executable, args)
        return auto.parse_retry(stdout, code, status)

    def check_fluid_auto_preflight(self, summary, receipt, drafts):
        """Check the exact discovered receipt; never register on this path."""
        from . import fluid_preflight as fp

        request, batch = fp.prepare_request(summary, drafts)
        receipt = fp.parse_receipt(json.dumps(receipt), 0, summary, register=False)
        executable = self._verified_cli()
        fp.check_declaration(self.contract, 'fluid review-preflight')
        stdout, code = self._fluid_draft_operation(
            executable, ['fluid', 'review-preflight', '--request-stdin', '--json'], request=request)
        return fp.parse_preflight(stdout, code, summary, receipt, batch)

    def read_fluid_review_receipt(self, summary):
        """Historical receipt only; does not establish source freshness."""
        from . import fluid_preflight as fp

        args = fp.receipt_args(summary, register=False)
        executable = self._verified_cli()
        fp.check_declaration(self.contract, 'fluid review-receipt')
        stdout, code = self._fluid_draft_operation(executable, args)
        return fp.parse_receipt(stdout, code, summary, register=False)

    def check_fluid_review_preflight(self, summary, drafts):
        """Explicit action only: register draft evidence, then read preflight.

        Call on a worker only after user initiation. A successful registration
        can remain even if the following read refuses; it is never acceptance.
        """
        from . import fluid_preflight as fp

        request, batch = fp.prepare_request(summary, drafts)
        args = fp.receipt_args(summary, register=True)
        executable = self._verified_cli()
        fp.check_declaration(self.contract, 'fluid review-register', 'fluid review-preflight')
        stdout, code = self._fluid_draft_operation(executable, args)
        receipt = fp.parse_receipt(stdout, code, summary, register=True)
        try:
            stdout, code = self._fluid_draft_operation(
                executable, ['fluid', 'review-preflight', '--request-stdin', '--json'], request=request)
            return fp.parse_preflight(stdout, code, summary, receipt, batch)
        except ValueError as exc:
            raise ValueError(f'Draft evidence registered; preflight unavailable. {exc}') from None

    def read_rock_qc_data(self, version_id: int) -> dict:
        """Read one declared dataset. Run on a worker with its own StudyReader."""
        from .rock_data import check_declaration, parse_dataset

        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Rock version ID must be a positive integer.')
        args = ['--config', str(self.connection.config), 'res', 'qc-data', str(version_id), '--json']
        executable = self._verified_cli()
        check_declaration(self.contract)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, *args], cwd=self.connection.working_dir,
                                    capture_output=True, text=True, encoding='utf-8', timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Stored rock QA/QC timed out. Refresh the selected revision to retry.') from exc
        except (OSError, UnicodeError) as exc:
            raise ValueError('Unable to read stored rock QA/QC from ARSNT Core.') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        data = parse_dataset(result.stdout, result.returncode, version_id, result.stderr)
        for optional in ('simulator_endpoints', 'rock_pore_volume', 'rock_record_selection_qc', 'rock_table_origin'):
            if optional not in self.contract['commands']['res qc-data']['json']:
                data.pop(optional, None)
        return data

    def read_well_qc_data(self, version_id: int) -> dict:
        """Read one declared well QA/QC dataset. Run on a worker with its own StudyReader."""
        from .well_data import check_declaration, parse_dataset

        if type(version_id) is not int or version_id <= 0:
            raise ValueError('Well version ID must be a positive integer.')
        args = ['--config', str(self.connection.config), 'well', 'qc-data', str(version_id), '--json']
        executable = self._verified_cli()
        check_declaration(self.contract)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, *args], cwd=self.connection.working_dir,
                                    capture_output=True, text=True, encoding='utf-8', timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Stored well QA/QC timed out. Refresh the selected revision to retry.') from exc
        except (OSError, UnicodeError) as exc:
            raise ValueError('Unable to read stored well QA/QC from ARSNT Core.') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return parse_dataset(result.stdout, result.returncode, version_id, result.stderr)

    def read_sim_qc_data(self, run_id: int) -> dict:
        """Read one declared simulation run QA/QC dataset. Run on a worker with its own StudyReader."""
        from .sim_data import check_declaration, parse_dataset

        if type(run_id) is not int or run_id <= 0:
            raise ValueError('Simulation run ID must be a positive integer.')
        args = ['--config', str(self.connection.config), 'results', 'qc-data', str(run_id), '--json']
        executable = self._verified_cli()
        check_declaration(self.contract)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, *args], cwd=self.connection.working_dir,
                                    capture_output=True, text=True, encoding='utf-8', timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Stored simulation QA/QC timed out. Refresh to retry.') from exc
        except (OSError, UnicodeError) as exc:
            raise ValueError('Unable to read stored simulation QA/QC from ARSNT Core.') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return parse_dataset(result.stdout, result.returncode, run_id, result.stderr)

    def read_sim_state(self, run_id: int, step: int | None = None, keyword: str | None = None,
                       axis: str | None = None, index: int | None = None, region: tuple | None = None,
                       cancel: 'CoreCancel | None' = None) -> dict:
        """A run's restart state from Core (#219, agugun/arsnt#546): the listing, or with step, keyword and a layer,
        row or column, that slice, within one region (keyword, value) if given (#228, agugun/arsnt#573). Run on a
        worker with its own StudyReader. With `cancel` (#252 D1), another thread can stop Core's process: the read
        then raises CoreCancelled."""
        if type(run_id) is not int or run_id <= 0:
            raise ValueError('Simulation run ID must be a positive integer.')
        return self._read_state('run', run_id, step, keyword, axis, index, region, cancel)

    def read_init_state(self, deck_id: int, step: int | None = None, keyword: str | None = None,
                        axis: str | None = None, index: int | None = None, region: tuple | None = None,
                        cancel: 'CoreCancel | None' = None) -> dict:
        """A deck's initial state from Core (#298, agugun/arsnt#747), as read_sim_state gives a run's. Core gives
        report step 0 only, so the step is checked and not sent."""
        if type(deck_id) is not int or deck_id <= 0:
            raise ValueError('Deck ID must be a positive integer.')
        if step not in (None, 0):
            raise ValueError('The initial state is report step 0.')
        return self._read_state('deck', deck_id, step, keyword, axis, index, region, cancel)

    def _read_state(self, owner: str, ident: int, step, keyword, axis, index, region, cancel) -> dict:
        from .sim_state_data import AXES, STATE_NAMES, check_state_declaration, parse_listing, parse_slice

        what = STATE_NAMES[owner]
        command = ['results', 'state'] if owner == 'run' else ['deck', 'init-state']
        args = ['--config', str(self.connection.config), *command, str(ident), '--json']
        if step is not None:
            if type(step) is not int or not isinstance(keyword, str) or axis not in AXES or type(index) is not int:
                raise ValueError(f'A {what} slice needs a step, a keyword and a layer, row or column.')
            args += [*(['--step', str(step)] if owner == 'run' else []), '--kw', keyword, f'--{axis}', str(index)]
            if region is not None:
                if not (isinstance(region, tuple) and len(region) == 2 and isinstance(region[0], str)
                        and type(region[1]) is int):
                    raise ValueError('A region is a keyword and an integer value.')
                args += ['--region', f'{region[0]}={region[1]}']
        result = self._ask_core(args, lambda: check_state_declaration(self.contract, owner), what, cancel)
        if step is None:
            return parse_listing(result.stdout, result.returncode, ident, result.stderr, owner=owner)
        return parse_slice(result.stdout, result.returncode, ident, step, keyword, axis, index, result.stderr,
                           region=region, owner=owner)

    def read_init_zones(self, deck_id: int, cancel: 'CoreCancel | None' = None) -> dict:
        """Fluids in place and region numbers of a deck's initial state by zone and by layer, from Core (#304,
        agugun/arsnt#757)."""
        from .init_zones_data import check_zones_declaration, parse_zones

        if type(deck_id) is not int or deck_id <= 0:
            raise ValueError('Deck ID must be a positive integer.')
        args = ['--config', str(self.connection.config), 'deck', 'init-zones', str(deck_id), '--json']
        result = self._ask_core(args, lambda: check_zones_declaration(self.contract), 'zones and layers', cancel)
        return parse_zones(result.stdout, result.returncode, deck_id, result.stderr)

    def read_mobile_water(self, deck_id: int, cancel: 'CoreCancel | None' = None) -> dict:
        """The mobile water above the OWC in a deck's initial state, from Core (#306, agugun/arsnt#766)."""
        from .mobile_water_data import check_mobile_water_declaration, parse_mobile_water

        if type(deck_id) is not int or deck_id <= 0:
            raise ValueError('Deck ID must be a positive integer.')
        args = ['--config', str(self.connection.config), 'deck', 'init-mobile-water', str(deck_id), '--json']
        result = self._ask_core(args, lambda: check_mobile_water_declaration(self.contract), 'mobile water', cancel)
        return parse_mobile_water(result.stdout, result.returncode, deck_id, result.stderr)

    def _ask_core(self, args: list[str], check, what: str, cancel):
        """One Core command's result: the CLI verified and its declaration checked first, the workspace unchanged."""
        executable = self._verified_cli()
        check()
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = run_core([executable, *args], cancel, cwd=self.connection.working_dir, timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f'The {what} read timed out. Refresh to retry.') from exc
        except (OSError, UnicodeError) as exc:
            raise ValueError(f'Unable to read the {what} from ARSNT Core.') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return result

    def read_init_qc_data(self, deck_id: int) -> dict:
        """Read one declared initialization & FIP QA/QC dataset. Run on a worker with its own StudyReader."""
        from .init_data import check_declaration, parse_dataset

        if type(deck_id) is not int or deck_id <= 0:
            raise ValueError('Deck ID must be a positive integer.')
        args = ['--config', str(self.connection.config), 'deck', 'qc-data', str(deck_id), '--json']
        executable = self._verified_cli()
        check_declaration(self.contract)
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')
        try:
            result = subprocess.run([executable, *args], cwd=self.connection.working_dir,
                                    capture_output=True, text=True, encoding='utf-8', timeout=60)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Stored initialization QA/QC timed out. Refresh to retry.') from exc
        except (OSError, UnicodeError) as exc:
            raise ValueError('Unable to read stored initialization QA/QC from ARSNT Core.') from exc
        if Connection.load(self.connection.config) != self.connection:
            raise ValueError('Workspace storage paths changed during the read. Reopen the configuration.')
        return parse_dataset(result.stdout, result.returncode, deck_id, result.stderr)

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

    def _declared_shown(self, review_type: str, action: str, shown: dict | None) -> dict:
        """The part of shown that Core's contract declares for this command; the rest is left out (an older Core)."""
        command = f'review {action}'
        return {k: v for k, v in (shown or {}).items()
                if k in SHOWN_OPTIONS.get(review_type, {}) and declared(self.contract, command,
                                                                         SHOWN_OPTIONS[review_type][k])}

    def review_decision_command(self, review_type: str, kind: str, target_id: int, action: str, *,
                                comment: str | None = None, shown: dict | None = None,
                                justifications: dict[str, str] | None = None) -> tuple[str, list[str]]:
        """The command Studio runs for the engineer, typing the word into a hidden terminal: it must carry what the
        engineer was shown, or Core would confirm whatever it reads then. A Core that can't be told (before
        agugun/arsnt#339) gets no decision from here; the copied command still works (#71 review)."""
        executable = self._verified_cli()            # reads Core's contract, so the options are checked against it
        declared_shown = self._declared_shown(review_type, action, shown)
        if shown and set(declared_shown) != {k for k, v in shown.items() if v not in (None, '')}:
            raise ValueError('This ARSNT Core can\'t be told what you were shown, so Studio records no decision '
                             'through it: update ARSNT Core (agugun/arsnt#339), or copy the command and run it in '
                             'your terminal, where Core shows what it decides on before you type.')
        self._check_justify(f'review {action}', justifications)
        return executable, self.connection.review_decision_args(
            review_type, kind, target_id, action, comment=comment, shown=declared_shown, justifications=justifications,
        )

    def _check_justify(self, command: str, justifications: dict | None):
        if justifications and not declared(self.contract, command, '--justify'):
            raise ValueError('This ARSNT Core takes no justification of a warning: update ARSNT Core '
                             '(agugun/arsnt#815).')

    def approve_together_command(self, versions: list[tuple], *, comment: str | None = None,
                                 justifications: dict[str, str] | None = None) -> tuple[str, list[str]]:
        """The command for a joint approval: bound to what the engineer was shown, as for one version."""
        executable = self._verified_cli()
        if not declared(self.contract, 'review approve-together', '--model'):
            raise ValueError('This ARSNT Core approves one version at a time: update ARSNT Core (agugun/arsnt#814).')
        self._check_justify('review approve-together', justifications)
        return executable, self.connection.approve_together_args(versions, comment=comment,
                                                                 justifications=justifications)

    def review_workbench_command(self, kind: str, version_id: int, *,
                                 no_open: bool = True, port: int = 0) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.review_workbench_args(
            kind, version_id, no_open=no_open, port=port, json_line=True,
        )

    def resinsight_command(self, *, study: str | None = None, run_id: int | None = None,
                           deck_id: int | None = None, geo_version_id: int | None = None) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.resinsight_args(
            study=study, run_id=run_id, deck_id=deck_id, geo_version_id=geo_version_id,
        )

    def guarded_adoption_command(self, target) -> tuple[str, list[str]]:
        """No unguarded fallback: verify the installed Core and workspace just before the write."""
        from .adoption import OPTIONS
        args = target.args(self.connection.config)
        executable = self._verified_cli()
        if not all(declared(self.contract, 'study adopt', option) for option in OPTIONS):
            raise ValueError('This ARSNT Core does not declare guarded adoption. Update Core and refresh Readiness.')
        return executable, args

    def workflow_action_command(self, study: str, task: str, action: str) -> tuple[str, list[str]]:
        executable = self._verified_cli()
        return executable, self.connection.workflow_action_args(study, task, action)

    def review_decision_shell_command(self, review_type: str, kind: str, target_id: int, action: str, *,
                                      comment: str | None = None, shown: dict | None = None,
                                      fresh: bool = False, justifications: dict[str, str] | None = None) -> str:
        """The command to copy. fresh: read Core's contract again first (when copying: Core may have been upgraded
        since it was last read); otherwise only when it was never read (the preview, typed into)."""
        if shown and (fresh or self.contract is None):   # the command carries only declared options
            try:
                self._verified_cli()
            except ValueError:                       # no Core to ask here: the command as before, without them
                pass
        args = self.connection.review_decision_args(review_type, kind, target_id, action, comment=comment,
                                                    shown=self._declared_shown(review_type, action, shown),
                                                    justifications=justifications)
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


VIEWER_KINDS = ('run', 'deck', 'geo')


@dataclass(frozen=True)
class ViewerLaunch:
    """What `results open --json` reported. ok means Core started ResInsight (pid), not that a window shows the case."""
    ok: bool
    message: str
    pid: int | None = None
    case: str | None = None
    log: str | None = None
    windows: bool = False      # ResInsight for Windows, started from WSL: its pid isn't a Linux process to watch


def parse_resinsight_launch(stdout: str, returncode: int) -> ViewerLaunch:
    ok, message = parse_resinsight(stdout, returncode)
    try:
        data = json.loads(stdout)
    except ValueError:
        data = {}
    if not ok or not isinstance(data, dict):
        return ViewerLaunch(False, message)
    command = data.get('command') if isinstance(data.get('command'), list) else []
    pid = data.get('pid') if type(data.get('pid')) is int else None
    text = lambda key: data[key] if isinstance(data.get(key), str) else None
    return ViewerLaunch(True, message, pid, text('case'), text('log'),
                        bool(command) and str(command[0]).lower().endswith('.exe'))


def viewer_recovery(message: str) -> str:
    """A next step for a `results open` refusal, from Core's own words."""
    low = message.lower()
    if 'resinsight not found' in low:
        return 'Install ResInsight as the message says, or set [viewer] resinsight_bin in arsnt.toml, then try again.'
    if 'no display' in low:
        return 'Start Studio from a desktop session (DISPLAY or WAYLAND_DISPLAY set), then try again.'
    if 'not finished' in low or 'no finished run' in low:
        return 'Wait for the run to finish, refresh the board, then try again.'
    if 'nothing to open' in low:
        return ('Core found no grid file for this target. Check the task that makes it (run, deck or geo) on the '
                'board, refresh, then try again.')
    return 'Refresh the board and try again; if it persists, check the ARSNT log in the console.'


def parse_resinsight(stdout: str, returncode: int) -> tuple[bool, str]:
    """`results open --json`: (opened, what Core said). Exit 2 with ok false is Core's answer, not a failure to run."""
    try:
        data = json.loads(stdout)
    except ValueError:
        data = None
    if isinstance(data, dict) and isinstance(data.get('ok'), bool) and isinstance(data.get('spoken_summary'), str):
        return data['ok'] and returncode == 0, data['spoken_summary']
    return False, stdout.strip() or f'ARSNT exited with {returncode}.'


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


def core_failure_message(stdout: str, stderr: str, code: int) -> str:
    """What to show for a Core command that failed: Core's own message when it answered with its JSON error (#54),
    otherwise its output as it is."""
    for text in (stdout, stderr):
        text = text.strip()
        if text.startswith('{'):
            try:
                answer = json.loads(text)
            except ValueError:
                continue
            if isinstance(answer, dict) and answer.get('ok') is False:
                # Core's errors carry `message`; many refusals carry only `spoken_summary` (#57)
                for key in ('message', 'spoken_summary'):
                    if isinstance(answer.get(key), str) and answer[key].strip():
                        return answer[key].strip()
    return stderr.strip() or stdout.strip() or f'ARSNT exited with {code}.'


def started_run(stderr: str) -> int | None:
    """The run that `arsnt study run` says it started, or None."""
    m = re.search(r'^run (\d+) started\b', stderr, re.MULTILINE)
    return int(m.group(1)) if m else None


def simulation_failure(stdout: str, stderr: str, code: int, *, crashed: bool = False, status: str = '',
                       note: str = '') -> tuple[str, str]:
    """The title and text for `arsnt study run` that failed (#343). Core writes a start notice on stderr and its answer on
    stdout. Without the notice the run never started: Core refused it. status and note are what Core recorded about
    the run."""
    run = started_run(stderr)
    if run is None:
        return 'Workflow action refused', core_failure_message(stdout, stderr, code)
    log = f"Flow's log is in Artifacts: Run log of Run #{run}."
    if crashed or status == 'running':
        return 'Simulation: outcome unknown', (
            f'the ARSNT command that waited for run {run} ended before it. Flow may still be running: '
            f'see arsnt runs list in a terminal. {log}')
    rest = '\n'.join(line for line in stderr.splitlines() if not re.match(r'run \d+ started\b', line)).strip()
    said = core_failure_message(stdout, rest, code) if stdout.strip().startswith('{') else stdout.strip() or rest
    return 'Simulation failed', '\n\n'.join(filter(None, [
        said or f'run {run} did not finish.', f'ARSNT Core recorded: {note}.' if note else '',
        f'{log} When the cause is settled, start the simulation again from the run task.']))


def config_not_found_message(path: str | Path) -> str:
    return (f'ARSNT configuration not found: {path}\n\nChoose an existing arsnt.toml with Open Config, start Studio '
            f'with --config <path>, or set ARSNT_CONFIG.')


def core_output_for_log(stdout: str, stderr: str, code: int) -> str:
    """All of a failed Core command's output, both streams, for the log (#57): Core can write a start notice on one
    and the reason on the other."""
    parts = [f'[{name}]\n{text.strip()}' for name, text in (('stdout', stdout), ('stderr', stderr)) if text.strip()]
    return '\n'.join(parts) if parts else f'ARSNT exited with {code}.'


def config_file_exists(path: str) -> bool:
    """Whether a config path names an existing file. A `~user` that doesn't exist counts as not found rather than
    raising (#57)."""
    try:
        return Path(path).expanduser().is_file()
    except (RuntimeError, OSError):
        return False


def _inside(path: str | None, root: Path) -> bool:
    """Whether a recorded path, symlinks resolved, is inside root."""
    if not path:
        return False
    try:
        return Path(path).resolve().is_relative_to(root.resolve())
    except (OSError, ValueError, RuntimeError):
        return False
