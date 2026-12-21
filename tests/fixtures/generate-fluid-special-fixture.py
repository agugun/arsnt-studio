"""Core-generated synthetic profile/plausibility fixture; no field data."""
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

from arsnt.core import db, models


def main():
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        database,store=root/'study.sqlite',root/'store'
        store.mkdir()
        db.init_db(database)
        config=root/'arsnt.toml'
        config.write_text(f'[paths]\ndatabase="{database}"\nfile_store="{store}"\n')
        with closing(db.connect(database)) as con:
            vid=models.create_version(con,'fluid','Synthetic depth and reference properties',
                                      {'unit_system':'METRIC','phases':'OIL,WATER,GAS',
                                       'has_disgas':1,'has_vapoil':0})['version_id']
            for region in (1,3):
                con.execute('INSERT INTO pvto VALUES (?,?,?,?,?,?,?)',(vid,region,40,100,1.25,.8,1))
                con.execute('INSERT INTO pvto VALUES (?,?,?,?,?,?,?)',(vid,region,40,300,1.2,.9,0))
            for eql,depth,rs in ((1,1000,20),(1,1100,50),(1,1200,35),(2,1000,25),(2,1100,'bad')):
                con.execute('INSERT INTO rsvd VALUES (?,?,?,?)',(vid,eql,depth,rs))
            for eql,depth,pb in ((1,1000,100),(1,1100,350),(1,1200,280),(3,1000,200)):
                con.execute('INSERT INTO pbvd VALUES (?,?,?,?)',(vid,eql,depth,pb))
            for region,bw,mu in ((1,1.02,.4),(3,.85,2.1),(7,'bad',.2)):
                con.execute('INSERT INTO pvtw (version_id,pvtnum,p_ref,bw,cw,mu_w) VALUES (?,?,?,?,?,?)',
                            (vid,region,100, bw,.00004,mu))
            for region,oil,water,gas in ((1,850,1000,1.2),(3,500,900,.2),(7,1200,1300,6)):
                con.execute('INSERT INTO density VALUES (?,?,?,?,?)',(vid,region,oil,water,gas))
        before=hashlib.sha256(database.read_bytes()).hexdigest()
        result=subprocess.run([sys.executable,'-m','arsnt.cli','--config',str(config),'fluid','qc-data',str(vid),'--json'],
                              capture_output=True,text=True,check=True)
        compact=json.dumps(json.loads(result.stdout),separators=(',',':'),allow_nan=False)
        assert str(root) not in compact
        if '--studio-smoke' in sys.argv:
            from PySide6.QtWidgets import QApplication
            from arsnt_studio.backend import Connection
            from arsnt_studio.workbench import NativeQCWorkbench
            app=QApplication.instance() or QApplication([])
            launcher=root/'arsnt'
            launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n')
            launcher.chmod(0o755)
            os.environ['PATH']=str(root)+os.pathsep+os.environ['PATH']
            os.environ['PYTHONPATH']=os.pathsep.join(str(Path(p).resolve()) for p in
                                                     os.environ.get('PYTHONPATH','').split(os.pathsep) if p)
            w=NativeQCWorkbench()
            w.set_model_versions([{'kind':'fluid','model_name':'Synthetic depth and reference properties',
                                   'version_id':vid,'version':1,'status':'draft'}])
            w.set_active(True)
            start=time.monotonic()
            w.open_stored_fluid(Connection.load(config),vid)
            while w.stored_fluid.loading and time.monotonic()-start<15:
                app.processEvents()
                time.sleep(.01)
            v=w.stored_fluid
            assert not v.loading and v._figure is not None
            v.table_combo.setCurrentIndex(6)
            assert v.canvas._subplots[0].y_rev and v._figure['data'][1]['x']==[50.]
            v.table_combo.setCurrentIndex(5)
            assert v.canvas._subplots[0].x_categories==['1','3','7']
            assert v._figure['layout']['shapes'][0]['y0']==600
            readiness=v.readiness_view
            v.tabs.setCurrentWidget(readiness)
            assert readiness.pressure_model.rowCount()==5 and readiness.canvas._subplots[0].y_rev
            assert any(r['rule']=='fluid.table_presence.pvdg' and r['outcome']['result']=='fail'
                       for r in readiness.check_model.rows)
            source=readiness._figure['data'][0]['customdata'][0]
            readiness._point_clicked('pressure_inventory',{'curveNumber':0,'pointNumber':0})
            assert readiness.sources.currentData()==source
            readiness.open_source.click()
            assert v.tabs.currentWidget() is v.source_table
            assert w.loaded_version() is None and not w.server.is_running and not w.approve_btn.isEnabled()
            print(f'Actual Core→Studio worker and native plots loaded in {time.monotonic()-start:.3f}s (synthetic)')
            w.stop_workbench()
            w.close()
        assert hashlib.sha256(database.read_bytes()).hexdigest()==before and not list(store.iterdir())
        (Path(__file__).parent/'fluid-special-v1-metric.json.gz').write_bytes(gzip.compress(compact.encode(),mtime=0))
        print('Actual Core CLI fixture captured; DB digest and empty file store unchanged.')


if __name__=='__main__':
    main()
