import json
import sqlite3
import pytest
from arsnt_studio.backend import Connection

@pytest.fixture
def workspace(tmp_path):
    store=tmp_path/'store'; folder=store/'studies'/'SPE1'; folder.mkdir(parents=True)
    db=tmp_path/'arsnt.db'; con=sqlite3.connect(db)
    con.executescript('''
    PRAGMA user_version = 24;
    CREATE TABLE arsnt_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    INSERT INTO arsnt_meta VALUES('schema_by','1.1.0');
    CREATE TABLE studies(id INTEGER PRIMARY KEY,name TEXT,status TEXT,folder TEXT,requirement TEXT,spec_json TEXT);
    CREATE TABLE study_tasks(id INTEGER PRIMARY KEY,study_id INTEGER,task TEXT,status TEXT,depends_on TEXT,note TEXT,result_json TEXT);
    CREATE TABLE study_requests(id INTEGER PRIMARY KEY,study_id INTEGER,from_task TEXT,to_task TEXT,kind TEXT,message TEXT,status TEXT);
    CREATE TABLE study_events(id INTEGER PRIMARY KEY,study_id INTEGER,at TEXT,task TEXT,event TEXT,actor TEXT,detail TEXT);
    CREATE TABLE review_feedback(id INTEGER PRIMARY KEY,model_kind TEXT,model_name TEXT,version_id INTEGER,item TEXT,
                                 comment TEXT,severity TEXT,status TEXT);
    CREATE TABLE review_messages(id INTEGER PRIMARY KEY,feedback_id INTEGER,author_role TEXT);
    INSERT INTO study_tasks VALUES(1,1,'fluid','waiting','data',NULL,NULL),(2,1,'data','ready','',NULL,NULL),(3,2,'data','done','',NULL,NULL);
    INSERT INTO study_requests VALUES(1,1,'fluid','data','missing_data','PVT','open'),(2,1,'fluid','data','question','old','resolved');
    INSERT INTO study_events VALUES(1,1,'2026-12-12','data','created','tester','fixture');
    INSERT INTO review_feedback VALUES
        (1,'fluid','SPE1_Oil',101,'PVT','Review PVT','question','open'),
        (2,'geo','SPE1_Geo',102,NULL,'Review grid','change','open'),
        (3,'fluid','SPE1_Oil',103,NULL,'Already answered','change','addressed'),
        (4,'fluid','OTHER_Oil',104,NULL,'Different study','note','open'),
        (5,'res','SPE1_Res',105,NULL,'Outside Core status projection','note','open'),
        (6,'well','SPE1_Wells',106,NULL,'Review wells','note','open');
    INSERT INTO review_messages VALUES(1,1,'reviewer'),(2,1,'modeler'),(3,2,'modeler'),(4,2,'reviewer');
    ''')
    spec = {'models': {'fluid': 'SPE1_Oil', 'geo': 'SPE1_Geo', 'res': 'SPE1_Res', 'well': 'SPE1_Wells'}}
    con.execute('INSERT INTO studies VALUES(1,?,?,?,?,?)', ('SPE1', 'active', str(folder), 'Test', json.dumps(spec)))
    con.commit(); con.close()
    config=tmp_path/'arsnt.toml'; config.write_text('[paths]\ndatabase='+json.dumps(str(db))+'\nfile_store='+json.dumps(str(store)))
    return Connection.load(config)

