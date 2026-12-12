import json
import sqlite3
from pathlib import Path
import pytest
from arsnt_studio.backend import Connection, StudyReader, readonly, study_folder, parse_inventory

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

def test_board_and_scope(workspace):
    reader=StudyReader(workspace); assert reader.list_studies()[0]['name']=='SPE1'
    snapshot=reader.snapshot(1); assert [x['task'] for x in snapshot['tasks']]==['data','fluid']
    assert len(snapshot['requests'])==1 and len(snapshot['events'])==1
    assert study_folder(workspace,snapshot['study']['folder']).name=='SPE1'

def test_database_readonly(workspace):
    before=workspace.database.read_bytes()
    with readonly(workspace.database) as con:
        with pytest.raises(sqlite3.OperationalError): con.execute('DELETE FROM studies')
    assert workspace.database.read_bytes()==before

def test_missing_database_not_created(tmp_path):
    path=tmp_path/'missing.db'
    with pytest.raises(FileNotFoundError):
        with readonly(path): pass
    assert not path.exists()

def test_path_escape(workspace,tmp_path):
    with pytest.raises(ValueError): study_folder(workspace,str(tmp_path))
    link=workspace.file_store/'studies'/'escape'; link.symlink_to(tmp_path,target_is_directory=True)
    with pytest.raises(ValueError): study_folder(workspace,str(link))

def test_inventory_exit_two_valid():
    value={'ready':{'fluid':False},'issues':[], 'datasets':{},'all_ready':False}
    assert parse_inventory(json.dumps(value),2)==value
    with pytest.raises(ValueError): parse_inventory('{}',2)
    with pytest.raises(ValueError): parse_inventory(json.dumps(value),1)

def test_cli_args(workspace):
    assert workspace.inventory_args('SPE1')[-4:]==['data','show','SPE1','--json']
    with pytest.raises(ValueError): workspace.inventory_args('--help')

def test_study_missing(workspace):
    with pytest.raises(ValueError): StudyReader(workspace).snapshot(100)
