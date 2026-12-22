"""Synthetic CLI recordings from pinned Core af85b22 (#491); no proprietary data."""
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


def generate(name, selector, records, array, units='METRIC', origin='built', spec=None):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        database = p/'study.sqlite'
        store = p/'store'
        store.mkdir()
        db.init_db(database)
        config = p/'arsnt.toml'
        config.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
        with closing(db.connect(database)) as con:
            geo = models.create_version(con, 'geo', 'Synthetic grid', dict(unit_system=units,
                grid_type='cartesian', nx=2, ny=2, nz=2, dx=100, dy=100, dz=10, tops=2600))['version_id']
            vid = models.create_version(con, 'res', 'Synthetic rock '+name,
                dict(unit_system=units, geo_version_id=geo))['version_id']
            con.execute('UPDATE res_model_versions SET rock_selector=?, spec_json=?, origin=? WHERE id=?',
                        (selector, json.dumps(spec) if spec else None, origin, vid))
            con.executemany('INSERT INTO rock(version_id,region,p_ref,cr) VALUES (?,?,?,?)',
                            [(vid, r, 200 if units=='METRIC' else 2500, 0.0001) for r in records])
            con.executemany('INSERT INTO swof(version_id,satnum,sw,krw,krow,pcow) VALUES (?,?,?,?,?,?)',
                            [(vid, 1, .2, 0, 1, 1), (vid, 1, .8, .5, 0, 0)])
            if type(array) is int:
                con.execute('INSERT INTO res_properties(version_id,keyword,const_value) VALUES (?,?,?)',
                            (vid, 'ROCKNUM', array))
            elif array:
                path = store/'rocknum.inc'
                path.write_text('ROCKNUM\n'+array+' /\n')
                fid = files.register_file(con, path, 'property')
                con.execute('INSERT INTO res_properties(version_id,keyword,file_id) VALUES (?,?,?)',
                            (vid, 'ROCKNUM', fid))
                if name == 'refused':
                    path.write_text('ROCKNUM\n8*9 /\n')
                if name == 'unavailable':
                    path.unlink()
            con.commit()
        def digest():
            return (hashlib.sha256(database.read_bytes()).hexdigest(),
                    [(f.name, hashlib.sha256(f.read_bytes()).hexdigest()) for f in sorted(store.rglob('*')) if f.is_file()])
        before = digest()
        result = subprocess.run([sys.executable, '-m', 'arsnt.cli', '--config', str(config),
                                 'res', 'qc-data', str(vid), '--json'], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        payload = json.dumps(json.loads(result.stdout), separators=(',', ':'), allow_nan=False)
        assert tmp not in payload
        (Path(__file__).parent/f'rock-selector-{name}.json.gz').write_bytes(gzip.compress(payload.encode(), mtime=0))
        if '--studio-smoke' in sys.argv:
            from PySide6.QtWidgets import QApplication
            from arsnt_studio.backend import Connection
            from arsnt_studio.workbench import NativeQCWorkbench
            app = QApplication.instance() or QApplication([])
            launcher = p/'arsnt'
            launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n')
            launcher.chmod(0o755)
            old = os.environ['PATH']
            os.environ['PATH'] = str(p) + os.pathsep + old
            try:
                w = NativeQCWorkbench()
                w.resize(1400, 960)
                w.set_model_versions([{'kind':'res','model_name':'Synthetic rock '+name,
                                       'version_id':vid,'version':1,'status':'draft'}])
                w.set_active(True)
                w.open_stored_rock(Connection.load(config), vid)
                v = w.stored_rock
                start = time.monotonic()
                while v.loading and time.monotonic()-start < 30:
                    app.processEvents()
                    time.sleep(.01)
                assert not v.loading and v._dataset is not None, v.message.text()
                assert w.loaded_version() is None and not w.server.is_running and not w.approve_btn.isEnabled()
                r = v.regional_view
                sel = r.selector
                v.tabs.setCurrentWidget(r)
                r.pages.setCurrentWidget(sel)
                assert sel.projection is not None, sel.status.text()
                assert sel.projection['block']['stored_selector'] == selector
                w.show()
                app.processEvents()
                if name in ('complete', 'gap', 'default'):
                    screen = Path(__file__).resolve().parents[2]/'docs'/'screens'/f'rock-selector-{name}-synthetic.png'
                    assert w.grab().save(str(screen))
                sel.table.selectRow(0)
                ref = sel.projection['rows'][0]['ref']
                sel.inspect.click()
                index = v.source_table.selectionModel().selectedRows()[0].row()
                assert v.rows_model.rows[index]['ref'] == ref
                w.stop_workbench()
                w.close()
                assert sel.projection is None and not sel.inspect.isEnabled()
                print(name, 'Core-to-Qt navigation and invalidation verified')
            finally:
                os.environ['PATH'] = old
        assert before == digest()
        print(name, 'read-only CLI verified')


if __name__ == '__main__':
    spec = {'res_spec': {'rock_regions': 'rocknum'}}
    generate('default', 'PVTNUM', [1,2], None)
    generate('explicit-pvt', 'PVTNUM', [1,2], '8*1', spec={'res_spec': {'rock_regions': 'pvtnum'}})
    generate('complete', 'ROCKNUM', [1,2,3], '4*1 4*2', spec=spec)
    generate('gap', 'ROCKNUM', [1,3], '4*1 2*2 2*3', units='FIELD', spec=spec)
    generate('constant', 'ROCKNUM', [1], 2, spec=spec)
    generate('absent', 'ROCKNUM', [1], None, spec=spec)
    generate('refused', 'ROCKNUM', [1], '8*1', spec=spec)
    generate('unavailable', 'ROCKNUM', [1], '8*1', spec=spec)
    generate('imported', 'ROCKNUM', [1], None, origin='imported')
