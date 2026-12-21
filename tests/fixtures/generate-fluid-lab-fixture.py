"""Generate public synthetic #113 CLI evidence using pinned Core #468.

Run with Core importable: python tests/fixtures/generate-fluid-lab-fixture.py.
The fixture is intentionally not an engineering calibration or field model.
"""
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from arsnt.core import db, files, models


def main():
    smoke = '--studio-smoke' in sys.argv
    if smoke:
        from PySide6.QtWidgets import QApplication
        from arsnt_studio.backend import Connection
        from arsnt_studio.workbench import NativeQCWorkbench
        from arsnt_studio import fluid_lab_data as ld
        import time
        app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        database, store = folder / 'study.sqlite', folder / 'store'
        store.mkdir()
        db.init_db(database)
        config = folder / 'arsnt.toml'
        config.write_text(f'[paths]\ndatabase = "{database}"\nfile_store = "{store}"\n')
        with closing(db.connect(database)) as con:
            vid = models.create_version(con, 'fluid', 'Synthetic captured experiments',
                                        {'unit_system': 'FIELD', 'phases': 'OIL,WATER,GAS',
                                         'has_disgas': 1, 'has_vapoil': 0})['version_id']
            con.execute('INSERT INTO pvto VALUES (?,?,?,?,?,?,?)', (vid, 1, 100., 1000., 1.25, .8, 1))
            con.execute('INSERT INTO pvto VALUES (?,?,?,?,?,?,?)', (vid, 1, 100., 2000., 1.2, .9, 0))
            cce = [{'pressure': p, 'relative_volume': v} for p, v in
                   [(100.0001, 1.1), (200, 1.05), (300, .99), (400, 'invalid'), (500, 1.0)]]
            model_cce = [{'pressure': p, 'relative_volume': v} for p, v in
                         [(100.0002, 1.12), (200, 1.04), (200.0001, 1.03), (400, .98), (600, .97)]]
            lab_dl = [dict(pressure=p, bo=bo, rs=rs, oil_density=density) for p, bo, rs, density in
                      [(100, 1.1, 0, 850), (200, 1.3, 80, 820), (300, 1.4, 100, 800)]]
            model_dl = [dict(pressure=p, bo_d=bo, rs_d=rs, oil_density=density) for p, bo, rs, density in
                        [(100, 1.12, 2, 855), (200, 1.28, 77, 825), (300, 1.39, 102, 795)]]
            payload = {'schema': 1, 'version_id': vid, 'sample': 'Synthetic (not field data)',
                       'lab': {'cce': cce, 'dl': lab_dl, 'viscosity': [{'pressure': 100, 'mu_o': .8}]},
                       'model': {'cce': model_cce, 'dl_lab_steps': model_dl,
                                 'dl': [{'pressure': 100, 'bo_d': 99, 'rs_d': 99, 'oil_density': 99}],
                                 'viscosity': [{'pressure': None, 'mu_o': .9}, {'pressure': 100, 'mu_o': .85}]}}
            qc = store / 'qc' / 'synthetic_v1'
            qc.mkdir(parents=True)
            report = qc / 'fluid_qc.html'
            report.write_text('Not used for plots')
            report_id = files.register_file(con, report, 'qc_report')
            con.execute('UPDATE fluid_model_versions SET qc_report_file_id=? WHERE id=?', (report_id, vid))
            path = qc / 'payload.json'
            path.write_text(json.dumps(payload))
            files.register_file(con, path, 'qc_report', f'QC payload, fluid version {vid}')
            report.unlink()
        if smoke:
            # Temporary launcher ensures the adapter really invokes the pinned
            # Core source CLI even when its cwd is the disposable study.
            bin_dir = folder / 'bin'
            bin_dir.mkdir()
            launcher = bin_dir / 'arsnt'
            launcher.write_text(f'#!{sys.executable}\nfrom arsnt.cli import main\nmain()\n')
            launcher.chmod(0o755)
            os.environ['PATH'] = str(bin_dir) + os.pathsep + os.environ['PATH']
            os.environ['PYTHONPATH'] = os.pathsep.join(
                str(Path(p).resolve()) for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p)
        def capture(name):
            before = hashlib.sha256(database.read_bytes()).hexdigest(), path.read_bytes()
            result = subprocess.run([sys.executable, '-m', 'arsnt.cli', '--config', str(config), 'fluid',
                                     'qc-data', str(vid), '--json'], capture_output=True, text=True, check=True)
            data = json.loads(result.stdout)
            compact = json.dumps(data, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
            assert str(folder) not in compact
            (Path(__file__).parent / name).write_bytes(gzip.compress(compact.encode(), mtime=0))
            if smoke:
                w = NativeQCWorkbench()
                w.set_model_versions([{'kind': 'fluid', 'model_name': 'Synthetic captured experiments',
                                       'version_id': vid, 'version': 1, 'status': 'draft'}])
                w.set_active(True)
                start = time.monotonic()
                w.open_stored_fluid(Connection.load(config), vid)
                while w.stored_fluid.loading and time.monotonic() - start < 15:
                    app.processEvents()
                    time.sleep(.01)
                v = w.stored_fluid
                assert not v.loading and v._figure is not None and v.rows_model.rowCount() == 2
                assert w.loaded_version() is None and not w.server.is_running and not w.approve_btn.isEnabled()
                if name.endswith('captured.json.gz'):
                    assert v.lab_view.series and v.lab_view.pairs.rowCount() == 5
                    pressure = v.readiness_view.lab_pressure
                    assert pressure.sources.rowCount() == 10
                    assert pressure._figure['data'][1]['x'] == [200., 300., 400., 500.]
                    pressure._point_clicked('lab_pressure_point', {'curveNumber': 1, 'pointNumber': 2})
                    assert '/lab/cce/3' in pressure.detail.toPlainText()
                    v.lab_view.property_combo.setCurrentIndex(list(ld.PROPERTIES).index('fluid.lab_match.dl.rs'))
                    v.lab_view.mode_combo.setCurrentIndex(3)
                    assert v.lab_view._figure['data'][0]['x'] == [200., 300.]
                else:
                    assert v.lab_view._figure is None and 'payload_size_mismatch' in v.lab_view.context.text()
                    assert v.readiness_view.lab_pressure._figure is None
                    assert 'payload_size_mismatch' in v.readiness_view.lab_pressure.context.text()
                print(f'Actual Studio worker loaded {name} in {time.monotonic()-start:.3f}s (synthetic spot check)')
                w.stop_workbench()
                w.close()
            assert before == (hashlib.sha256(database.read_bytes()).hexdigest(), path.read_bytes())
            assert not report.exists()
        capture('fluid-lab-v1-captured.json.gz')
        path.write_bytes(path.read_bytes() + b' ')
        capture('fluid-lab-v1-refused.json.gz')
        print('Captured and refused CLI fixtures written; no database or artifact mutation during reads.')


if __name__ == '__main__':
    main()
