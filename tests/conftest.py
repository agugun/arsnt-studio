import json
from pathlib import Path
import sqlite3
from hashlib import sha256
import pytest
from arsnt_studio.backend import Connection


@pytest.fixture(autouse=True)
def no_window_outlives_its_test():
    """Each test's windows are deleted after it, not only closed (qtbot closes them). A closed Studio window is
    kept alive by its own signal connections, so without this every later test's windows got slower to build:
    about 2,100 widgets more per Studio window left behind. Defined first, so it is torn down last, after qtbot."""
    yield
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return
    for w in app.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def own_home(tmp_path_factory, monkeypatch):
    """A home folder of the test's own: Studio reads the AI clients' user configs there (#59), so the developer's
    own ~/.codex or ~/.claude.json never decides a test."""
    home = tmp_path_factory.mktemp('home')
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.delenv('CODEX_HOME', raising=False)
    return home



def pytest_configure(config):
    config.addinivalue_line('markers', 'real_core: an opt-in integration test against the configured, installed ARSNT '
                                       'CLI (S02, S04): its `arsnt` on PATH is used (#85)')
    config.addinivalue_line('markers', 'core_async: the workbench reads from Core are left pending, so the test can '
                                       'look at them before they are answered (#214)')


@pytest.fixture(autouse=True)
def workbench_waits_for_core(monkeypatch, request):
    """The workbench reads Core in the background (#214 D1). For the tests written against its answers, each read
    a test starts (directly or through a widget) is waited for, through the same background path, before the test
    goes on: the reads, threads, queued answers and late-answer rules are the workbench's own. A test marked
    core_async waits itself."""
    if request.node.get_closest_marker('core_async'):
        return
    from arsnt_studio.workbench import NativeQCWorkbench
    depth = {'n': 0}
    for name in ('reload_session', '_fetch_and_render_view', '_on_canvas_clicked'):
        original = getattr(NativeQCWorkbench, name)

        def waiting(self, *args, _original=original, **kwargs):
            out = _original(self, *args, **kwargs)
            if depth['n'] == 0:                       # the outermost call waits for everything it started
                depth['n'] += 1
                try:
                    assert self.wait_for_core(), 'ARSNT Core did not answer the workbench in time'
                finally:
                    depth['n'] -= 1
            return out
        monkeypatch.setattr(NativeQCWorkbench, name, waiting)


@pytest.fixture(autouse=True)
def no_installed_core(monkeypatch, request):
    """The developer's installed `arsnt` never answers a test: a refresh asks Core what waits for review (#73), so a
    test that wants Core gives its own stand-in (it patches shutil.which after this). Only a test marked real_core,
    an opt-in integration test that skips without its workspace's config, finds the installed CLI (#85)."""
    if request.node.get_closest_marker('real_core'):
        return
    import shutil
    which = shutil.which
    monkeypatch.setattr(shutil, 'which', lambda name, *a, **k: None if name == 'arsnt' else which(name, *a, **k))


@pytest.fixture
def workspace(tmp_path):
    store=tmp_path/'store'; folder=store/'studies'/'SPE1'; folder.mkdir(parents=True)
    db=tmp_path/'arsnt.db'; con=sqlite3.connect(db)
    con.executescript('''
    PRAGMA user_version = 25;
    CREATE TABLE arsnt_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    INSERT INTO arsnt_meta VALUES('schema_by','1.1.0');
    CREATE TABLE studies(id INTEGER PRIMARY KEY,name TEXT,status TEXT,folder TEXT,requirement TEXT,spec_json TEXT);
    CREATE TABLE study_tasks(id INTEGER PRIMARY KEY,study_id INTEGER,task TEXT,status TEXT,depends_on TEXT,note TEXT,result_json TEXT);
    CREATE TABLE study_requests(id INTEGER PRIMARY KEY,study_id INTEGER,from_task TEXT,to_task TEXT,kind TEXT,message TEXT,
                                status TEXT,resolution TEXT,created_at TEXT,resolved_at TEXT);
    CREATE TABLE study_events(id INTEGER PRIMARY KEY,study_id INTEGER,at TEXT,task TEXT,event TEXT,actor TEXT,detail TEXT);
    CREATE TABLE review_feedback(id INTEGER PRIMARY KEY,model_kind TEXT,model_name TEXT,version_id INTEGER,item TEXT,
                                 comment TEXT,severity TEXT,status TEXT,reviewer TEXT,created_at TEXT,response TEXT);
    CREATE TABLE review_messages(id INTEGER PRIMARY KEY,feedback_id INTEGER,author_role TEXT,author TEXT,body TEXT,
                                 kind TEXT,created_at TEXT);
    CREATE TABLE files(id INTEGER PRIMARY KEY, path TEXT, sha256 TEXT, size_bytes INTEGER);
    CREATE TABLE decks(id INTEGER PRIMARY KEY, name TEXT, status TEXT, deck_file_id INTEGER,
               fluid_version_id INTEGER, geo_version_id INTEGER, res_version_id INTEGER,
               well_version_id INTEGER);
    CREATE TABLE runs(id INTEGER PRIMARY KEY, deck_id INTEGER, status TEXT, out_dir TEXT, log_path TEXT,
              smspec_path TEXT);
    CREATE TABLE hm_studies(id INTEGER PRIMARY KEY, study TEXT, deck_id INTEGER);
    CREATE TABLE hm_proposals(hm_id INTEGER, confirm_run_id INTEGER);
    CREATE TABLE scenarios(study_id INTEGER, deck_id INTEGER);
    CREATE TABLE init_reviews(id INTEGER PRIMARY KEY,deck_id INTEGER,decision TEXT);
    CREATE TABLE fluid_models(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE fluid_model_versions(id INTEGER PRIMARY KEY, fluid_model_id INTEGER, version INTEGER, status TEXT,
                                    qc_report_file_id INTEGER, qc_ready_at TEXT);
    CREATE TABLE geo_models(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE geo_model_versions(id INTEGER PRIMARY KEY, geo_model_id INTEGER, version INTEGER, status TEXT,
                                    qc_report_file_id INTEGER, qc_ready_at TEXT);
    CREATE TABLE res_models(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE res_model_versions(id INTEGER PRIMARY KEY, res_model_id INTEGER, version INTEGER, status TEXT,
                                    qc_report_file_id INTEGER, qc_ready_at TEXT);
    CREATE TABLE well_models(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE well_model_versions(id INTEGER PRIMARY KEY, well_model_id INTEGER, version INTEGER, status TEXT,
                                    qc_report_file_id INTEGER, qc_ready_at TEXT);
    INSERT INTO study_tasks VALUES(1,1,'fluid','waiting','data',NULL,NULL),(2,1,'data','ready','',NULL,NULL),(3,2,'data','done','',NULL,NULL);
    INSERT INTO study_requests VALUES
        (1,1,'fluid','data','missing_data','PVT','open',NULL,'2026-12-10',NULL),
        (2,1,'fluid','data','question','old','resolved','Filed sample','2026-12-10','2026-12-11');
    INSERT INTO study_events VALUES(1,1,'2026-12-12','data','created','tester','fixture');
    INSERT INTO review_feedback(id,model_kind,model_name,version_id,item,comment,severity,status) VALUES
        (1,'fluid','SPE1_Oil',101,'PVT','Review PVT','question','open'),
        (2,'geo','SPE1_Geo',102,NULL,'Review grid','change','open'),
        (3,'fluid','SPE1_Oil',103,NULL,'Already answered','change','addressed'),
        (4,'fluid','OTHER_Oil',104,NULL,'Different study','note','open'),
        (5,'res','SPE1_Res',105,NULL,'Outside Core status projection','note','open'),
        (6,'well','SPE1_Wells',106,NULL,'Review wells','note','open');
    UPDATE review_feedback SET reviewer='fixture reviewer', created_at='2026-12-10';
    UPDATE review_feedback SET response='Fixture resolution' WHERE id=3;
    INSERT INTO review_messages VALUES
        (1,1,'reviewer','fixture reviewer','First reply','message','2026-12-10'),
        (2,1,'modeler','fixture modeler','Modeler replied','message','2026-12-11'),
        (3,2,'modeler','fixture modeler','Modeler asked','message','2026-12-10'),
        (4,2,'reviewer','fixture reviewer','Reviewer replied','message','2026-12-11');
    ''')
    spec = {'models': {'fluid': 'SPE1_Oil', 'geo': 'SPE1_Geo', 'res': 'SPE1_Res', 'well': 'SPE1_Wells'}}
    con.execute('INSERT INTO studies VALUES(1,?,?,?,?,?)', ('SPE1', 'active', str(folder), 'Test', json.dumps(spec)))
    con.commit(); con.close()
    config=tmp_path/'arsnt.toml'; config.write_text('[paths]\ndatabase='+json.dumps(str(db))+'\nfile_store='+json.dumps(str(store)))
    return Connection.load(config)


@pytest.fixture
def artifact_workspace(workspace):
    store = workspace.file_store
    study = store / 'studies' / 'SPE1'
    qc = store / 'qc' / 'fluid.html'
    deck = store / 'decks' / 'SPE1.DATA'
    run = store / 'runs' / 'run1'
    report = study / 'report' / 'report.html'
    for path in (qc, deck, run / 'flow.log', report):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'fixture')
    digest = sha256(b'fixture').hexdigest()

    with sqlite3.connect(workspace.database) as con:
        con.executescript("""
        INSERT INTO decks VALUES (7,'linked deck','validated',2,101,NULL,NULL,NULL),
                                 (8,'unrelated deck','validated',3,999,NULL,NULL,NULL),
                                 (9,'linked scenario','validated',NULL,NULL,NULL,NULL,NULL);
        INSERT INTO scenarios VALUES (1,9);
        UPDATE study_tasks SET status='ready',result_json='{"version_id":101}' WHERE id=1;
        INSERT INTO study_tasks VALUES (4,1,'deck','waiting','','reopened','{"deck_id":7}'),
                                       (5,1,'run','waiting','','reopened','{"run_id":1}');
        """)
        con.execute("INSERT INTO fluid_models VALUES (1,'SPE1_Oil'),(2,'OTHER_Oil')")
        con.execute("INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) VALUES (101,1,1,'approved',1),(999,2,1,'qc_ready',3)")
        con.executemany("INSERT INTO files VALUES (?,?,?,?)", [
            (1, str(qc), digest, 7), (2, str(deck), digest, 7), (3, str(store / 'unrelated.html'), digest, 7),
        ])
        con.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?)", [
            (1, 7, 'stored', str(run), str(run / 'flow.log'), str(run / 'CASE.SMSPEC')),
            (2, 8, 'stored', str(store / 'runs' / 'other'), None, None),
        ])
        con.execute("INSERT INTO study_events VALUES (2,1,'2026-12-12','view','report','tester',?)",
                    (json.dumps({'html': str(report), 'html_sha256': digest}),))
        con.execute("INSERT INTO study_events VALUES (3,1,'2026-12-12','data','reopened','tester','fixture')")
    return workspace


@pytest.fixture
def collaboration_workspace(artifact_workspace):
    with sqlite3.connect(artifact_workspace.database) as con:
        con.executescript("""
        INSERT INTO fluid_model_versions(id, fluid_model_id, version, status, qc_report_file_id) VALUES (102,1,2,'qc_ready',1),(103,1,3,'draft',NULL);
        UPDATE fluid_model_versions SET qc_ready_at = '2026-12-15 10:00:00.000000' WHERE status = 'qc_ready';
        INSERT INTO init_reviews VALUES (1,7,'rejected');
        INSERT INTO decks VALUES (10,'SPE1','validated',NULL,NULL,NULL,NULL,NULL),
                                 (11,'SPE1','failed',NULL,NULL,NULL,NULL,NULL),
                                 (12,'SPE1','validated',NULL,NULL,NULL,NULL,NULL);
        INSERT INTO init_reviews VALUES (2,12,'accepted');
        """)
        decks = con.execute("SELECT id, name FROM decks").fetchall()
    for deck_id, name in decks:          # each deck's initialisation view, where Core keeps it (#32)
        view = Path(artifact_workspace.file_store) / 'init_views' / f'{name}_deck{deck_id}' / 'init_view.json'
        view.parent.mkdir(parents=True, exist_ok=True)
        view.write_text(json.dumps({'deck_id': deck_id, 'in_place': {'FOIP': 1.0}}))
    return artifact_workspace

