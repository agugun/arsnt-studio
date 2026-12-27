"""Read-only presentation of Core's exact-revision review readiness; no approval policy."""
from __future__ import annotations

from dataclasses import dataclass
import json

KINDS = ('geo', 'fluid', 'res', 'well')
REQUIRED = {'kind', 'version_id', 'model_name', 'version', 'status', 'qc_ready_at',
            'qc_report', 'open_change_comments', 'recorded_decision', 'legacy_review',
            'engineering_acceptance'}


@dataclass(frozen=True)
class Target:
    kind: str
    version_id: int
    model_name: str
    version: int
    status: str
    report_id: int | None
    report_hash: str | None
    submitted: str | None
    changes: tuple[int, ...]

    @property
    def title(self):
        return f'{self.kind} {self.model_name} v{self.version} (ID {self.version_id})'


def target_for(snapshot, kind, version_id):
    """Only revisions on the pending projection can be inspected from this dashboard."""
    pending = (snapshot or {}).get('pending_reviews') or {}
    if not any((m['kind'], m['version_id']) == (kind, version_id) for m in pending.get('models', [])):
        return None
    row = next((m for m in snapshot.get('model_versions', [])
                if (m['kind'], m['version_id']) == (kind, version_id)), None)
    if row is None:
        return None
    changes = tuple(sorted(f['id'] for f in pending.get('feedback', [])
                           if f['model_kind'] == kind and f['version_id'] == version_id
                           and f.get('severity') == 'change' and f.get('status', 'open') == 'open'))
    return Target(kind, version_id, row['model_name'], row['version'], row['status'],
                  row.get('qc_report_file_id'), row.get('qc_report_sha256'),
                  row.get('qc_ready_at'), changes)


def check_declaration(contract):
    command = ((contract or {}).get('commands') or {}).get('review readiness')
    if not isinstance(command, dict):
        raise ValueError('Installed Core does not declare review readiness. Existing QA/QC review remains available.')
    fields = command.get('json')
    if not isinstance(fields, list) or not REQUIRED.issubset(fields):
        raise ValueError('Unsupported Core review readiness declaration.')
    return command


def _invalid_constant(value):
    raise ValueError(f'Invalid JSON constant: {value}')


def parse_readiness(stdout, returncode, target, stderr=''):
    if returncode != 0:
        raise ValueError(f'Core readiness refused (exit {returncode}): {stderr.strip() or "no diagnostic"}')
    try:
        data = json.loads(stdout, parse_constant=_invalid_constant)
    except (ValueError, TypeError) as exc:
        raise ValueError('Invalid Core review readiness JSON.') from exc
    if not isinstance(data, dict) or not REQUIRED.issubset(data):
        raise ValueError('Incomplete Core review readiness response.')
    if (type(data['version_id']) is not int or type(data['version']) is not int
            or (data['kind'], data['version_id'], data['model_name'], data['version'], data['status'],
                data['qc_ready_at']) != (target.kind, target.version_id, target.model_name, target.version,
                                         target.status, target.submitted)):
        raise ValueError('Core revision or submission changed. Refresh the study and check again.')
    report = data['qc_report']
    if report is not None:
        if (not isinstance(report, dict) or type(report.get('id')) is not int
                or not isinstance(report.get('sha256'), str)
                or (report['id'], report['sha256']) != (target.report_id, target.report_hash)):
            raise ValueError('Core QC report identity changed. Refresh the study and check again.')
    elif target.report_hash is not None:
        raise ValueError('Core QC report identity changed. Refresh the study and check again.')
    changes = data['open_change_comments']
    if (not isinstance(changes, list) or any(type(c) is not int or c <= 0 for c in changes)
            or tuple(sorted(changes)) != target.changes):
        raise ValueError('Core change comments changed. Refresh the study and check again.')
    guard, engineering = data['legacy_review'], data['engineering_acceptance']
    if (not isinstance(guard, dict) or type(guard.get('guard_passed')) is not bool
            or not isinstance(guard.get('message'), str)
            or not isinstance(engineering, dict) or not isinstance(engineering.get('state'), str)
            or not isinstance(engineering.get('message'), str)):
        raise ValueError('Invalid Core readiness guards.')
    return data


def summary(data):
    guard = data['legacy_review']
    engineering = data['engineering_acceptance']
    state = 'Passed' if guard['guard_passed'] else 'Blocked'
    comments = ', '.join(f'#{c}' for c in data['open_change_comments']) or 'None recorded'
    return (f"Existing Core review guards: {state} — {guard['message']}\n"
            f"Open change comments: {comments}\n"
            f"Engineering acceptance: {engineering['state'].replace('_', ' ')} — {engineering['message']}")
