"""Synthetic CLI recordings from pinned Core 8accf1a (#492); no proprietary data."""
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
from arsnt.res.corey import COREY_DEFAULTS, corey_swof, corey_sgof


def generate(name, units='METRIC', origin='built'):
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
            partial = {'satnum': 1, 'name': 'Synthetic Corey', 'nw': 2.5}
            measured = {'satnum': 2, 'name': 'Synthetic SCAL', 'source': 'Synthetic fixture',
                        'swof': [dict(sw=.2, krw=0, krow=1), dict(sw=.5, krw=.2, krow=.3, pcow=0),
                                 dict(sw=.8, krw=.5, krow=0, pcow=.4), dict(sw=.9)],
                        'sgof': [dict(sg=0, krg=0, krog=1), dict(sg=.3, krg=.2, krog=.3, pcog=0),
                                 dict(sg=.6, krg=.5, krog=0, pcog=.6)]}
            full = {'satnum': 3, **COREY_DEFAULTS}
            spec = {'res_spec': {'scal': [partial, measured, full, {'satnum': 4, 'nw': 'invalid'}]}}
            con.execute('UPDATE res_model_versions SET spec_json=?, origin=? WHERE id=?',
                        (json.dumps(spec), origin, vid))
            for sat in range(1, 6):
                if sat == 2:
                    sw, sg = measured['swof'][:-1], measured['sgof']
                else:
                    sw, sg = corey_swof(nw=2.5 if sat == 1 else 2), corey_sgof()
                for table, rows, keys in [('swof', sw, ('sw','krw','krow','pcow')),
                                          ('sgof', sg, ('sg','krg','krog','pcog'))]:
                    con.executemany(f'INSERT INTO {table}(version_id,satnum,{",".join(keys)}) VALUES (?,?,?,?,?,?)',
                                    [(vid, sat, *(r.get(k, 0) for k in keys)) for r in rows])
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
        (Path(__file__).parent/f'rock-origin-{name}.json.gz').write_bytes(gzip.compress(payload.encode(), mtime=0))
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
                o = v.origin_view
                v.tabs.setCurrentWidget(o)
                assert o.projection['regions'][('integer','1')]['state'] == ('corey' if origin == 'built' else 'imported_deck')
                w.show()
                app.processEvents()
                if origin == 'built':
                    screen = Path(__file__).resolve().parents[2] / 'docs' / 'screens'
                    assert w.grab().save(str(screen / 'rock-origin-corey-synthetic.png'))
                    o.region.setCurrentIndex(o._regions.index(('integer','2')))
                    assert o.omission_model.rowCount() == 3
                    app.processEvents()
                    assert w.grab().save(str(screen / 'rock-origin-omissions-synthetic.png'))
                    o.omissions.selectRow(0)
                    ref = o._omission_refs[0]
                    o.inspect_omission.click()
                    index = v.source_table.selectionModel().selectedRows()[0].row()
                    assert v.rows_model.rows[index]['ref'] == ref
                    assert 'stored zero' in v.rows_model.data(v.rows_model.index(index, v.rows_model.columnCount()-1))
                    v.source_table.clearSelection()
                    v.property_combo.setCurrentIndex(1)
                    assert any(t['marker']['symbol'] == 'diamond' and 'Pc not given' in t['name']
                               for t in v._figure['data'])
                    app.processEvents()
                    assert w.grab().save(str(screen / 'rock-origin-pc-synthetic.png'))
                w.stop_workbench()
                w.close()
                assert o.projection is None and not o.inspect_omission.isEnabled()
                print(name, 'Core-to-Qt navigation and invalidation verified')
            finally:
                os.environ['PATH'] = old
        assert before == digest()
        print(name, 'read-only CLI verified')


if __name__ == '__main__':
    generate('mixed')
    generate('imported', units='FIELD', origin='imported')
