"""Fluid review lifecycle; explicit draft registration and all Core work run off-thread."""
from __future__ import annotations

import json
from uuid import uuid4

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from .backend import Connection, StudyReader
from .fluid_review_data import resolve_pointer, selected_scope
from .fluid_review_panel import FluidReviewPanel, SCOPE_LABELS
from .fluid_review_curve import prepare_curve


def _preview(value, limit=6000):
    """Bound the displayed fragment, not the verified canonical evidence."""
    parts = []
    remaining = limit
    for part in json.JSONEncoder(indent=2, ensure_ascii=False).iterencode(value):
        if len(part) > remaining:
            parts.append(part[:remaining])
            parts.append('\n[Preview truncated; full scope evidence is available through Core.]')
            break
        parts.append(part)
        remaining -= len(part)
    return ''.join(parts)


def _evidence_text(reader, summary, request):
    inv = summary['inventory']
    if (request.version_id, request.review_id, request.revision_sha256, request.inventory_sha256) != (
            inv['version_id'], inv['review_id'], inv['revision_sha256'], summary['inventory_sha256']):
        raise ValueError('Review identity changed. Refresh review.')
    scope = selected_scope(summary, request.scope)
    matches = [f for f in scope['findings'] if f['rule']['rule_id'] == request.rule_id
               and f['assessment']['finding_sha256'] == request.finding_sha256]
    if len(matches) != 1 or request.evidence_refs != tuple(
            (r['source'], r['sha256'], r['anchor']) for r in matches[0]['evidence']):
        raise ValueError('Finding references changed. Refresh review.')
    result = reader.read_fluid_review_evidence(summary, request.scope)['evidence']
    document = json.loads(result['canonical_json'])
    anchored = [resolve_pointer(document, anchor) for _, _, anchor in request.evidence_refs]
    text = '\n\n'.join(
        f'{source}\nSHA-256: {digest}\nAnchor: {anchor}\n{_preview(value)}'
        for (source, digest, anchor), value in zip(request.evidence_refs, anchored))
    return text, prepare_curve(request, anchored)


_BLOCKER_LABELS = {
    'approved_policy_unavailable': 'Approved engineering policy not available',
    'complete_engineering_coverage_unverified': 'Complete engineering QC coverage not verified',
    'human_authorization_required': 'Human engineering authorization required',
    'mandatory_failed': 'Mandatory check failed',
    'mandatory_not_evaluated': 'Mandatory check not evaluated',
    'material_warning_unacknowledged': 'Material warning remains unacknowledged',
    'legacy:not_qc_ready': 'Legacy review is not ready',
}


def _readiness_text(result, summary):
    """Render Core observations, never create or waive a blocker."""
    legacy = result['legacy']
    lines = [f"Legacy model status: {legacy['status']} · Legacy review guard: "
             + ('passed at capture' if legacy['guard_passed'] else
                f"blocked ({legacy['reason']})")]
    if legacy['open_change_comments']:
        lines.append('Open change comments: ' + ', '.join(map(str, legacy['open_change_comments'])))
    descriptions = {(s['scope'], f['rule']['rule_id'], f['assessment']['finding_sha256']):
                    f['rule']['description'] for s in summary['inventory']['scopes'] for f in s['findings']}
    lines.append('')
    for blocker in result['blockers']:
        code = blocker['code']
        parts = [_BLOCKER_LABELS.get(code, code)]
        if blocker['scope']:
            parts.append(SCOPE_LABELS.get(blocker['scope'], blocker['scope']))
        if blocker['rule_id']:
            key = (blocker['scope'], blocker['rule_id'], blocker['finding_sha256'])
            description = descriptions.get(key)
            parts.append(f"{description} ({blocker['rule_id']})" if description else blocker['rule_id'])
        if blocker['draft_intent_supplied']:
            parts.append('saved draft supplied; not acknowledged')
        lines.append(' · '.join(parts))
    lines.extend(('', f"Draft evidence receipt: file #{result['receipt']['file_id']} · SHA-256 "
                  f"{result['receipt']['file_sha256']}"))
    return '\n'.join(lines)


_AUTO_STATUS = {
    'not_submitted': 'This revision has no submitted automatic QC evidence.',
    'not_registered': 'No automatic QC receipt is registered for this submission.',
    'stale': 'Automatic QC evidence is stale.',
    'pending': 'Automatic QC has no confirmed capture yet (it may have been interrupted).',
    'failed': 'Automatic QC capture failed. The model submission is unchanged.',
}


def _captured_review(automatic):
    receipt = automatic['receipt']
    status = (f"Automatic draft QC evidence captured · file #{receipt['file_id']}. "
              'Engineering acceptance not evaluated.')
    return automatic['summary'], receipt, status, None


def _load_review(reader, version_id, review_id):
    """Prefer discovery v1; only unresolved capture needs a lifecycle observation."""
    try:
        automatic = reader.read_fluid_auto_review(version_id)
    except ValueError as exc:
        status = f'Automatic QC evidence unavailable: {exc}'
    else:
        if automatic['state'] == 'captured':
            return _captured_review(automatic)
        status = _AUTO_STATUS[automatic['state']]

    retry_target = None
    try:
        lifecycle, retry_supported = reader.read_fluid_auto_qc_status(version_id)
    except ValueError:
        # Older Core or refused status: keep v1/live review without retry.
        status += ' Capture lifecycle status unavailable; retry not offered.'
    else:
        if lifecycle['state'] == 'captured':
            # Capture may have finished between the two snapshots. Never
            # combine a status receipt with an unrelated inventory.
            try:
                current = reader.read_fluid_auto_review(version_id)
                if current['state'] == 'captured' and current['receipt'] == lifecycle['receipt']:
                    return _captured_review(current)
            except ValueError:
                pass
            status = 'Automatic QC observation changed during the read. Refresh review.'
        else:
            status = _AUTO_STATUS[lifecycle['state']]
            if lifecycle['retry_allowed'] and retry_supported:
                retry_target = lifecycle
            elif lifecycle['retry_allowed']:
                status += ' Installed Core does not declare compatible retry.'

    try:
        summary = reader.read_fluid_review_summary(version_id, review_id)
    except ValueError as exc:
        if retry_target is None:
            raise ValueError(f'{status} Live review unavailable: {exc}') from None
        return None, None, f'{status} Live review unavailable: {exc}', retry_target
    return summary, None, status + ' Showing live draft findings instead.', retry_target


class _Signals(QObject):
    finished = Signal(object, object, str)


class _Read(QRunnable):
    def __init__(self, token, connection, operation):
        super().__init__()
        self.token, self.connection, self.operation = token, connection, operation
        self.signals = _Signals()

    def run(self):
        try:
            result = self.operation(StudyReader(self.connection))
        except Exception as exc:
            self.signals.finished.emit(self.token, None, str(exc))
        else:
            self.signals.finished.emit(self.token, result, '')


class FluidReviewWorkspace(QWidget):
    """Own independent snapshot reads; never make or submit acceptance decisions."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._target = None
        self._generation = 0
        self._summary = None
        self._auto_receipt = None
        self._retry_target = None
        self._retry_running = None
        self._attempted = False
        self._preflight_epoch = 0
        self._preflight_running = None
        self._preflight_refused = False
        self._draft_signature = None
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        self.refresh_button = QPushButton('Refresh review')
        self.refresh_button.clicked.connect(self.refresh)
        actions = QHBoxLayout()
        actions.addWidget(self.refresh_button)
        self.readiness_button = QPushButton('Check review readiness')
        self.readiness_button.setToolTip('Registers a draft evidence receipt in Core and checks the saved warning '
                                         'drafts. This is diagnostic only, not acceptance.')
        self.readiness_button.clicked.connect(self.check_readiness)
        actions.addWidget(self.readiness_button)
        self.retry_button = QPushButton('Retry automatic QC')
        self.retry_button.clicked.connect(self.retry_automatic_qc)
        actions.addWidget(self.retry_button)
        actions.addStretch(1)
        root.addLayout(actions)
        self.review_note = QLabel()
        self.review_note.setTextFormat(Qt.PlainText)
        self.review_note.setWordWrap(True)
        root.addWidget(self.review_note)
        self.readiness_status = QLabel()
        self.readiness_status.setTextFormat(Qt.PlainText)
        self.readiness_status.setWordWrap(True)
        root.addWidget(self.readiness_status)
        self.readiness_details = QPlainTextEdit()
        self.readiness_details.setReadOnly(True)
        self.readiness_details.setMinimumHeight(115)
        self.readiness_details.setMaximumHeight(150)
        self.readiness_details.setAccessibleName('Core readiness blockers and legacy guard')
        root.addWidget(self.readiness_details)
        self.panel = FluidReviewPanel(self)
        self.panel.evidence_requested.connect(self._request_evidence)
        self.panel.readiness_changed.connect(self._draft_state_changed)
        root.addWidget(self.panel, 1)
        self.clear()

    def clear(self):
        self._generation += 1
        self._target = None
        self._summary = None
        self._auto_receipt = None
        self._retry_target = None
        self.panel.setEnabled(True)
        self.retry_button.hide()
        self.review_note.clear()
        self._attempted = False
        self._reset_preflight()
        self.refresh_button.setEnabled(False)
        self.panel.clear()
        self.panel.context.setToolTip('')

    def set_target(self, connection, version_id):
        self.clear()
        self._target = connection, version_id
        self.refresh_button.setEnabled(True)
        self.panel.clear(f'Fluid revision #{version_id} — open review to read current findings.')

    def activate(self):
        if self._target is not None and not self._attempted:
            self.refresh()

    def refresh(self):
        if self._target is None:
            return
        self._generation += 1
        self._summary = None
        self._auto_receipt = None
        self._retry_target = None
        self.panel.setEnabled(True)
        self.retry_button.hide()
        self.review_note.clear()
        self._attempted = True
        self._reset_preflight()
        connection, version_id = self._target
        review_id = uuid4().hex
        self.panel.clear(f'Fluid revision #{version_id} — reading Core review…')
        self.panel.context.setToolTip('')
        self.refresh_button.setEnabled(False)
        job = _Read(self._generation, connection,
                    lambda reader: _load_review(reader, version_id, review_id))
        job.signals.finished.connect(self._summary_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _check_workspace(self):
        if Connection.load(self._target[0].config) != self._target[0]:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')

    def _summary_finished(self, generation, result, error):
        if self._target is None or generation != self._generation:
            return
        self.refresh_button.setEnabled(True)
        try:
            if error:
                raise ValueError(error)
            self._check_workspace()
            summary, receipt, status, retry_target = result
            if summary is not None:
                self.panel.set_summary(summary)
                self.panel.context.setToolTip(
                    f"Revision SHA-256: {summary['inventory']['revision_sha256']}\n"
                    f"Inventory SHA-256: {summary['inventory_sha256']}")
            else:
                self.panel.clear('Live review unavailable. Retry automatic QC or refresh review.')
                self.panel.context.setToolTip('')
            self._retry_target = retry_target
            self._summary = summary
            self._auto_receipt = receipt
            self.review_note.setText(status + (
                ' Readiness checks reuse this receipt.' if receipt else
                ' Checking readiness explicitly registers draft evidence; not an approval.' if summary else ''))
            self.readiness_button.setToolTip(
                'Checks the exact automatic receipt without registering new evidence; not acceptance.'
                if receipt else 'Registers draft evidence in Core and checks saved warning drafts; not acceptance.')
            if receipt:
                self.panel.context.setToolTip(self.panel.context.toolTip() +
                    f"\nAutomatic receipt file #{receipt['file_id']} · SHA-256: {receipt['file_sha256']}")
            self._draft_state_changed()
        except Exception as exc:
            self._summary = None
            self._auto_receipt = None
            self._retry_target = None
            self.retry_button.hide()
            self.review_note.clear()
            self.panel.context.setToolTip('')
            self.panel.clear(f'Review unavailable: {exc}')
            self._reset_preflight()

    def _request_evidence(self, request):
        if self._target is None or self._summary is None:
            return
        connection = self._target[0]
        summary = self._summary
        job = _Read((self._generation, request), connection,
                    lambda reader: _evidence_text(reader, summary, request))
        job.signals.finished.connect(self._evidence_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _evidence_finished(self, token, result, error):
        generation, request = token
        if self._target is None or generation != self._generation:
            return
        try:
            self._check_workspace()
        except Exception as exc:
            self._summary = None
            self._auto_receipt = None
            self._retry_target = None
            self.retry_button.hide()
            self.review_note.clear()
            self.panel.clear(f'Review unavailable: {exc}')
            self.panel.context.setToolTip('')
            return
        text, curve = result if result is not None else ('', None)
        self.panel.set_evidence_result(request, text=text, error=error, curve=curve)

    def _hide_preflight(self):
        self.readiness_details.clear()
        self.readiness_details.hide()
        self.readiness_status.clear()
        self.readiness_status.hide()

    def _reset_preflight(self):
        # Do not abandon a worker that may already have registered evidence.
        # Its reply is ignored; no other explicit check starts until it ends.
        self._preflight_epoch += 1
        self._preflight_refused = False
        self._draft_signature = None
        self._hide_preflight()
        self.readiness_button.setEnabled(False)
        self._update_retry_button()

    def _update_readiness_button(self):
        self.readiness_button.setEnabled(
            self._target is not None and self._summary is not None
            and self.panel.preflight_available() and not self._preflight_refused
            and self._preflight_running is None and self._retry_running is None)
        self._update_retry_button()

    def _draft_state_changed(self):
        signature = (self.panel.warning_drafts(), self.panel.preflight_available())
        if signature != self._draft_signature:
            self._draft_signature = signature
            self._preflight_epoch += 1
            if not self._preflight_refused:
                self._hide_preflight()
            if self._preflight_running is not None and self._summary is not None:
                self.readiness_status.setText('Previous readiness check superseded. Any registered draft receipt may remain.')
                self.readiness_status.show()
        self._update_readiness_button()

    def _update_retry_button(self):
        target = self._retry_target
        visible = self._target is not None and target is not None
        self.retry_button.setVisible(visible)
        draft_free = (not self.panel.warning_drafts()
                      and (self._summary is None or self.panel.preflight_available()))
        self.retry_button.setEnabled(visible and draft_free and self._retry_running is None
                                     and self._preflight_running is None and not self._preflight_refused)
        if visible:
            text = (f"Retry the observed revision #{target['version_id']}, report #{target['report_file_id']}, "
                    f"submitted {target['submitted_at']} (UTC). Not an approval.")
            if not draft_free:
                text += ' Clear saved or unsaved warning drafts before retrying.'
            self.retry_button.setToolTip(text)

    def retry_automatic_qc(self):
        """One explicit retry, never a registration fallback or acceptance."""
        if not self.retry_button.isEnabled() or self._retry_target is None:
            return
        try:
            self._check_workspace()
        except Exception as exc:
            self.clear()
            self.panel.clear(f'Review unavailable: {exc}')
            return
        target = self._retry_target
        token = self._generation
        self._retry_running = token
        self._hide_preflight()
        self.panel.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.review_note.setText('Retrying automatic QC for the observed submission… Not an approval.')
        self._update_readiness_button()
        job = _Read(token, self._target[0], lambda reader: reader.retry_fluid_auto_qc(target))
        job.signals.finished.connect(self._retry_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _retry_finished(self, generation, result, error):
        if generation != self._retry_running:
            return
        self._retry_running = None
        if self._target is None or generation != self._generation:
            self._update_readiness_button()
            return
        self.panel.setEnabled(True)
        self.refresh_button.setEnabled(True)
        try:
            self._check_workspace()
        except Exception as exc:
            self.clear()
            self.panel.clear(f'Review unavailable: {exc}')
            return
        if error:
            # A timed-out or refused command may have committed. Never assume
            # outcome, write another receipt, or repeat without a new observation.
            self._retry_target = None
            self._preflight_refused = True
            self.review_note.setText(f'Automatic QC retry unavailable: {error} Refresh review before retrying.')
            self._update_readiness_button()
        else:
            # Read current Core evidence afresh; the receipt returned by retry
            # is not a guarantee the selected submission is still current.
            self.refresh()

    def check_readiness(self):
        """Diagnose with the automatic receipt, or explicitly register live draft evidence."""
        if not self.readiness_button.isEnabled():
            return
        try:
            self._check_workspace()
        except Exception as exc:
            self._summary = None
            self._auto_receipt = None
            self._retry_target = None
            self.retry_button.hide()
            self.review_note.clear()
            self.panel.clear(f'Review unavailable: {exc}')
            self.panel.context.setToolTip('')
            self._reset_preflight()
            return
        summary = self._summary
        drafts = self.panel.warning_drafts()
        token = (self._generation, self._preflight_epoch, drafts)
        self._preflight_running = token
        self._update_readiness_button()
        self._hide_preflight()
        self.readiness_status.setText(f'Checking Core readiness with {len(drafts)} saved warning draft(s)…')
        self.readiness_status.show()
        receipt = self._auto_receipt
        operation = (lambda reader: reader.check_fluid_auto_preflight(summary, receipt, drafts)) if receipt else (
            lambda reader: reader.check_fluid_review_preflight(summary, drafts))
        job = _Read(token, self._target[0], operation)
        job.signals.finished.connect(self._preflight_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _preflight_finished(self, token, result, error):
        if token != self._preflight_running:
            return
        self._preflight_running = None
        generation, epoch, drafts = token
        if (self._target is None or self._summary is None or generation != self._generation
                or epoch != self._preflight_epoch or drafts != self.panel.warning_drafts()
                or not self.panel.preflight_available()):
            self._update_readiness_button()
            return
        try:
            self._check_workspace()
        except Exception as exc:
            self._summary = None
            self._auto_receipt = None
            self._retry_target = None
            self.retry_button.hide()
            self.review_note.clear()
            self.panel.clear(f'Review unavailable: {exc}')
            self.panel.context.setToolTip('')
            self._reset_preflight()
            return
        if error:
            # Refusal can signal stale data. Never retry a different identity
            # or discard saved drafts silently; a refresh explicitly clears them.
            self._preflight_refused = True
            self.readiness_status.setText(f'Readiness unavailable: {error} Refresh review before retrying.')
            self.readiness_status.show()
        else:
            self.readiness_status.setText(
                f"{len(result['blockers'])} unresolved Core blockers at capture · "
                'Engineering acceptance not evaluated.')
            self.readiness_status.show()
            self.readiness_details.setPlainText(_readiness_text(result, self._summary))
            self.readiness_details.show()
        self._update_readiness_button()
