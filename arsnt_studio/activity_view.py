"""Activity timeline filtering and AI-vs-human provenance panel (#266 / #107 / #38).

Wraps Studio's existing ``self.events`` QTreeWidget without mutating Core's SQLite database:
- Filters recorded ``study_events`` by task, actor, origin category (Human approval / AI / System),
  and free-text search.
- Explicitly displays Core's history window limit (latest 100 rows from ``study_events``).
- Distinguishes AI/agent suggestions from human approvals using recorded actor/event metadata
  without copying private prompts.
- Resets cleanly on study switch and deduplicates identical refresh payloads.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

HISTORY_LIMIT = 100

ORIGIN_LABELS = {
    'all': 'All origins',
    'human_approval': 'Human approval',
    'ai_agent': 'AI / agent',
    'system': 'System / Core',
}

_APPROVAL_EVENTS = frozenset({'approved', 'rejected', 'review_approved', 'review_rejected', 'decision'})
_AI_ACTOR_TOKENS = ('agent', 'ai', 'claude', 'codex', 'chatgpt', 'antigravity', 'copilot', 'assistant', 'modeler', 'bot')
_HUMAN_ACTOR_TOKENS = ('reviewer', 'engineer', 'user', 'human', 'owner', 'maintainer')


def classify_event_origin(event: dict) -> str:
    """Classify a recorded ``study_events`` row as ``human_approval``, ``ai_agent``, or ``system``."""
    ev_name = str(event.get('event') or '').strip().lower()
    actor = str(event.get('actor') or '').strip().lower()
    detail = str(event.get('detail') or '').strip().lower()

    if ev_name in _APPROVAL_EVENTS or 'approved' in ev_name or 'rejected' in ev_name:
        if 'auto-approve' in detail or 'automated' in detail or actor in ('auto', 'system'):
            return 'system'
        return 'human_approval'

    if any(tok in actor for tok in _AI_ACTOR_TOKENS):
        return 'ai_agent'
    if any(tok in actor for tok in _HUMAN_ACTOR_TOKENS):
        return 'human_approval'
    return 'system'


class ActivityTimelinePanel(QWidget):
    """Filterable wrapper around Studio's ``study_events`` table widget."""

    def __init__(self, events_table: QTableWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self.events = events_table
        self._study_name: str | None = None
        self._raw_events: list[dict] = []
        self._last_signature: tuple | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)

        bar.addWidget(QLabel('Task:'))
        self.task_combo = QComboBox()
        self.task_combo.addItem('All tasks', '')
        self.task_combo.currentIndexChanged.connect(self._apply_filters)
        bar.addWidget(self.task_combo)

        bar.addWidget(QLabel('Actor:'))
        self.actor_combo = QComboBox()
        self.actor_combo.addItem('All actors', '')
        self.actor_combo.currentIndexChanged.connect(self._apply_filters)
        bar.addWidget(self.actor_combo)

        bar.addWidget(QLabel('Origin:'))
        self.origin_combo = QComboBox()
        for key, label in ORIGIN_LABELS.items():
            self.origin_combo.addItem(label, key)
        self.origin_combo.currentIndexChanged.connect(self._apply_filters)
        bar.addWidget(self.origin_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText('Filter event or detail…')
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filters)
        bar.addWidget(self.search_edit, 1)

        self.reset_btn = QPushButton('Reset')
        self.reset_btn.clicked.connect(self.reset_filters)
        bar.addWidget(self.reset_btn)

        root.addLayout(bar)

        self.status_label = QLabel(
            f'Showing 0 of 0 recorded events (Core study_events window: latest {HISTORY_LIMIT} rows)'
        )
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        root.addWidget(self.events, 1)

    def reset_filters(self) -> None:
        self.task_combo.blockSignals(True)
        self.actor_combo.blockSignals(True)
        self.origin_combo.blockSignals(True)
        self.search_edit.blockSignals(True)
        self.task_combo.setCurrentIndex(0)
        self.actor_combo.setCurrentIndex(0)
        self.origin_combo.setCurrentIndex(0)
        self.search_edit.clear()
        self.task_combo.blockSignals(False)
        self.actor_combo.blockSignals(False)
        self.origin_combo.blockSignals(False)
        self.search_edit.blockSignals(False)
        self._apply_filters()

    def clear(self) -> None:
        self._study_name = None
        self._raw_events = []
        self._last_signature = None
        self.events.setRowCount(0)
        self._rebuild_combos([])
        self.status_label.setText(
            f'Showing 0 of 0 recorded events (Core study_events window: latest {HISTORY_LIMIT} rows)'
        )

    def set_events(self, events: list[dict], *, study_name: str | None = None) -> bool:
        """Load recorded ``study_events`` rows. Returns False when deduplicated against an identical refresh."""
        switched = study_name != self._study_name
        sig = (
            study_name,
            tuple(
                (e.get('id'), e.get('at'), e.get('task'), e.get('event'), e.get('actor'), e.get('detail'))
                for e in events
            ),
        )
        if not switched and sig == self._last_signature:
            return False

        self._study_name = study_name
        self._raw_events = [dict(e) for e in events]
        self._last_signature = sig

        if switched:
            self.reset_filters()
        self._rebuild_combos(self._raw_events)
        self._apply_filters()
        return True

    def _rebuild_combos(self, events: list[dict]) -> None:
        cur_task = self.task_combo.currentData() or ''
        cur_actor = self.actor_combo.currentData() or ''

        tasks = sorted({str(e.get('task') or '').strip() for e in events if str(e.get('task') or '').strip()})
        actors = sorted({str(e.get('actor') or '').strip() for e in events if str(e.get('actor') or '').strip()})

        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem('All tasks', '')
        for t in tasks:
            self.task_combo.addItem(t, t)
        idx = self.task_combo.findData(cur_task)
        self.task_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.task_combo.blockSignals(False)

        self.actor_combo.blockSignals(True)
        self.actor_combo.clear()
        self.actor_combo.addItem('All actors', '')
        for a in actors:
            self.actor_combo.addItem(a, a)
        idx = self.actor_combo.findData(cur_actor)
        self.actor_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.actor_combo.blockSignals(False)

    def _apply_filters(self) -> None:
        task_f = str(self.task_combo.currentData() or '')
        actor_f = str(self.actor_combo.currentData() or '')
        origin_f = str(self.origin_combo.currentData() or 'all')
        query = self.search_edit.text().strip().lower()

        rows: list[list[str]] = []
        human_count = 0
        ai_count = 0
        for e in self._raw_events:
            origin = classify_event_origin(e)
            if origin == 'human_approval':
                human_count += 1
            elif origin == 'ai_agent':
                ai_count += 1

            task_val = str(e.get('task') or '')
            actor_val = str(e.get('actor') or '')
            event_val = str(e.get('event') or '')
            detail_val = str(e.get('detail') or '')
            at_val = str(e.get('at') or '')

            if task_f and task_val != task_f:
                continue
            if actor_f and actor_val != actor_f:
                continue
            if origin_f != 'all' and origin != origin_f:
                continue
            if query:
                hay = f'{at_val} {task_val} {event_val} {actor_val} {detail_val}'.lower()
                if query not in hay:
                    continue

            tag = ORIGIN_LABELS.get(origin, origin)
            actor_display = f'{actor_val} [{tag}]' if actor_val else f'[{tag}]'
            rows.append([at_val, task_val, event_val, actor_display, detail_val])

        self.events.setRowCount(len(rows))
        for r_idx, row in enumerate(rows):
            for c_idx, cell in enumerate(row):
                self.events.setItem(r_idx, c_idx, QTableWidgetItem(cell))

        total = len(self._raw_events)
        limit_note = (
            f'Core study_events window: latest {HISTORY_LIMIT} rows (window full — older events truncated by query)'
            if total >= HISTORY_LIMIT
            else f'Core study_events window: latest {HISTORY_LIMIT} rows'
        )
        self.status_label.setText(
            f'Showing {len(rows)} of {total} recorded events '
            f'({human_count} human approval, {ai_count} AI/agent) · {limit_note}'
        )
