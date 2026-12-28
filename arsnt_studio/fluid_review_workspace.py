"""Read-only fluid review lifecycle; all Core and evidence work runs off-thread."""
from __future__ import annotations

import json
from uuid import uuid4

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from .backend import Connection, StudyReader
from .fluid_review_data import resolve_pointer, selected_scope
from .fluid_review_panel import FluidReviewPanel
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
        self._attempted = False
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        self.refresh_button = QPushButton('Refresh review')
        self.refresh_button.clicked.connect(self.refresh)
        root.addWidget(self.refresh_button, 0, Qt.AlignLeft)
        note = QLabel('Review findings are a separate read-only Core snapshot. Refresh stored data to update plots.')
        note.setWordWrap(True)
        root.addWidget(note)
        self.panel = FluidReviewPanel(self)
        self.panel.evidence_requested.connect(self._request_evidence)
        root.addWidget(self.panel, 1)
        self.clear()

    def clear(self):
        self._generation += 1
        self._target = None
        self._summary = None
        self._attempted = False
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
        self._attempted = True
        connection, version_id = self._target
        review_id = uuid4().hex
        self.panel.clear(f'Fluid revision #{version_id} — reading Core review…')
        self.panel.context.setToolTip('')
        self.refresh_button.setEnabled(False)
        job = _Read(self._generation, connection,
                    lambda reader: reader.read_fluid_review_summary(version_id, review_id))
        job.signals.finished.connect(self._summary_finished, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(job)

    def _check_workspace(self):
        if Connection.load(self._target[0].config) != self._target[0]:
            raise ValueError('Workspace storage paths changed. Reopen the configuration.')

    def _summary_finished(self, generation, summary, error):
        if self._target is None or generation != self._generation:
            return
        self.refresh_button.setEnabled(True)
        try:
            if error:
                raise ValueError(error)
            self._check_workspace()
            self.panel.set_summary(summary)
            self.panel.context.setToolTip(
                f"Revision SHA-256: {summary['inventory']['revision_sha256']}\n"
                f"Inventory SHA-256: {summary['inventory_sha256']}")
            self._summary = summary
        except Exception as exc:
            self.panel.clear(f'Review unavailable: {exc}')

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
            self.panel.clear(f'Review unavailable: {exc}')
            self.panel.context.setToolTip('')
            return
        text, curve = result if result is not None else ('', None)
        self.panel.set_evidence_result(request, text=text, error=error, curve=curve)
