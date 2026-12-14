"""The workflow graph (#29): drawn from the dependencies Core recorded, states in text and icon, a selected task's
prerequisites, blockers and links, keyboard and list navigation, and selection and viewport kept across refreshes."""
import json
import sqlite3

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from arsnt_studio import graph as gm
from arsnt_studio.app import Studio

CHAIN = {'data': '', 'fluid': 'data', 'geo': 'data', 'res': 'geo', 'well': 'data', 'deck': 'fluid,geo,res,well',
         'run': 'deck', 'view': 'run', 'match': 'run', 'forecast': 'run'}


def board(states=None, deps=None, *, results=None, **extra):
    deps = CHAIN if deps is None else deps
    tasks = [{'task': t, 'status': (states or {}).get(t, 'waiting'), 'depends_on': d, 'note': None,
              'result_json': json.dumps((results or {})[t]) if t in (results or {}) else None}
             for t, d in deps.items()]
    return {'study': {'id': 1, 'name': 'SPE1', 'status': 'active'}, 'tasks': tasks, 'requests': [],
            'pending_reviews': {}, **extra}


def where(g):
    return {name: (n.column, n.row) for name, n in g.nodes.items()}


# ---------------------------------------------------------------- the model

def test_fork_and_join_come_from_the_recorded_dependencies():
    g = gm.build(board())
    assert where(g) == {'data': (0, 0), 'fluid': (1, 0), 'geo': (1, 1), 'well': (1, 2), 'res': (2, 0),
                        'deck': (3, 0), 'run': (4, 0), 'view': (5, 0), 'match': (5, 1), 'forecast': (5, 2)}
    assert {('fluid', 'deck'), ('geo', 'deck'), ('res', 'deck'), ('well', 'deck'), ('data', 'fluid')} <= set(g.edges)
    assert not g.cycle and not g.missing


def test_the_task_order_does_not_decide_dependencies():
    """A study whose recorded dependencies differ from the usual chain is drawn as recorded."""
    g = gm.build(board(deps={'data': '', 'well': '', 'deck': 'well', 'fluid': 'deck'}))
    assert where(g) == {'data': (0, 0), 'well': (0, 1), 'deck': (1, 0), 'fluid': (2, 0)}
    assert ('data', 'fluid') not in g.edges


def test_states_have_icon_and_words_and_unknown_stays_explicit():
    snap = board({'data': 'done', 'fluid': 'in_progress', 'geo': 'failed', 'well': 'blocked', 'res': 'paused',
                  'match': 'done', 'deck': 'ready'}, results={'match': {'skipped': 'no history'}},
                 pending_reviews={'models': [{'kind': 'fluid', 'model_name': 'SPE1_Oil', 'version': 2,
                                              'version_id': 102}],
                                  'decks': [{'id': 7, 'name': 'SPE1'}]})
    g = gm.build(snap)
    got = {n: (g.nodes[n].icon, g.nodes[n].label) for n in ('data', 'fluid', 'geo', 'well', 'res', 'match', 'deck',
                                                             'run')}
    assert got == {'data': ('✓', 'complete'), 'fluid': ('▶', 'running · ◆ review waiting'), 'geo': ('✕', 'failed'),
                   'well': ('■', 'blocked'), 'res': ('?', 'unknown state: paused'), 'match': ('⤼', 'skipped'),
                   'deck': ('○', 'ready · ◆ review waiting'), 'run': ('…', 'waiting')}


def test_missing_dependencies_and_cycles_are_explicit():
    g = gm.build(board(deps={'data': '', 'fluid': 'data,pvt', 'deck': 'run', 'run': 'deck'}))
    assert g.missing == ['pvt'] and g.nodes['pvt'].label == 'not recorded'
    assert g.cycle == ['deck', 'run'] and all(g.nodes[n].in_cycle for n in g.cycle)
    assert 'in a dependency cycle' in g.nodes['run'].summary
    text = [l.text for l in gm.details(board(deps={'data': '', 'fluid': 'data,pvt', 'deck': 'run', 'run': 'deck'}),
                                       g, 'run')]
    assert any('is in a dependency cycle (deck, run)' in t for t in text)
    assert 'fluid depends on pvt, which this study has not recorded' in gm.details(board(), g, 'pvt')[1].text
    assert 'pvt is not recorded in this study' in [l.text for l in gm.details(board(), g, 'fluid')]


def test_details_name_prerequisites_blockers_and_links():
    snap = board({'data': 'done', 'fluid': 'in_progress', 'geo': 'done', 'res': 'done', 'well': 'blocked'},
                 requests=[{'id': 3, 'from_task': 'well', 'to_task': 'data', 'kind': 'missing_data',
                            'message': 'Survey', 'status': 'open'}],
                 pending_reviews={'models': [{'kind': 'fluid', 'model_name': 'SPE1_Oil', 'version': 2,
                                              'version_id': 102}],
                                  'feedback': [{'id': 4, 'model_kind': 'fluid', 'model_name': 'SPE1_Oil',
                                                'status': 'open', 'waiting_on': 'Reviewer'}]})
    g = gm.build(snap)
    deck = [(l.text, l.target) for l in gm.details(snap, g, 'deck')]
    assert ('fluid — ▶ running · ◆ review waiting', ('task', 'fluid')) in deck
    assert ('well is blocked', ('task', 'well')) in deck and ('res — ✓ complete', ('task', 'res')) in deck
    fluid = [(l.text, l.target) for l in gm.details(snap, g, 'fluid')]
    assert ('Review fluid SPE1_Oil v2 (version ID 102)', ('review', 'Model QC', 'fluid', 102)) in fluid
    assert ('Feedback #4 on fluid SPE1_Oil (waits on reviewer)', ('feedback', 4)) in fluid
    well = [(l.text, l.target) for l in gm.details(snap, g, 'well')]
    assert ('Its request #3 to data (missing_data): Survey', ('request', 3)) in well


# ---------------------------------------------------------------- after Codex's review of #67

def test_blockers_follow_cores_rules():
    """fluid asked data for a survey: Core reopened data and blocked fluid. Resolved, Core makes fluid ready while
    data is still ready; data can't complete while the request to it is open."""
    request = {'id': 5, 'from_task': 'fluid', 'to_task': 'data', 'kind': 'missing_data', 'message': 'Survey',
               'status': 'open'}
    open_board = board({'data': 'ready', 'fluid': 'blocked'}, requests=[request])
    g = gm.build(open_board)
    data = [(l.text, l.target) for l in gm.details(open_board, g, 'data')]
    assert ('Request #5 from fluid (missing_data) must be resolved before data can complete: Survey',
            ('request', 5)) in data
    fluid = [l.text for l in gm.details(open_board, g, 'fluid')]
    assert 'Its request #5 to data (missing_data): Survey' in fluid and 'data is ready' not in fluid
    resolved = board({'data': 'ready', 'fluid': 'ready'})
    g = gm.build(resolved)
    blockers = [l.text for l in gm.details(resolved, g, 'fluid')]
    assert 'data is ready' not in blockers and 'None recorded.' in blockers       # Core lets fluid start
    waiting = board({'data': 'ready'})                       # fluid waiting: its prerequisite isn't done
    assert 'data is ready' in [l.text for l in gm.details(waiting, gm.build(waiting), 'fluid')]


def test_a_review_mark_never_hides_the_recorded_state():
    snap = board({'data': 'done', 'fluid': 'blocked'},
                 pending_reviews={'models': [{'kind': 'fluid', 'model_name': 'SPE1_Oil', 'version': 1,
                                              'version_id': 101}]})
    node = gm.build(snap).nodes['fluid']
    assert node.state == 'blocked' and node.review_waiting and node.label == 'blocked · ◆ review waiting'


def test_tasks_after_a_cycle_are_not_in_it():
    deps = {'data': '', 'deck': 'data,run', 'run': 'deck', 'match': 'run'}
    g = gm.build(board(deps=deps))
    assert g.cycle == ['deck', 'run'] and not g.nodes['match'].in_cycle and not g.nodes['data'].in_cycle
    assert g.nodes['match'].column > g.nodes['run'].column              # drawn after the cycle
    text = [l.text for l in gm.details(board(deps=deps), g, 'match')]
    assert 'run is waiting (in a cycle)' in text and not any('match is in a dependency cycle' in t for t in text)
    assert gm.build(board(deps={'data': 'data'})).cycle == ['data']      # a task depending on itself


def test_the_artifact_link_names_the_exact_record_or_none():
    snap = board({'data': 'done', 'run': 'done', 'deck': 'done', 'fluid': 'done', 'match': 'done'},
                 results={'run': {'run_id': 4}, 'deck': {'deck_id': 7}, 'fluid': {'version_id': 101},
                          'match': {'skipped': 'no history'}})
    g = gm.build(snap)
    target = lambda name: [l.target for l in gm.details(snap, g, name) if l.target and l.target[0] == 'artifact']
    assert target('run') == [('artifact', 'Run folder', 'Run #4 ', '')]
    assert target('deck') == [('artifact', 'Deck', 'Deck #7 ', '')]
    assert target('fluid') == [('artifact', 'Model QC', 'fluid ', '(ID 101,')]
    assert target('match') == [] and target('data') == []


# ---------------------------------------------------------------- in Studio

@pytest.fixture
def studio(qtbot, collaboration_workspace, monkeypatch):
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a: None)
    with sqlite3.connect(collaboration_workspace.database) as con:
        folder = collaboration_workspace.file_store / 'studies' / 'SPE9'
        folder.mkdir(parents=True)
        con.execute("INSERT INTO studies VALUES(2,'SPE9','active',?,'Test','{}')", (str(folder),))
        con.execute("INSERT INTO study_tasks VALUES (30,2,'data','done','',NULL,NULL),"
                    "(31,2,'geo','in_progress','data',NULL,NULL)")
    w = Studio(None)
    qtbot.addWidget(w)
    w.timer.stop()
    w.resize(1400, 900)
    w.connect_config(str(collaboration_workspace.config))
    w.show()
    w.selector.setCurrentIndex(w.selector.findData(1))
    w.refresh()
    w.tabs.setCurrentWidget(w.graph_page)
    return type('S', (), {'w': w, 'ws': collaboration_workspace, 'page': w.graph_page})


def test_the_page_draws_the_board_and_the_list_matches(studio):
    page = studio.page
    names = {t['task'] for t in studio.w.current['tasks']}
    assert set(page._items) == names
    assert [page.node_list.item(i).data(Qt.UserRole) for i in range(page.node_list.count())][0] == 'data'
    assert page.node_list.accessibleName() and page.view.accessibleName()


def test_keyboard_moves_and_enter_opens_the_task(qtbot, studio):
    page, w = studio.page, studio.w
    page.view.setFocus()
    qtbot.keyClick(page.view, Qt.Key_Right)                # nothing selected: the first task
    assert page.selected() == 'data'
    qtbot.keyClick(page.view, Qt.Key_Right)
    assert page.selected() == 'fluid'                       # data's dependant
    assert page.node_list.currentItem().data(Qt.UserRole) == 'fluid'      # the list follows
    qtbot.keyClick(page.view, Qt.Key_Left)
    assert page.selected() == 'data'
    qtbot.keyClick(page.view, Qt.Key_Return)
    assert w.tabs.currentWidget() is w.workflow_page and w.selected_workflow_task()['task'] == 'data'


def test_zoom_and_fit(qtbot, studio):
    view = studio.page.view
    view.setFocus()
    before = view.transform().m11()
    for _ in range(14):
        qtbot.keyClick(view, Qt.Key_Plus)
    assert view.transform().m11() > before * 6
    shown = lambda: view.mapToScene(view.viewport().rect()).boundingRect()
    assert not shown().contains(view.scene().itemsBoundingRect())         # zoomed in: not all of it
    qtbot.keyClick(view, Qt.Key_0)
    assert shown().contains(view.scene().itemsBoundingRect())             # fit: every task in view
    qtbot.keyClick(view, Qt.Key_Minus)
    assert view.transform().m11() < before * 6


def test_selecting_in_the_list_shows_details_and_links_open_their_target(qtbot, studio):
    page, w = studio.page, studio.w
    row = next(i for i in range(page.node_list.count()) if page.node_list.item(i).data(Qt.UserRole) == 'fluid')
    page.node_list.setCurrentRow(row)
    assert page.selected() == 'fluid' and page._items['fluid'].isSelected()
    texts = [page.details.item(i).text().strip() for i in range(page.details.count())]
    assert texts[0].startswith('fluid —') and 'Prerequisites' in texts and 'Blockers' in texts
    item = next(page.details.item(i) for i in range(page.details.count())
                if page.details.item(i).text().strip().startswith('Review fluid SPE1_Oil v2'))
    page.details.itemClicked.emit(item)
    assert w.tabs.currentWidget() is w.reviews_page and w.selected_pending_review()['core_id'] == 102


def test_refresh_keeps_selection_and_viewport(qtbot, studio):
    page, w = studio.page, studio.w
    page.select('deck')
    page.view.zoom(1.6)
    page.view.centerOn(page._items['deck'])
    scale = page.view.transform().m11()
    center = page.view.mapToScene(page.view.viewport().rect().center())
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE study_tasks SET status='done' WHERE study_id=1 AND task='data'")
    w.refresh()
    assert page.selected() == 'deck' and page._items['deck'].isSelected()
    assert page.view.transform().m11() == scale
    after = page.view.mapToScene(page.view.viewport().rect().center())
    assert abs(after.x() - center.x()) < 2 and abs(after.y() - center.y()) < 2
    assert page.graph.nodes['data'].label == 'complete'


def test_a_locked_board_keeps_the_picture_with_links_off(qtbot, studio):
    page, w = studio.page, studio.w
    page.select('fluid')
    lock = sqlite3.connect(studio.ws.database, timeout=0)
    lock.execute('BEGIN EXCLUSIVE')
    try:
        w.refresh()
        assert page.stale and not page.details.isEnabled() and page.status.text().startswith('STALE')
        item = next(page.details.item(i) for i in range(page.details.count())
                    if page.details.item(i).text().strip().startswith('Review fluid'))
        tab = w.tabs.currentWidget()
        page.details.itemClicked.emit(item)
        assert w.tabs.currentWidget() is tab                 # nothing opened
    finally:
        lock.rollback()
        lock.close()
    w.refresh()
    assert not page.stale and page.details.isEnabled() and page.selected() == 'fluid'


def test_switching_spe1_to_spe9_keeps_nothing_of_spe1(qtbot, studio):
    page, w = studio.page, studio.w
    page.select('fluid')
    target = next(page.details.item(i).data(Qt.UserRole) for i in range(page.details.count())
                  if page.details.item(i).text().strip().startswith('Review fluid'))
    w.selector.setCurrentIndex(w.selector.findData(2))
    w.refresh()
    assert page.study_id == 2 and set(page._items) == {'data', 'geo'} and page.selected() is None
    targets = [page.details.item(i).data(Qt.UserRole) for i in range(page.details.count())]
    assert target not in targets                             # no SPE1 link left on the page
    w.tabs.setCurrentWidget(w.graph_page)
    page._open(target)                                       # an SPE1 link through the page's handler
    assert w.selected_pending_review() is None               # SPE9 has no such review: nothing selected


def test_a_finished_task_has_no_blockers_but_shows_a_waiting_review():
    """SPE9 as recorded: fluid done, data reopened, and fluid v2 waiting for its review."""
    snap = board({'data': 'ready', 'fluid': 'done'},
                 pending_reviews={'models': [{'kind': 'fluid', 'model_name': 'SPE9_Oil', 'version': 2,
                                              'version_id': 3}]})
    g = gm.build(snap)
    assert g.nodes['fluid'].state == 'complete' and g.nodes['fluid'].label == 'complete · ◆ review waiting'
    text = [l.text for l in gm.details(snap, g, 'fluid')]
    assert 'data — ○ ready' in text                                      # still listed as a prerequisite
    assert 'data is ready' not in text and 'None: it is complete · ◆ review waiting.' in text
    assert 'Review fluid SPE9_Oil v2 (version ID 3)' in text


def test_no_edge_runs_behind_a_task_it_does_not_join(studio):
    """fluid -> deck skips res's column: it must go around res, or it reads as fluid -> res -> deck."""
    page = studio.page
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("DELETE FROM study_tasks WHERE study_id=1")
        con.executemany("INSERT INTO study_tasks(study_id, task, status, depends_on) VALUES (1,?,?,?)",
                        [(t, 'waiting', d) for t, d in CHAIN.items()])
    studio.w.refresh()
    assert ('fluid', 'deck') in page.edge_paths
    from PySide6.QtGui import QPainterPathStroker
    stroker = QPainterPathStroker()
    stroker.setWidth(1.4)                                   # the line as drawn, not the area it would enclose
    for (d, t), centre in page.edge_paths.items():
        path = stroker.createStroke(centre)
        for name, item in page._items.items():
            if name in (d, t):
                continue
            box = item.sceneBoundingRect().adjusted(2, 2, -2, -2)
            assert not path.intersects(box), f'{d} -> {t} runs behind {name}'


def test_unrelated_edges_never_share_a_lane(qtbot):
    """Independent roots data and well; run after fluid and data; deck after fluid and well: well -> deck and
    data -> run both cross fluid's column, and must not run together there."""
    deps = {'data': '', 'well': '', 'fluid': 'data', 'deck': 'fluid,well', 'run': 'fluid,data'}
    from arsnt_studio.graph_view import WorkflowGraphPage
    page = WorkflowGraphPage(lambda target: None, lambda: 'light')
    qtbot.addWidget(page)
    page.set_board(board(deps=deps))
    assert page.edge_lanes[('well', 'deck')] and page.edge_lanes[('data', 'run')]     # both cross fluid's column
    crossing = [lanes for (d, t), lanes in page.edge_lanes.items() if lanes]
    seen = [lane for lanes in crossing for lane in lanes]
    assert len(seen) == len(set(seen)), page.edge_lanes


def test_a_cycles_edges_never_run_behind_a_task(studio):
    from PySide6.QtGui import QPainterPathStroker
    page = studio.page
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("DELETE FROM study_tasks WHERE study_id=1")
        con.executemany("INSERT INTO study_tasks(study_id, task, status, depends_on) VALUES (1,?,?,?)",
                        [('data', 'done', ''), ('fluid', 'waiting', 'data'), ('geo', 'waiting', 'data'),
                         ('deck', 'waiting', 'fluid,geo,run'), ('run', 'waiting', 'deck'),
                         ('view', 'waiting', 'run')])
    studio.w.refresh()
    assert page.graph.cycle == ['deck', 'run']
    stroker = QPainterPathStroker()
    stroker.setWidth(1.4)
    for (d, t), centre in page.edge_paths.items():
        path = stroker.createStroke(centre)
        for name, item in page._items.items():
            if name not in (d, t):
                assert not path.intersects(item.sceneBoundingRect().adjusted(2, 2, -2, -2)), f'{d}->{t} via {name}'


def test_enter_on_a_missing_task_opens_nothing(qtbot, studio):
    page, w = studio.page, studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE study_tasks SET depends_on='data,pvt' WHERE study_id=1 AND task='fluid'")
    w.refresh()
    w.tabs.setCurrentWidget(w.workflow_page)
    w.workflow.selectRow(0)
    w.tabs.setCurrentWidget(w.graph_page)
    page.select('pvt')
    page.view.setFocus()
    qtbot.keyClick(page.view, Qt.Key_Return)
    assert w.tabs.currentWidget() is w.graph_page            # nothing opened
    w.open_target(('task', 'pvt'), page.study_id)            # and a link to it would leave nothing selected
    assert w.selected_workflow_task() is None


def test_detail_links_open_with_the_keyboard(qtbot, studio):
    page, w = studio.page, studio.w
    page.select('fluid')
    row = next(i for i in range(page.details.count())
               if page.details.item(i).text().strip().startswith('Review fluid SPE1_Oil v2'))
    page.details.setFocus()
    page.details.setCurrentRow(row)
    qtbot.keyClick(page.details, Qt.Key_Return)
    assert w.tabs.currentWidget() is w.reviews_page and w.selected_pending_review()['core_id'] == 102


def test_the_overview_opens_with_the_keyboard_too(qtbot, studio):
    w = studio.w
    w.tabs.setCurrentWidget(w.workflow_page)
    row = next(i for i in range(w.overview_list.count())
               if w.overview_list.item(i).text().strip().startswith('Request #1'))
    w.overview_list.setFocus()
    w.overview_list.setCurrentRow(row)
    qtbot.keyClick(w.overview_list, Qt.Key_Return)
    assert w.tabs.currentWidget() is w.request_page


def test_the_exact_artifact_opens_not_the_last_selected(qtbot, studio):
    w = studio.w
    with sqlite3.connect(studio.ws.database) as con:
        con.execute("UPDATE study_tasks SET status='done' WHERE study_id=1 AND task='run'")
    w.tabs.setCurrentWidget(w.artifact_page)
    w.refresh()
    other = next(i for i, a in enumerate(w.catalog) if a.kind == 'Deck')
    w.artifact_table.selectRow(other)                        # an older selection in the catalog
    w.open_target(('artifact', 'Run folder', 'Run #1 ', ''), 1)
    chosen = w.selected_artifact()
    assert chosen.kind == 'Run folder' and chosen.reference.startswith('Run #1 ')
    w.open_target(('artifact', 'Run folder', 'Run #99 ', ''), 1)
    assert w.selected_artifact() is None and 'not in the catalog' in w.statusBar().currentMessage()


def test_refresh_keeps_a_panned_view(qtbot, studio):
    page, w = studio.page, studio.w
    page.select('fluid')
    far = max(page._items, key=lambda n: (page._items[n].pos() - page._items['fluid'].pos()).manhattanLength())
    page.view.zoom(5)
    page.view.centerOn(page._items[far])                     # panned away from the selection
    shown = page.view.mapToScene(page.view.viewport().rect()).boundingRect()
    assert not shown.intersects(page._items['fluid'].sceneBoundingRect())    # the selection is out of view
    center = page.view.mapToScene(page.view.viewport().rect().center())
    w.refresh()
    after = page.view.mapToScene(page.view.viewport().rect().center())
    assert abs(after.x() - center.x()) < 2 and abs(after.y() - center.y()) < 2 and page.selected() == 'fluid'
