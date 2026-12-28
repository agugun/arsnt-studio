"""Focused Qt tests for M4.15 Activity Timeline filtering, AI-vs-human provenance, and study isolation (#266 / #107)."""
from __future__ import annotations

from PySide6.QtWidgets import QTableWidget

from arsnt_studio.activity_view import ActivityTimelinePanel, HISTORY_LIMIT, classify_event_origin


def _sample_events() -> list[dict]:
    return [
        {
            'id': 3,
            'at': '2026-12-28T10:02:00Z',
            'task': 'fluid',
            'event': 'approved',
            'actor': 'engineer_a',
            'detail': 'Fluid v1 approved after review',
        },
        {
            'id': 2,
            'at': '2026-12-28T10:01:00Z',
            'task': 'sim',
            'event': 'run_submitted',
            'actor': 'claude_agent',
            'detail': 'Submitted Flow run #7 for SPE1',
        },
        {
            'id': 1,
            'at': '2026-12-28T10:00:00Z',
            'task': 'geo',
            'event': 'approved',
            'actor': 'system',
            'detail': 'Automated auto-approve rule applied',
        },
    ]


def test_classify_event_origin_distinguishes_human_ai_and_system():
    evs = _sample_events()
    assert classify_event_origin(evs[0]) == 'human_approval'
    assert classify_event_origin(evs[1]) == 'ai_agent'
    assert classify_event_origin(evs[2]) == 'system'


def test_activity_timeline_filters_dedup_history_limit_and_study_isolation(qtbot):
    table = QTableWidget(0, 5)
    table.setHorizontalHeaderLabels(['At', 'Task', 'Event', 'Actor', 'Detail'])
    panel = ActivityTimelinePanel(table)
    qtbot.addWidget(panel)

    evs = _sample_events()
    assert panel.set_events(evs, study_name='SPE1') is True
    # Identical refresh is deduplicated
    assert panel.set_events(evs, study_name='SPE1') is False
    assert table.rowCount() == 3
    assert '1 human approval, 1 AI/agent' in panel.status_label.text()
    assert f'latest {HISTORY_LIMIT} rows' in panel.status_label.text()

    # Filter by origin = Human approval
    panel.origin_combo.setCurrentIndex(panel.origin_combo.findData('human_approval'))
    assert table.rowCount() == 1
    assert 'engineer_a [Human approval]' in table.item(0, 3).text()

    # Filter by origin = AI / agent
    panel.origin_combo.setCurrentIndex(panel.origin_combo.findData('ai_agent'))
    assert table.rowCount() == 1
    assert 'claude_agent [AI / agent]' in table.item(0, 3).text()

    # Reset and filter by task + search text
    panel.reset_btn.click()
    assert table.rowCount() == 3
    panel.task_combo.setCurrentIndex(panel.task_combo.findData('sim'))
    assert table.rowCount() == 1
    panel.search_edit.setText('nonexistent')
    assert table.rowCount() == 0

    # Switching study resets active filters and isolates rows
    other_events = [
        {'id': 9, 'at': '2026-12-28T11:00:00Z', 'task': 'well', 'event': 'imported', 'actor': 'codex_agent', 'detail': 'SPE9 wells'}
    ]
    assert panel.set_events(other_events, study_name='SPE9') is True
    assert panel.search_edit.text() == ''
    assert panel.task_combo.currentData() == ''
    assert table.rowCount() == 1
    assert 'SPE9 wells' in table.item(0, 4).text()

    # Full 100-row window triggers truncation note
    full = [
        {'id': i, 'at': '2026-12-28T12:00:00Z', 'task': 'sim', 'event': 'tick', 'actor': 'core', 'detail': f'e{i}'}
        for i in range(HISTORY_LIMIT)
    ]
    panel.set_events(full, study_name='SPE9')
    assert 'window full' in panel.status_label.text()
