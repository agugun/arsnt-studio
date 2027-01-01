"""Workflow shortcuts bind pending evidence independently of the adopted task result."""
import pytest

from PySide6.QtWidgets import QInputDialog

from tests.test_review_decision import db, window  # noqa: F401


def pending_fluid(w):
    w.tabs.setCurrentWidget(w.workflow_page)
    w.refresh()
    task = next(t for t in w.current['tasks'] if t['task'] == 'fluid')
    return {a[0]: a[2] for a in w.workflow_actions_for(task)}


def test_pending_fluid_and_adopted_result_are_distinct(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window.workbench_page, 'open_stored_fluid', lambda c, i: opened.append(i))
    callbacks = pending_fluid(window)
    assert 'Open QC & Visualization' in callbacks
    callbacks['Open Fluid QA/QC']()
    assert opened == [102]
    assert window._stored_review_context[2]['core_id'] == 102


def test_resubmission_invalidates_shortcut(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, 'launch_stored_fluid', opened.append)
    click = pending_fluid(window)['Open Fluid QA/QC']
    db(window, "UPDATE fluid_model_versions SET qc_ready_at='2027-01-01' WHERE id=102")
    click()
    assert not opened


def test_competing_revision_requires_new_choice(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, 'launch_stored_fluid', opened.append)
    click = pending_fluid(window)['Open Fluid QA/QC']
    db(window, "UPDATE fluid_model_versions SET status='qc_ready',qc_report_file_id=1 WHERE id=103")
    click()
    assert not opened
    choose = pending_fluid(window)['Open Fluid QA/QC…']
    monkeypatch.setattr(QInputDialog, 'getItem', lambda *args: ('SPE1_Oil v3 (ID 103)', True))
    choose()
    assert opened == [103]


def test_stale_board_refuses_old_callback(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, 'launch_stored_fluid', opened.append)
    click = pending_fluid(window)['Open Fluid QA/QC']
    window.board_fresh = False
    click()
    assert not opened


@pytest.mark.parametrize('kind,name,label', [('geo', 'SPE1_Geo', 'Geological'), ('res', 'SPE1_Res', 'Rock'),
                                             ('well', 'SPE1_Wells', 'Well')])
def test_pending_model_without_task_result(window, monkeypatch, kind, name, label):
    db(window, f'INSERT INTO {kind}_models VALUES (1,?)', name)
    db(window, f"INSERT INTO {kind}_model_versions VALUES (102,1,1,'qc_ready',1,'2027-01-01')")
    window.tabs.setCurrentWidget(window.workflow_page)
    window.refresh()
    opened = []
    monkeypatch.setattr(window, 'launch_embedded_workbench', lambda k, i, title: opened.append((k, i)))
    actions = window.workflow_actions_for(dict(task=kind, status='in_progress'))
    next(a for a in actions if a[0] == f'Open {label} QA/QC')[2]()
    assert opened == [(kind, 102)]
    selected = window.workbench_page.selected_model_version()
    assert (selected['kind'], selected['version_id']) == (kind, 102)
