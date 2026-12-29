"""The study overview above the workflow (#31): progress with its denominator explained, what needs attention with
links to the exact targets, why waiting tasks can't run, guidance on an empty workspace, and a stale board."""
import json
import sqlite3

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from arsnt_studio import overview as ov
from arsnt_studio.app import Studio

CHAIN = {'data': '', 'fluid': 'data', 'geo': 'data', 'res': 'geo', 'well': 'data', 'deck': 'fluid,geo,res,well',
         'run': 'deck', 'view': 'run', 'match': 'run', 'forecast': 'run'}


def snap(states, *, status='active', results=None, notes=None, **extra):
    """A board with Core's ten tasks in the given states (the rest waiting)."""
    tasks = [{'task': t, 'status': states.get(t, 'waiting'), 'depends_on': deps, 'note': (notes or {}).get(t),
              'result_json': json.dumps((results or {})[t]) if t in (results or {}) else None}
             for t, deps in CHAIN.items()]
    return {'study': {'id': 1, 'name': 'SPE1', 'status': status}, 'tasks': tasks, 'requests': [],
            'open_feedback': [], 'pending_reviews': {}, **extra}


def texts(lines):
    return [line.text for line in lines]


# ---------------------------------------------------------------- progress

def test_progress_counts_applicable_tasks_and_says_what_they_are():
    p = ov.progress(snap({'data': 'done', 'fluid': 'done', 'geo': 'failed'}))
    assert (p.done, p.applicable, p.total) == (2, 10, 10) and p.text == '2 of 10 applicable tasks done'
    assert "the study's 10 recorded tasks, none left out" in p.definition and 'OPM Flow' in p.definition


def test_a_skipped_match_is_left_out_with_its_reason():
    p = ov.progress(snap({t: 'done' for t in CHAIN if t not in ('forecast',)},
                         results={'match': {'skipped': 'no production history'}}))
    assert (p.done, p.applicable) == (8, 9)
    assert 'less match (skipped: no production history)' in p.definition


def test_a_complete_study_leaves_out_the_optional_tasks_it_never_started():
    p = ov.progress(snap({t: 'done' for t in CHAIN if t not in ('match', 'forecast')}, status='complete'))
    assert (p.done, p.applicable) == (8, 8) and p.text == '8 of 8 applicable tasks done'
    assert 'match (optional, never started' in p.definition and 'forecast (optional' in p.definition
    # while the study is active they still count: they can still be done
    assert ov.progress(snap({t: 'done' for t in CHAIN if t not in ('match', 'forecast')})).applicable == 10


def test_no_applicable_tasks():
    p = ov.progress({'study': {'id': 1, 'name': 'X', 'status': 'active'}, 'tasks': []})
    assert p.applicable == 0 and p.text.startswith('No applicable tasks')


# ---------------------------------------------------------------- attention and next steps

def test_attention_lists_reviews_failures_blocks_and_requests_with_their_targets():
    board = snap({'data': 'done', 'fluid': 'failed', 'well': 'blocked'},
                 notes={'fluid': 'PVT table rejected by the validator', 'well': 'waiting for request 3 (data)'},
                 requests=[{'id': 3, 'from_task': 'well', 'to_task': 'data', 'kind': 'missing_data',
                            'message': 'No deviation survey for PROD1', 'status': 'open'}],
                 open_feedback=[{'id': 4, 'model_kind': 'geo', 'model_name': 'SPE1_Geo', 'version_id': 5,
                                 'waits_on_modeler': 0},
                                {'id': 5, 'model_kind': 'geo', 'model_name': 'SPE1_Geo', 'version_id': 5,
                                 'waits_on_modeler': 1}],
                 pending_reviews={'models': [{'kind': 'geo', 'model_name': 'SPE1_Geo', 'version': 2,
                                              'version_id': 5}],
                                  'decks': [{'id': 7, 'name': 'SPE1'}]})
    lines = ov.attention(board)
    assert [(l.text, l.target) for l in lines if not l.heading] == [
        ('geo SPE1_Geo v2 (version ID 5) is QC ready: waiting for your review', ('review', 'Model QC', 'geo', 5)),
        ('Initial state of deck #7 (SPE1) is waiting for your decision', ('review', 'Initial state', 'deck', 7)),
        ('Feedback #4 on geo SPE1_Geo (version ID 5) waits on the reviewer', ('feedback', 4)),
        ('Feedback #5 on geo SPE1_Geo (version ID 5) waits on the modeler', ('feedback', 5)),
        ('fluid failed: PVT table rejected by the validator', ('task', 'fluid')),
        ('well is blocked: waiting for request #3 (data)', ('task', 'well')),
        ('Request #3: well asks data (missing_data): No deviation survey for PROD1', ('request', 3)),
    ]
    assert [l.text for l in lines if l.heading] == ['Human reviews', 'Review comments waiting on the modeler',
                                                    'Failed tasks', 'Agent requests']
    assert ov.attention(snap({'data': 'done'})) == []                # nothing: the panel says so


def test_next_steps_explain_why_each_waiting_task_cannot_run():
    lines = ov.next_steps(snap({'data': 'done', 'fluid': 'in_progress', 'geo': 'ready', 'well': 'done'},
                               notes={'run': 'waits for deck again (reopened)'}))
    assert texts(lines) == [
        'Next', 'fluid is in progress', 'geo is ready to start',
        'Waiting', 'res waits for geo (ready)', 'deck waits for fluid (in_progress), geo (ready), res (waiting)',
        'run waits for deck (waiting)', 'view waits for run (waiting)', 'match waits for run (waiting) (optional)',
        'forecast waits for run (waiting) (optional)']
    # a waiting task whose dependencies are all done: Core's note says why
    held = snap({t: 'done' for t in ('data', 'fluid', 'geo', 'res', 'well')}, notes={'deck': 'reopened'})
    assert 'deck reopened' in texts(ov.next_steps(held))
    assert texts(ov.next_steps(snap({t: 'done' for t in CHAIN}, status='complete'))) == ['The study is complete.']


# ---------------------------------------------------------------- in Studio

@pytest.fixture
def studio(qtbot, collaboration_workspace, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, 'warning', lambda _p, title, text: warnings.append(text))
    window = Studio(None)
    qtbot.addWidget(window)
    window.timer.stop()
    return type('S', (), {'w': window, 'ws': collaboration_workspace, 'warnings': warnings})


def listed(w):
    return [w.overview_list.item(i).text().strip() for i in range(w.overview_list.count())]


def click(w, text):
    item = next(w.overview_list.item(i) for i in range(w.overview_list.count())
                if w.overview_list.item(i).text().strip().startswith(text))
    w.overview_list.itemClicked.emit(item)          # as a click does: the signal, then the handler


def property_value(w, key):
    root = w.property_tree.invisibleRootItem()
    for g in range(root.childCount()):
        group = root.child(g)
        for c in range(group.childCount()):
            if group.child(c).text(0) == key:
                return group.child(c).text(1)
    return None


def connect(s):
    s.w.connect_config(str(s.ws.config))
    s.w.show()
    s.w.selector.setCurrentIndex(s.w.selector.findData(1))
    s.w.refresh()


def test_before_connecting_the_overview_says_how(studio):
    assert listed(studio.w)[0] == 'No workspace connected' and 'Open Config' in listed(studio.w)[1]


def test_an_empty_workspace_gets_sample_guidance(studio):
    with sqlite3.connect(studio.ws.database) as con:
        con.execute('DELETE FROM studies')
    studio.w.connect_config(str(studio.ws.config))
    text = listed(studio.w)
    assert text[0] == 'This workspace has no study yet'
    assert f'arsnt --config {studio.ws.config} study init SPE1 --sample spe1' in text[2]
    assert studio.w.overview_progress.text() == 'No studies' and not studio.w.overview_bar.isVisibleTo(studio.w)
    click(studio.w, 'cd ')
    assert QApplication.clipboard().text() == text[2]


def test_a_partial_study_and_its_links(qtbot, studio):
    connect(studio)
    w = studio.w
    tasks = w.current['tasks']
    done = sum(t['status'] == 'done' for t in tasks)
    assert w.overview_progress.text() == f'SPE1 · active · {done} of {len(tasks)} applicable tasks done'
    assert f'{done} of {len(tasks)} applicable tasks done' in w.summary.text()           # the banner agrees
    assert w._nav_items[(0, None)].text(0) == f'Workflow ({done}/{len(tasks)})'          # and the tree
    text = listed(w)
    assert 'fluid SPE1_Oil v2 (version ID 102) is QC ready: waiting for your review' in text
    assert 'Initial state of deck #10 (SPE1) is waiting for your decision' in text
    assert 'Feedback #1 on fluid SPE1_Oil (version ID 101) waits on the reviewer' in text
    assert 'Request #1: fluid asks data (missing_data): PVT' in text
    assert 'data is ready to start' in text and 'fluid is ready to start' in text
    click(w, 'Request #1')
    assert w.tabs.currentWidget() is w.request_page and w.requests.selectedItems()[0].row() == 0 \
        and w.requests.item(w.requests.currentRow(), 0).text() == '1'
    click(w, 'fluid SPE1_Oil v2')
    assert w.tabs.currentWidget() is w.reviews_page
    assert w.selected_pending_review()['core_id'] == 102
    click(w, 'Initial state of deck #10')
    assert w.selected_pending_review()['review'] == 'Initial state' and w.selected_pending_review()['core_id'] == 10
    click(w, 'Feedback #1')
    assert w.review_thread_id == 1 and 'Modeler replied' in w.review_thread.toPlainText()
    click(w, 'fluid is ready')
    assert w.tabs.currentWidget() is w.workflow_page and w.selected_workflow_task()['task'] == 'fluid'


def test_failed_and_completed_studies(studio):
    connect(studio)
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE study_tasks SET status='failed', note='Validator: Bo below 1' WHERE study_id=1 AND task='fluid'")
    w.refresh()
    assert 'fluid failed: Validator: Bo below 1' in listed(w)
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE study_tasks SET status='done', note=NULL WHERE study_id=1")
        con.execute("UPDATE studies SET status='complete' WHERE id=1")
        con.execute("DELETE FROM study_requests")
        con.execute("UPDATE review_feedback SET status='addressed'")
        con.execute("UPDATE fluid_model_versions SET status='approved'")
        con.executemany("INSERT INTO init_reviews(deck_id, decision) VALUES (?, 'accepted')", [(9,), (10,)])
    w.refresh()
    n = len(w.current['tasks'])
    assert w.overview_progress.text() == f'SPE1 · complete · {n} of {n} applicable tasks done'
    assert listed(w) == ['Nothing needs your attention now.', 'The study is complete.']


def test_a_locked_board_goes_stale_and_recovers(qtbot, studio):
    connect(studio)
    w = studio.w
    before = listed(w)
    lock = sqlite3.connect(studio.ws.database, timeout=0)
    lock.execute('BEGIN EXCLUSIVE')
    try:
        w.refresh()
        assert w.overview_fresh.text().startswith('STALE since')
        assert 'Last successful refresh' in w.overview_definition.text()
        assert not w.overview_list.isEnabled() and listed(w) == before        # the last board, shown as such
        tab = w.tabs.currentWidget()
        click(w, 'Request #1')
        assert w.tabs.currentWidget() is tab                                   # links are off while stale
    finally:
        lock.rollback()
        lock.close()
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE study_tasks SET status='done' WHERE study_id=1 AND task='data'")
    w.refresh()
    assert w.overview_list.isEnabled() and w.overview_fresh.text().startswith('Refreshed')
    done = sum(t['status'] == 'done' for t in w.current['tasks'])
    table_done = sum(w.workflow.item(r, 1).text() == 'done' for r in range(w.workflow.rowCount()))
    assert done == table_done and f'{done} of' in w.overview_progress.text()   # counter and board agree


def test_switching_study_shows_the_new_studys_overview(studio):
    connect(studio)
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO studies VALUES(2,'SPE9','active',?,'Test','{}')", (str(studio.ws.file_store),))
    w.reload()
    w.selector.setCurrentIndex(w.selector.findData(2))
    w.refresh()
    assert w.overview_progress.text().startswith('SPE9 · active') and w.overview_study == 2
    assert not any('Request #1' in t for t in listed(w))


def test_every_count_in_studio_leaves_out_a_skipped_match(studio):
    connect(studio)
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO study_tasks VALUES (20,1,'match','done','run',NULL,'{\"skipped\": \"no history\"}')")
    w.refresh()
    p = ov.progress(w.current)
    assert p.applicable == len(w.current['tasks']) - 1
    shown = f'{p.done} of {p.applicable} applicable tasks done'
    assert shown in w.overview_progress.text() and shown in w.summary.text()
    assert w._nav_items[(0, None)].text(0) == f'Workflow ({p.done}/{p.applicable})'
    assert property_value(w, 'Tasks done') == f'{p.done} of {p.applicable} applicable'
    assert 'less match (skipped: no history)' in w.overview_definition.text()


# ---------------------------------------------------------------- after Codex's review of #66

def test_a_reopened_complete_study_shows_its_work_and_counts_its_started_optional_task():
    """Core can reopen work after marking a study complete; forecast was started before the reopen."""
    board = snap({'data': 'done', 'fluid': 'done', 'geo': 'done', 'res': 'done', 'well': 'done', 'deck': 'ready',
                  'forecast': 'waiting'}, status='complete', notes={'run': 'waits for deck again (reopened)'})
    assert not ov.is_complete(board)
    p = ov.progress(board)
    assert (p.done, p.applicable) == (5, 10) and not p.excluded
    lines = texts(ov.next_steps(board))
    assert 'deck is ready to start' in lines and 'run waits for deck (ready)' in lines


def test_reservoir_comments_come_from_the_reviews_data():
    board = snap({'data': 'done'}, open_feedback=[],
                 pending_reviews={'feedback': [
                     {'id': 9, 'model_kind': 'res', 'model_name': 'SPE1_Res', 'version_id': 105, 'status': 'open',
                      'waiting_on': 'Reviewer'},
                     {'id': 8, 'model_kind': 'res', 'model_name': 'SPE1_Res', 'version_id': 105, 'status': 'open',
                      'waiting_on': 'Modeler'},
                     {'id': 7, 'model_kind': 'res', 'model_name': 'SPE1_Res', 'version_id': 105,
                      'status': 'addressed', 'waiting_on': None}]})
    lines = [(l.text, l.target) for l in ov.attention(board) if not l.heading]
    assert lines == [('Feedback #9 on res SPE1_Res (version ID 105) waits on the reviewer', ('feedback', 9)),
                     ('Feedback #8 on res SPE1_Res (version ID 105) waits on the modeler', ('feedback', 8))]


def test_a_blocked_task_names_the_requests_still_open():
    board = snap({'well': 'blocked'}, notes={'well': 'waiting for request 1 (data)'},
                 requests=[{'id': 2, 'from_task': 'well', 'to_task': 'data', 'kind': 'missing_data',
                            'message': 'Survey', 'status': 'open'}])
    assert 'well is blocked: waiting for request #2 (data)' in texts(ov.attention(board))


def test_the_sample_command_quotes_its_paths():
    import shlex
    cmd = next(l.target[1] for l in ov.empty_workspace('/tmp/Example Study', '/tmp/Example Study/arsnt.toml')
               if l.target)
    assert shlex.split(cmd)[:2] == ['cd', '/tmp/Example Study'] and '/tmp/Example Study/arsnt.toml' in shlex.split(cmd)


def test_a_review_link_whose_target_is_gone_leaves_nothing_selected(qtbot, studio):
    connect(studio)
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) VALUES (104,1,4,'qc_ready',NULL)")
    w.refresh()
    click(w, 'fluid SPE1_Oil v4')                         # select v4 through its link
    assert w.selected_pending_review()['core_id'] == 104
    w.tabs.setCurrentWidget(w.workflow_page)
    with sqlite3.connect(studio.ws.database) as con:      # another reviewer approves v2 meanwhile
        con.execute("UPDATE fluid_model_versions SET status='approved' WHERE id=102")
    click(w, 'fluid SPE1_Oil v2')
    assert w.selected_pending_review() is None             # not v4
    assert 'no longer waiting for review' in w.statusBar().currentMessage()


def test_a_feedback_link_never_carries_a_draft_to_another_thread(qtbot, studio):
    connect(studio)
    w = studio.w
    click(w, 'Feedback #1')
    w.reply_input.setText('Draft for #1')
    w.tabs.setCurrentWidget(w.workflow_page)
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO review_messages VALUES (5,6,'modeler','fixture modeler','Asked','message','x')")
    w.refresh()
    click(w, 'Feedback #6')
    assert w.review_thread_id == 6 and w.reply_input.text() == ''


def test_an_unreadable_empty_workspace_stays_stale(qtbot, studio, monkeypatch):
    with sqlite3.connect(studio.ws.database) as con:
        con.execute('DELETE FROM studies')
    studio.w.connect_config(str(studio.ws.config))
    w = studio.w
    def fail():
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr(w.reader, 'list_studies', fail)
    w.reload()
    w.refresh()                                            # the timer's next tick
    assert w.overview_fresh.text().startswith('STALE') and not w.overview_list.isEnabled()


@pytest.mark.parametrize(('kind', 'name'), [
    ('fluid', 'fluid'), ('geo', 'geological'), ('res', 'reservoir'), ('well', 'well'),
])
def test_direct_review_uses_engineering_name_and_exact_revision(kind, name):
    model = {'kind': kind, 'model_name': 'Example', 'version': 2, 'version_id': 42}
    board = snap({}, pending_reviews={'models': [model]})
    action = ov.direct_model_review(board)
    assert action.text == f'Review {name} model: Example v2 (version ID 42)'
    assert action.target == ('review', 'Model QC', kind, 42)
    assert ov.direct_model_review(snap({})) is None
    board['pending_reviews']['models'].append({**model, 'version': 3, 'version_id': 43})
    assert ov.direct_model_review(board) is None


def test_direct_review_opens_same_revision_as_two_step_route(studio, monkeypatch):
    connect(studio)
    w = studio.w
    opened = []
    monkeypatch.setattr(w.reader, 'review_workbench_command', lambda *args, **kwargs: ('arsnt', []))
    monkeypatch.setattr(w.workbench_page, 'open_model_workbench',
                        lambda program, args, cwd, kind, version_id, label: opened.append((kind, version_id)))
    # Existing route: overview link, then the review queue's Open QC button.
    click(w, 'fluid SPE1_Oil v2')
    w.open_workbench_btn.click()
    assert opened == [('fluid', 102)]
    w.tabs.setCurrentWidget(w.workflow_page)
    assert w.overview_review_btn.isVisible() and w.overview_review_btn.isEnabled()
    assert 'SPE1_Oil v2 (version ID 102)' in w.overview_review_btn.text()
    # New route: a single button, no intermediary queue visit and no decision.
    w.overview_review_btn.click()
    assert w.tabs.currentWidget() is w.workbench_page
    assert w.workbench_page.selected_model_version()['version_id'] == 102
    assert opened == [('fluid', 102), ('fluid', 102)]
    with sqlite3.connect(studio.ws.database) as con:
        assert con.execute('SELECT status FROM fluid_model_versions WHERE id=102').fetchone()[0] == 'qc_ready'


def test_direct_review_does_not_redirect_to_replacement(studio, monkeypatch):
    connect(studio)
    w = studio.w
    opened = []
    monkeypatch.setattr(w, 'launch_embedded_workbench', lambda *args: opened.append(args))
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE fluid_model_versions SET status='approved' WHERE id=102")
        con.execute("INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) "
                    "VALUES (104,1,4,'qc_ready',NULL)")
    w.overview_review_btn.click()
    assert not opened
    assert 'changed' in w.statusBar().currentMessage()
    assert 'version ID 104' in w.overview_review_btn.text()


def test_direct_review_disabled_when_ambiguous_busy_or_stale(studio, monkeypatch):
    connect(studio)
    w = studio.w
    assert w.overview_review_btn.isEnabled()
    opened = []
    monkeypatch.setattr(w, 'launch_embedded_workbench', lambda *args: opened.append(args))
    w.process = object()
    w.set_actions(True)
    assert not w.overview_review_btn.isEnabled()
    w.open_overview_review()
    assert not opened
    w.process = None
    w.mark_stale('test')
    assert not w.overview_review_btn.isEnabled()
    w.open_overview_review()
    assert not opened
    w.refresh()
    assert w.overview_review_btn.isEnabled()
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) "
                    "VALUES (104,1,4,'qc_ready',NULL)")
    w.refresh()
    assert not w.overview_review_btn.isVisible()
    assert any('version ID 102' in line for line in listed(w))
    assert any('version ID 104' in line for line in listed(w))
    w.open_overview_review()
    assert not opened


def test_engineering_dashboard_shows_recorded_revisions_without_inferring_baseline():
    approved = {'kind': 'res', 'model_name': 'Rock', 'version': 1, 'version_id': 7,
                'status': 'approved', 'has_qc_report': 1}
    pending = {**approved, 'version': 2, 'version_id': 8, 'status': 'qc_ready', 'has_qc_report': 0}
    draft = {**approved, 'version': 3, 'version_id': 9, 'status': 'draft', 'has_qc_report': None}
    board = snap({}, model_versions=[draft, pending, approved], pending_reviews={'models': [pending]})
    rows = ov.engineering_model_reviews(board)
    assert [r.component for r in rows] == ['Geological', 'Fluid', 'Rock', 'Rock', 'Rock', 'Well']
    assert [r.state for r in rows] == ['Not recorded', 'Not recorded', 'draft', 'qc_ready', 'approved', 'Not recorded']
    assert [r.report for r in rows[2:5]] == ['Unknown', 'Not recorded', 'Recorded']
    assert rows[3].action.target == ('review', 'Model QC', 'res', 8)
    assert all(r.action is None for i, r in enumerate(rows) if i != 3)
    assert all(r.state == 'Unknown' for r in ov.engineering_model_reviews(snap({})))


def dashboard_button(w, version):
    table = w.overview_models
    row = next(i for i in range(table.rowCount()) if f'(ID {version})' in table.item(i, 1).text())
    return table.cellWidget(row, 4)


def test_dashboard_shows_all_linked_versions_and_multiple_explicit_actions(studio, monkeypatch):
    connect(studio)
    studio.w.tabs.setCurrentWidget(studio.w.workflow_page)     # a study opens on Readiness (#284)
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) "
                    "VALUES (104,1,4,'qc_ready',NULL)")
    w.refresh()
    assert w.overview_models_panel.isVisible()
    table = w.overview_models
    revisions = [table.item(i, 1).text() for i in range(table.rowCount())]
    assert any('ID 101' in r for r in revisions) and any('ID 103' in r for r in revisions)
    assert not any('OTHER_Oil' in r for r in revisions)
    assert not w.overview_review_btn.isVisible()
    unchanged = dashboard_button(w, 104)
    w.refresh()
    assert dashboard_button(w, 104) is unchanged  # periodic refresh keeps the click target
    assert dashboard_button(w, 101) is None
    assert dashboard_button(w, 103) is None
    opened = []
    monkeypatch.setattr(w.reader, 'review_workbench_command', lambda *args, **kwargs: ('arsnt', []))
    monkeypatch.setattr(w.workbench_page, 'open_model_workbench',
                        lambda program, args, cwd, kind, version_id, label: opened.append((kind, version_id)))
    dashboard_button(w, 104).click()
    assert opened == [('fluid', 104)]
    assert w.workbench_page.selected_model_version()['version_id'] == 104
    w.tabs.setCurrentWidget(w.workflow_page)
    dashboard_button(w, 102).click()
    assert opened == [('fluid', 104), ('fluid', 102)]
    with sqlite3.connect(studio.ws.database) as con:
        assert con.execute('SELECT status FROM fluid_model_versions WHERE id=104').fetchone()[0] == 'qc_ready'


def test_dashboard_does_not_redirect_changed_revision_and_disables_when_stale_or_busy(studio, monkeypatch):
    connect(studio)
    studio.w.tabs.setCurrentWidget(studio.w.workflow_page)     # a study opens on Readiness (#284)
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) "
                    "VALUES (104,1,4,'qc_ready',NULL)")
    w.refresh()
    opened = []
    monkeypatch.setattr(w, 'launch_embedded_workbench', lambda *args: opened.append(args))
    w.process = object()
    w.set_actions(True)
    assert not dashboard_button(w, 104).isEnabled()
    w.process = None
    w.mark_stale('test stale')
    assert not dashboard_button(w, 104).isEnabled()
    w.refresh()
    assert dashboard_button(w, 104).isEnabled()
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE fluid_model_versions SET status='approved' WHERE id=104")
    dashboard_button(w, 104).click()
    assert not opened
    assert 'changed' in w.statusBar().currentMessage()
    assert w.overview_review_btn.isVisible()


def test_engineering_overview_scrolls_in_a_small_window(qtbot, studio):
    connect(studio)
    w = studio.w
    w.tabs.setCurrentWidget(w.workflow_page)
    w.resize(960, 700)
    qtbot.wait(50)
    assert w.minimumSizeHint().height() <= 700
    scroll = w.overview_scroll
    # Simulate a constrained overview viewport independent of host monitor/fonts.
    scroll.setFixedHeight(140)
    qtbot.wait(50)
    assert scroll.verticalScrollBar().maximum() > 0
    scroll.ensureWidgetVisible(w.overview_list)
    assert scroll.verticalScrollBar().value() > 0
    scroll.ensureWidgetVisible(w.overview_review_btn, 0, 0)
    qtbot.wait(50)
    assert scroll.viewport().rect().contains(w.overview_review_btn.mapTo(scroll.viewport(), w.overview_review_btn.rect().center()))
    assert w.overview_review_btn.isEnabled()


def test_readiness_check_is_optional_async_and_discarded_on_change(qtbot, studio, monkeypatch):
    import threading
    from arsnt_studio.backend import StudyReader
    from test_readiness import payload

    connect(studio)
    w = studio.w
    release = threading.Event()
    started = threading.Event()
    def read(reader, target):
        started.set()
        assert release.wait(10)
        return payload(target)
    monkeypatch.setattr(StudyReader, 'read_review_readiness', read)
    table = w.overview_models
    row = next(i for i in range(table.rowCount()) if '(ID 102)' in table.item(i, 1).text())
    check = table.cellWidget(row, 5)
    try:
        check.click()
        qtbot.waitUntil(started.is_set)
        assert w.readiness_loading and w.overview_review_btn.isEnabled()
        assert not check.isEnabled()
        assert 'reading Core' in w.readiness_label.text()
    finally:
        release.set()
    qtbot.waitUntil(lambda: not w.readiness_loading, timeout=20000)
    assert check.isEnabled()
    assert 'Existing Core review guards: Passed' in w.readiness_label.text()
    assert 'Engineering acceptance: not evaluated' in w.readiness_label.text()
    assert 'does not authorize acceptance' in w.readiness_label.text()
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE fluid_model_versions SET qc_ready_at='changed' WHERE id=102")
    w.refresh()
    assert not w.readiness_label.isVisible()
    assert w.readiness_request is None


def test_readiness_inflight_result_cannot_reappear_after_stale_board(qtbot, studio, monkeypatch):
    import threading
    from arsnt_studio.backend import StudyReader
    from test_readiness import payload

    connect(studio)
    w = studio.w
    release, started, finished = threading.Event(), threading.Event(), threading.Event()
    def read(reader, target):
        started.set()
        try:
            assert release.wait(10)
            return payload(target)
        finally:
            finished.set()
    monkeypatch.setattr(StudyReader, 'read_review_readiness', read)
    table = w.overview_models
    row = next(i for i in range(table.rowCount()) if '(ID 102)' in table.item(i, 1).text())
    try:
        table.cellWidget(row, 5).click()
        qtbot.waitUntil(started.is_set)
        w.mark_stale('test stale')
        assert w.readiness_request is None and not w.readiness_label.isVisible()
    finally:
        release.set()
    qtbot.waitUntil(finished.is_set)
    qtbot.wait(50)
    assert w.readiness_request is None and not w.readiness_label.isVisible()
    assert not table.isEnabled()
