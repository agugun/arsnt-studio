"""Synthetic Core #476 SCAL endpoint/region evidence; no field data."""
from contextlib import closing
import gzip
import hashlib
import json
import os
import time
from pathlib import Path
import subprocess
import sys
import tempfile

from arsnt.core import db, models, files

def main():
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp);database=p/'study.sqlite';store=p/'store';store.mkdir()
        db.init_db(database)
        config=p/'arsnt.toml'
        config.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
        with closing(db.connect(database)) as con:
            geo=models.create_version(con,'geo','Synthetic region grid',dict(unit_system='FIELD',grid_type='cartesian',
                  nx=2,ny=2,nz=2,dx=100,dy=100,dz=10,tops=2600))['version_id']
            vid=models.create_version(con,'res','Synthetic endpoints and region evidence',dict(unit_system='FIELD',geo_version_id=geo))['version_id']
            def rows(table,cols,population):
                con.executemany(f"INSERT INTO {table}(version_id,{cols}) VALUES ({','.join('?' for _ in range(1+len(cols.split(','))))})",
                                [(vid,*r) for r in population])
            rows('swof','satnum,sw,krw,krow,pcow',[(1,.2,0.,1.,3.),(1,.5,.1,.4,1.),(1,.8,.5,0.,-.5),
                (2,.4,0.,.8,4.),(2,.5,.2,.4,1.),(2,.55,.5,0.,-.3)])
            rows('sgof','satnum,sg,krg,krog,pcog',[(1,0.,0.,1.,0.),(1,.3,.2,.3,.1),(1,.8,.7,0.,.5)])
            rows('rock','region,p_ref,cr',[(1,260.,4.5e-5),(2,280.,.001),(3,300.,.00001)])
            for kw in ('SATNUM','ROCKNUM'):
                path=store/(kw.lower()+'.inc');path.write_text(f'{kw}\n 4*1 4*2 /\n')
                fid=files.register_file(con,path,'property')
                rows('res_properties','keyword,file_id',[(kw,fid)])
            con.commit()
        def digest():
            return (hashlib.sha256(database.read_bytes()).hexdigest(),
                    {str(f.relative_to(store)):hashlib.sha256(f.read_bytes()).hexdigest()
                     for f in store.rglob('*') if f.is_file()})
        before=digest()
        result=subprocess.run([sys.executable,'-m','arsnt.cli','--config',str(config),'res','qc-data',str(vid),'--json'],
                              capture_output=True,text=True,check=True)
        payload=json.dumps(json.loads(result.stdout),ensure_ascii=True,separators=(',',':'),allow_nan=False)
        assert str(p) not in payload
        (Path(__file__).parent/'rock-regional-v1-field.json.gz').write_bytes(gzip.compress(payload.encode(),mtime=0))
        if '--studio-smoke' in sys.argv:
            from PySide6.QtWidgets import QApplication
            from arsnt_studio.backend import Connection
            from arsnt_studio.workbench import NativeQCWorkbench
            app=QApplication.instance() or QApplication([])
            launcher=p/'arsnt'
            launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n')
            launcher.chmod(0o755)
            old=os.environ['PATH'];os.environ['PATH']=str(p)+os.pathsep+old
            try:
                w=NativeQCWorkbench()
                w.set_model_versions([{'kind':'res','model_name':'Synthetic endpoints','version_id':vid,'version':1,'status':'draft'}])
                w.set_active(True);w.open_stored_rock(Connection.load(config),vid)
                v=w.stored_rock;start=time.monotonic()
                while v.loading and time.monotonic()-start<30:
                    app.processEvents();time.sleep(.01)
                assert not v.loading and v._dataset is not None, v.message.text()
                r=v.regional_view
                assert r._projection is not None, r.context.text()
                v.tabs.setCurrentWidget(r);r.ep_table.selectRow(1);r.ep_inspect.click()
                idx=v.source_table.selectionModel().selectedRows()[0].row()
                assert v.rows_model.rows[idx]['values']['satnum']['number']==2
                v.tabs.setCurrentWidget(r);r.pages.setCurrentIndex(2);r.rock_table.selectRow(1);r.rock_inspect.click()
                idx=v.source_table.selectionModel().selectedRows()[0].row()
                assert v.rows_model.rows[idx]['values']['region']['number']==2
                assert not w.approve_btn.isEnabled() and not w.server.is_running
                w.stop_workbench();w.close()
                assert r._projection is None
                print('Actual Core→Studio workbench regional navigation and invalidation verified')
            finally:os.environ['PATH']=old
        assert before==digest()
        print('Core CLI synthetic two-SATNUM, ROCKNUM verified, ROCK diagnostic fixture; DB/files unchanged')

if __name__=='__main__':main()
