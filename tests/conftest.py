import json
import sqlite3
import pytest
from arsnt_studio.backend import Connection

@pytest.fixture
def workspace(tmp_path):
    store=tmp_path/'store'; folder=store/'studies'/'SPE1'; folder.mkdir(parents=True)
    db=tmp_path/'arsnt.db'; con=sqlite3.connect(db)
    con.executescript('''
    CREATE TABLE studies(id INTEGER PRIMARY KEY,name TEXT,status TEXT,folder TEXT,requirement TEXT);
    CREATE TABLE study_tasks(id INTEGER PRIMARY KEY,study_id INTEGER,task TEXT,status TEXT,depends_on TEXT,note TEXT,result_json TEXT);
    CREATE TABLE study_requests(id INTEGER PRIMARY KEY,study_id INTEGER,from_task TEXT,to_task TEXT,kind TEXT,message TEXT,status TEXT);
    CREATE TABLE study_events(id INTEGER PRIMARY KEY,study_id INTEGER,at TEXT,task TEXT,event TEXT,actor TEXT,detail TEXT);
    INSERT INTO study_tasks VALUES(1,1,'fluid','waiting','data',NULL,NULL),(2,1,'data','ready','',NULL,NULL),(3,2,'data','done','',NULL,NULL);
    INSERT INTO study_requests VALUES(1,1,'fluid','data','missing_data','PVT','open'),(2,1,'fluid','data','question','old','resolved');
    INSERT INTO study_events VALUES(1,1,'2026-12-12','data','created','tester','fixture');
    ''')
    con.execute('INSERT INTO studies VALUES(1,?,?,?,?)',('SPE1','active',str(folder),'Test')); con.commit(); con.close()
    config=tmp_path/'arsnt.toml'; config.write_text('[paths]\ndatabase='+json.dumps(str(db))+'\nfile_store='+json.dumps(str(store)))
    return Connection.load(config)

