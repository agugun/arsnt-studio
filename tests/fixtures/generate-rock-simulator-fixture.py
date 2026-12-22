"""Synthetic rock dataset v1 recordings from actual merged Core #480 simulator endpoints."""
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from arsnt.core import db, models, files


def generate(name, family, units, smoke):
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp); database=p/'study.sqlite';store=p/'store';store.mkdir()
        db.init_db(database)
        config=p/'arsnt.toml'
        config.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
        with closing(db.connect(database)) as con:
            geo=models.create_version(con,'geo','Synthetic grid',dict(unit_system=units,grid_type='cartesian',
                  nx=2,ny=2,nz=2,dx=100,dy=100,dz=10,tops=2600))['version_id']
            vid=models.create_version(con,'res','Synthetic rock '+name,dict(unit_system=units,geo_version_id=geo))['version_id']
            def rows(table, cols, population):
                con.executemany(f"INSERT INTO {table}(version_id,{cols}) VALUES ({','.join('?' for _ in range(1+len(cols.split(','))))})",
                                [(vid,*r) for r in population])
            if family in ('SWOF','mixed','oil-water'):
                rows('swof','satnum,sw,krw,krow,pcow',[(1,.2,0.,1.,3.),(1,.5,.1,.4,1.),(1,.8,.5,0.,-.5),
                   (2,.2,0.,.9,2.),(2,.6,.3,0.,'invalid')])
                if family != 'oil-water': rows('sgof','satnum,sg,krg,krog,pcog',[(1,0.,0.,1.,0.),(1,.3,.2,.3,.1),(1,.8,.7,0.,.5)])
            if family in ('SWFN','mixed','family2-water'):
                rows('swfn','satnum,sw,krw,pcow',[(1,.2,0.,2.),(1,.6,.3,.5),(1,1.,1.,0.)])
                if family != 'family2-water': rows('sgfn','satnum,sg,krg,pcog',[(1,0.,0.,0.),(1,.4,.3,.2),(1,.8,.9,.6)])
                rows('sof3','satnum,so,krow,krog',[(1,0.,0.,0.),(1,.4,.2,.1),(1,.8,1.,1.)])
            if family!='none':
                rows('rock','region,p_ref,cr',[(1,260.,4.5e-5)])
                path=store/'satnum.inc';path.write_text('SATNUM\n 4*1 4*2 /\n')
                fid=files.register_file(con,path,'property')
                rows('res_properties','keyword,file_id',[('SATNUM',fid)])
                if family=='mixed':path.write_text('SATNUM\n 8*1 /\n')  # refused changed bytes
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
        (Path(__file__).parent/f'rock-simulator-v1-{name}.json.gz').write_bytes(gzip.compress(payload.encode(),mtime=0))
        if smoke:
            from PySide6.QtWidgets import QApplication
            from arsnt_studio.backend import Connection
            from arsnt_studio.workbench import NativeQCWorkbench
            app=QApplication.instance() or QApplication([])
            launcher=p/'arsnt'
            launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n');launcher.chmod(0o755)
            old=os.environ['PATH'];os.environ['PATH']=str(p)+os.pathsep+old
            try:
                w=NativeQCWorkbench()
                w.set_model_versions([{'kind':'res','model_name':name,'version_id':vid,'version':1,'status':'draft'}])
                w.set_active(True);w.open_stored_rock(Connection.load(config),vid)
                v=w.stored_rock;start=time.monotonic()
                while v.loading and time.monotonic()-start<30:
                    app.processEvents();time.sleep(.01)
                assert not v.loading and v._dataset is not None, v.message.text()
                assert w.loaded_version() is None
                assert not w.server.is_running and not w.approve_btn.isEnabled()
                r=v.regional_view
                sim=r.simulator
                v.tabs.setCurrentWidget(r);r.pages.setCurrentWidget(sim)
                if family not in ('mixed','none'):
                    assert sim.projection is not None, sim.status.text()
                    sim.group.setCurrentText('Relative permeability')
                    i=next(i for i,x in enumerate(sim.rows) if x['name']=='KRWR' and x['satnum']==1)
                    sim.table.selectRow(i)
                    assert sim.refs.count()>0
                    ref=sim.refs.currentData();sim.inspect.click()
                    index=v.source_table.selectionModel().selectedRows()[0].row()
                    assert v.rows_model.rows[index]['ref']==ref
                else:
                    assert sim.projection is None and not sim.group.isEnabled()
                w.stop_workbench();w.close()
                assert sim.projection is None and not sim.rows
                print('Core-to-Qt endpoint worker, navigation and invalidation verified')
            finally:os.environ['PATH']=old
        assert before==digest()
        print(name, family, units, 'read-only fixture verified')


if __name__=='__main__':
    for name,family,units in [('first','SWOF','METRIC'),('second','SWFN','FIELD'),
                              ('mixed','mixed','FIELD'),('empty','none','METRIC'),
                              ('water','oil-water','METRIC'),('water2','family2-water','FIELD')]:
        generate(name,family,units,'--studio-smoke' in sys.argv)
