"""Read projections and local path checks for Core v1.1.0 artifact references."""
from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import dataclass
from pathlib import Path

MODEL_KINDS = ('fluid', 'geo', 'res', 'well')
ARTIFACT_TYPES = {
    'Model QC': (('qc', 'imports'), 'qc', {'.html', '.htm', '.pdf', '.ipynb'}),
    'Deck': (('decks',), 'deck', {'.data'}),
    'Study report': ((), 'report', {'.html', '.docx', '.json'}),
    'Run folder': (('runs',), 'runs', None),
    'Run log': (('runs',), 'runs', {'.log', '.txt', '.prt'}),
    'Run summary': (('runs',), 'runs', {'.smspec'}),
}


@dataclass(frozen=True)
class Artifact:
    kind: str
    reference: str
    path: str | None
    stale: bool = False
    sha256: str | None = None
    size: int | None = None

    @property
    def is_directory(self) -> bool:
        return self.kind == 'Run folder'


def _object(text):
    try:
        value = json.loads(text or '{}')
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def task_result_id(tasks, task, field):
    value = _object(tasks.get(task, {}).get('result_json')).get(field)
    return value if type(value) is int else None


def linked_decks(con, study, tasks, spec):
    deck_id = task_result_id(tasks, 'deck', 'deck_id')
    run_id = task_result_id(tasks, 'run', 'run_id')
    return list(con.execute("""
        WITH linked(id) AS (
            SELECT ?
            UNION SELECT deck_id FROM runs WHERE id = ?
            UNION SELECT deck_id FROM hm_studies WHERE study = ?
            UNION SELECT r.deck_id FROM hm_proposals p JOIN hm_studies h ON h.id = p.hm_id
                  JOIN runs r ON r.id = p.confirm_run_id WHERE h.study = ?
            UNION SELECT deck_id FROM scenarios WHERE study_id = ?
        )
        SELECT d.id, d.name, d.status, d.fluid_version_id, d.geo_version_id, d.res_version_id, d.well_version_id,
               f.path, f.sha256, f.size_bytes
        FROM decks d LEFT JOIN files f ON f.id = d.deck_file_id
        WHERE d.name = ? OR d.id IN (SELECT id FROM linked)
        ORDER BY d.id DESC
        """, (deck_id, run_id, study['name'], study['name'], study['id'], spec.get('deck') or study['name'])))


def _recorded_runs(con, study_id, study_name, run_task_result) -> set[int]:
    """The runs a study records itself: its run task's result, its forecast scenarios' runs and its history-match
    confirmation runs."""
    runs = {run_task_result} if run_task_result is not None else set()
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if 'scenarios' in tables:
        columns = {r[1] for r in con.execute('PRAGMA table_info(scenarios)')}
        for column in ('run_id', 'base_run_id'):
            if column in columns:
                runs |= {r[0] for r in con.execute(f'SELECT {column} FROM scenarios WHERE study_id = ? '
                                                   f'AND {column} IS NOT NULL', (study_id,))}
    if {'hm_proposals', 'hm_studies'} <= tables:
        runs |= {r[0] for r in con.execute("SELECT p.confirm_run_id FROM hm_proposals p JOIN hm_studies h "
                                           "ON h.id = p.hm_id WHERE h.study = ? AND p.confirm_run_id IS NOT NULL",
                                           (study_name,))}
    return runs


def study_runs(con, study, tasks, spec, decks) -> set[int]:
    """The runs that are this study's (#58). Core's decks have no study: a deck is the study's own by its name (the
    study's `spec.deck`, as Core's own deck_flow_options decides) or when its deck task records it. A run counts when
    the study records it, or when it is on one of the study's own decks and no other study records it. So a deck two
    studies use never lends one study the run the other records."""
    own_deck = spec.get('deck') or study['name']
    recorded = _recorded_runs(con, study['id'], study['name'], task_result_id(tasks, 'run', 'run_id'))
    others = set()
    for other in con.execute("SELECT id, name FROM studies WHERE id != ?", (study['id'],)):
        row = con.execute("SELECT result_json FROM study_tasks WHERE study_id = ? AND task = 'run'",
                          (other['id'],)).fetchone()
        others |= _recorded_runs(con, other['id'], other['name'],
                                 task_result_id({'run': dict(row)} if row else {}, 'run', 'run_id'))
    recorded_deck = task_result_id(tasks, 'deck', 'deck_id')
    own_decks = [d['id'] for d in decks if d['name'] == own_deck or d['id'] == recorded_deck]
    on_own = {r[0] for r in con.execute(
        f"SELECT id FROM runs WHERE deck_id IN ({','.join('?' for _ in own_decks) or 'NULL'})", own_decks)}
    return recorded | (on_own - others)


def linked_model_versions(kind, tasks, decks):
    versions = {deck[f'{kind}_version_id'] for deck in decks}
    versions.add(task_result_id(tasks, kind, 'version_id'))
    return versions


def read_catalog(con, study, task_rows, spec) -> list[Artifact]:
    tasks = {row['task']: row for row in task_rows}
    deck_id = task_result_id(tasks, 'deck', 'deck_id')
    run_id = task_result_id(tasks, 'run', 'run_id')
    decks = linked_decks(con, study, tasks, spec)
    runs_of_study = study_runs(con, study, tasks, spec, decks)
    artifacts = []
    names = spec.get('models', {})
    for kind in MODEL_KINDS:
        version = task_result_id(tasks, kind, 'version_id')
        versions = linked_model_versions(kind, tasks, decks)
        placeholders = ','.join('?' for _ in versions)
        reports = con.execute(f"""
            SELECT v.id, v.version, v.status, m.name, f.path, f.sha256, f.size_bytes
            FROM {kind}_model_versions v JOIN {kind}_models m ON m.id = v.{kind}_model_id
            LEFT JOIN files f ON f.id = v.qc_report_file_id
            WHERE v.qc_report_file_id IS NOT NULL
              AND (m.name = ? OR v.id IN ({placeholders}))
            ORDER BY v.version DESC, v.id DESC
            """, (names.get(kind), *versions))
        for row in reports:
            stale = row['id'] == version and tasks[kind]['status'] != 'done'
            label = f"{kind} {row['name']} v{row['version']} (ID {row['id']}, {row['status']})"
            artifacts.append(Artifact('Model QC', label, row['path'], stale, row['sha256'], row['size_bytes']))

    for deck in decks:
        stale = deck['id'] == deck_id and tasks['deck']['status'] != 'done'
        label = f"Deck #{deck['id']} · {deck['name']} ({deck['status']})"
        artifacts.append(Artifact('Deck', label, deck['path'], stale, deck['sha256'], deck['size_bytes']))
        for run in con.execute("SELECT id, status, out_dir, log_path, smspec_path FROM runs "
                               "WHERE deck_id = ? ORDER BY id DESC", (deck['id'],)):
            if run['id'] not in runs_of_study:
                continue        # another study's run on a deck both record (#58)
            run_stale = stale or (run['id'] == run_id and tasks['run']['status'] != 'done')
            label = f"Run #{run['id']} · Deck #{deck['id']} ({run['status']})"
            artifacts.append(Artifact('Run folder', label, run['out_dir'], run_stale))
            for kind, field in (('Run log', 'log_path'), ('Run summary', 'smspec_path')):
                if run[field]:
                    artifacts.append(Artifact(kind, label, run[field], run_stale))

    latest_activity = con.execute("SELECT MAX(id) FROM study_events WHERE study_id = ? AND event != 'report'",
                                  (study['id'],)).fetchone()[0] or 0
    for row in con.execute("SELECT id, at, detail FROM study_events WHERE study_id = ? AND task = 'view' "
                           "AND event = 'report' ORDER BY id DESC", (study['id'],)):
        detail = _object(row['detail'])
        for format_, field in (('HTML', 'html'), ('Word', 'docx'), ('Trace', 'trace')):
            if detail.get(field):
                label = f"{format_} · Event #{row['id']} · {row['at']}"
                digest = detail.get('html_sha256') if field == 'html' else None
                artifacts.append(Artifact('Study report', label, detail[field], row['id'] < latest_activity, digest))
    return artifacts


def inspect_artifact(file_store: Path, study_folder: str, artifact: Artifact, *,
                     verify_digest: bool = False) -> tuple[str, Path | None]:
    """Resolve only in scoped local directories and return an openable path when available."""
    if not artifact.path:
        return 'No file recorded', None
    if not isinstance(artifact.path, str) or '\x00' in artifact.path:
        return 'Invalid local path', None
    path = Path(artifact.path)
    if not path.is_absolute():
        return 'Invalid local path', None

    central, local, suffixes = ARTIFACT_TYPES[artifact.kind]
    try:
        recorded_study = Path(study_folder)
        study = recorded_study.resolve()
        studies = file_store / 'studies'
        allowed = [file_store / directory for directory in central]
        if recorded_study.is_absolute() and study != studies and study.is_relative_to(studies):
            allowed.append(study / local)
        resolved = path.resolve()
        if not any(resolved != root and resolved.is_relative_to(root) for root in allowed):
            return 'Outside workspace scope', None
        info = resolved.stat()
        if artifact.is_directory:
            if not stat.S_ISDIR(info.st_mode):
                return 'Expected a directory', None
        elif not stat.S_ISREG(info.st_mode) or resolved.suffix.lower() not in suffixes:
            return 'Unsupported file type', None
        if artifact.size is not None and info.st_size != artifact.size:
            return 'File changed', None
        if verify_digest and artifact.sha256:
            with resolved.open('rb') as file:
                if hashlib.file_digest(file, 'sha256').hexdigest() != artifact.sha256:
                    return 'File changed', None
    except (FileNotFoundError, NotADirectoryError):
        return 'Missing', None
    except (OSError, RuntimeError, ValueError):
        return 'Unavailable', None
    return ('Stale reference' if artifact.stale else 'Available'), resolved
