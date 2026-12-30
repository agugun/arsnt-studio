"""M5.7 live Core ↔ Studio paired read-only end-to-end integration test (#232 / #108).

Exercises live ARSNT Core CLI against Studio on a disposable schema-27 workspace:
  - `arsnt contract --json` -> `backend.parse_contract`
  - `arsnt well qc-data <vid> --json` -> `well_data.parse_dataset`, `NativeWellQCView`, `export_well_checks_csv`
  - `arsnt results qc-data <rid> --json` -> `sim_data.parse_dataset`, `NativeSimQCView`, `export_numerical_csv`, `export_summary_checks_csv`
  - `arsnt deck qc-data <did> --json` -> `init_data.parse_dataset`, `NativeInitQCView`, `export_fip_closure_csv`, `export_deck_checks_csv`
  - Verifies the SQLite database SHA-256 is byte-for-byte unchanged across all reads.

Skips cleanly when ARSNT Core (`arsnt`) is not importable in the test environment.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from arsnt_studio import init_data, sim_data, well_data
from arsnt_studio.backend import Connection, parse_contract
from arsnt_studio.init_view import NativeInitQCView
from arsnt_studio.sim_view import NativeSimQCView
from arsnt_studio.well_view import NativeWellQCView


def _import_core():
    try:
        from arsnt.core import db  # type: ignore[import-not-found]
        return db
    except Exception:
        pytest.skip('ARSNT Core (`arsnt`) is not importable in this environment')


def _run_core_cli(config_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            '-c',
            'import sys; from arsnt.cli import main; main(sys.argv[1:])',
            '--config',
            str(config_path),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _seed_disposable_workspace(tmp_path: Path, db) -> tuple[Connection, int, int, int]:
    db_path = tmp_path / 'opm.db'
    store = tmp_path / 'store'
    store.mkdir()
    cfg_path = tmp_path / 'arsnt.toml'
    cfg_path.write_text(
        f'[paths]\ndatabase = "{db_path}"\nfile_store = "{store}"\n',
        encoding='utf-8',
    )

    out_dir = tmp_path / 'run_out'
    out_dir.mkdir()
    log_file = out_dir / 'run.log'
    log_file.write_text(
        'Report step 1/2 at day 30.0/60.0, date = 2025-01-31\n'
        'Report step 2/2 at day 60.0/60.0, date = 2025-03-02\n'
        'Total time steps:          12\n'
        'Total nonlinear iterations: 34\n'
        'Total linear iterations:    210\n'
        'Number of failed time steps: 0\n'
        'Solver time:               1.25 s\n'
        'End of simulation\n',
        encoding='utf-8',
    )

    db.init_db(db_path)
    con = db.connect(db_path)
    try:
        fm_id = con.execute("INSERT INTO fluid_models (name) VALUES ('F1')").lastrowid
        f_vid = con.execute(
            "INSERT INTO fluid_model_versions (fluid_model_id, version, status, unit_system, model_type, phases) "
            "VALUES (?, 1, 'draft', 'METRIC', 'black_oil', 'OIL,WATER,GAS')",
            (fm_id,),
        ).lastrowid

        gm_id = con.execute("INSERT INTO geo_models (name) VALUES ('G1')").lastrowid
        g_vid = con.execute(
            "INSERT INTO geo_model_versions (geo_model_id, version, status, unit_system, grid_type, nx, ny, nz) "
            "VALUES (?, 1, 'draft', 'METRIC', 'cartesian', 5, 5, 2)",
            (gm_id,),
        ).lastrowid

        wm_id = con.execute("INSERT INTO well_models (name) VALUES ('W1')").lastrowid
        w_vid = con.execute(
            "INSERT INTO well_model_versions (well_model_id, version, status, unit_system, geo_version_id, start_date, origin) "
            "VALUES (?, 1, 'draft', 'METRIC', ?, '2025-01-01', 'built')",
            (wm_id, g_vid),
        ).lastrowid
        con.execute("INSERT INTO well_groups (version_id, group_name, parent_group) VALUES (?, 'G1', 'FIELD')", (w_vid,))
        con.execute(
            "INSERT INTO wells (version_id, well_name, group_name, well_type, preferred_phase, head_i, head_j, ref_depth) "
            "VALUES (?, 'P1', 'G1', 'PRODUCER', 'OIL', 2, 2, 2000.0)",
            (w_vid,),
        )
        con.executemany(
            "INSERT INTO well_trajectory (version_id, well_name, md, x, y, tvd) VALUES (?, ?, ?, ?, ?, ?)",
            [(w_vid, 'P1', 0.0, 100.0, 200.0, 0.0), (w_vid, 'P1', 2100.0, 105.0, 205.0, 2050.0)],
        )
        con.execute(
            "INSERT INTO well_completions (version_id, well_name, event_date, state, top_md, bottom_md, i, j, k1, k2, diameter, skin) "
            "VALUES (?, 'P1', '2025-01-01', 'OPEN', 2000.0, 2080.0, 2, 2, 1, 2, 0.2, 0.0)",
            (w_vid,),
        )
        con.execute(
            "INSERT INTO well_events (version_id, well_name, event_date, mode, status, control, oil_rate, bhp) "
            "VALUES (?, 'P1', '2025-02-01', 'PREDICTION', 'OPEN', 'ORAT', 100.0, 180.0)",
            (w_vid,),
        )

        rm_id = con.execute("INSERT INTO res_models (name) VALUES ('R1')").lastrowid
        r_vid = con.execute(
            "INSERT INTO res_model_versions (res_model_id, version, status, unit_system, geo_version_id) "
            "VALUES (?, 1, 'draft', 'METRIC', ?)",
            (rm_id, g_vid),
        ).lastrowid

        rep_id = con.execute(
            "INSERT INTO files (path, sha256, kind, size_bytes) VALUES ('qc/report.html', '0000', 'qc_report', 10)"
        ).lastrowid
        for kind, vid in (('fluid', f_vid), ('geo', g_vid), ('well', w_vid), ('res', r_vid)):
            con.execute(
                f"UPDATE {kind}_model_versions SET status = 'qc_ready', qc_json = '{{}}', qc_report_file_id = ? WHERE id = ?",
                (rep_id, vid),
            )
            con.execute(
                "INSERT INTO approvals (model_kind, version_id, decision, reviewer, comment, qc_report_file_id) "
                "VALUES (?, ?, 'approved', 'tester', 'ok', ?)",
                (kind, vid, rep_id),
            )

        deck_id = con.execute(
            "INSERT INTO decks (name, requirement_text, spec_json, fluid_version_id, geo_version_id, well_version_id, res_version_id, status, origin) "
            "VALUES ('PAIR_DECK', 'Live pair test', '{}', ?, ?, ?, ?, 'ready', 'built')",
            (f_vid, g_vid, w_vid, r_vid),
        ).lastrowid

        run_id = con.execute(
            "INSERT INTO runs (deck_id, status, engine, out_dir, returncode, log_path, smspec_path, note) "
            "VALUES (?, 'done', 'flow', ?, 0, ?, NULL, 'live pair run')",
            (deck_id, str(out_dir), str(log_file)),
        ).lastrowid
        con.executemany(
            "INSERT INTO results (run_id, vector, time_days, value) VALUES (?, ?, ?, ?)",
            [
                (run_id, 'FOIP', 0.0, 100000.0),
                (run_id, 'FOIP', 30.0, 85000.0),
                (run_id, 'FOPR', 0.0, 0.0),
                (run_id, 'FOPR', 30.0, 500.0),
                (run_id, 'FOPT', 0.0, 0.0),
                (run_id, 'FOPT', 30.0, 15000.0),
                (run_id, 'FPR', 0.0, 250.0),
                (run_id, 'FPR', 30.0, 245.0),
                (run_id, 'WOPR:P1', 30.0, 100.0),
                (run_id, 'WOPRH:P1', 30.0, 102.0),
            ],
        )
        con.commit()
    finally:
        con.close()

    iv_dir = store / 'init_views' / f'PAIR_DECK_deck{deck_id}'
    iv_dir.mkdir(parents=True, exist_ok=True)
    (iv_dir / 'init_view.json').write_text(
        json.dumps({
            'in_place': {'FOIP': 1000.0, 'FPR': 250.0},
            'units': {'FOIP': 'SM3', 'FPR': 'BARSA'},
            'regions': {'1': {'ROIP': 600.0}, '2': {'ROIP': 400.0}},
        }),
        encoding='utf-8',
    )

    return Connection.load(cfg_path), w_vid, run_id, deck_id


@pytest.mark.real_core
def test_m5_live_core_pair_contract_views_and_readonly_db(qtbot, tmp_path):
    db = _import_core()
    conn, w_vid, run_id, deck_id = _seed_disposable_workspace(tmp_path, db)
    before_sha = hashlib.sha256(conn.database.read_bytes()).hexdigest()

    # 1. Live contract negotiation
    c_proc = _run_core_cli(conn.config, 'contract', '--json')
    contract = parse_contract(c_proc.stdout, c_proc.returncode, conn, stderr=c_proc.stderr)
    assert contract['contract'] == 1
    assert contract['schema'] == db.schema_version()
    well_data.check_declaration(contract)
    sim_data.check_declaration(contract)
    init_data.check_declaration(contract)

    # 2. Live well qc-data -> NativeWellQCView + well_checks CSV
    w_proc = _run_core_cli(conn.config, 'well', 'qc-data', str(w_vid), '--json')
    w_ds = well_data.parse_dataset(w_proc.stdout, w_proc.returncode, w_vid, stderr=w_proc.stderr)
    w_view = NativeWellQCView()
    qtbot.addWidget(w_view)
    w_view.set_dataset(w_ds)
    assert w_view.export_checks_btn.isEnabled()
    assert 'md_monotonic' in well_data.export_well_checks_csv(w_ds)

    # 3. Live results qc-data -> NativeSimQCView + M4 numerical, summary_checks, material_balance, controls, history CSVs
    s_proc = _run_core_cli(conn.config, 'results', 'qc-data', str(run_id), '--json')
    s_ds = sim_data.parse_dataset(s_proc.stdout, s_proc.returncode, run_id, stderr=s_proc.stderr)
    s_view = NativeSimQCView()
    qtbot.addWidget(s_view)
    s_view.set_dataset(s_ds)
    assert s_view.export_numerical_btn.isEnabled()
    assert s_view.export_checks_btn.isEnabled()
    assert s_view.export_mb_btn.isEnabled()
    assert s_view.export_controls_btn.isEnabled()
    assert s_view.export_history_btn.isEnabled()
    assert s_view.convergence_canvas._figure is not None
    assert 'total_time_steps,12' in sim_data.export_numerical_csv(s_ds)
    assert 'FOPT,cumulative_monotonic,pass' in sim_data.export_summary_checks_csv(s_ds)
    assert 'oil,pass,FOIP,FOPT,' in sim_data.export_material_balance_csv(s_ds)
    assert 'P1,ORAT,WOPR:P1,100,100,100,0,' in sim_data.export_operational_controls_csv(s_ds)
    assert 'WOPRH:P1,WOPR:P1,P1,imposed_control_or_rate,1,1,100,2,2,-2' in sim_data.export_history_alignment_csv(s_ds)

    # 4. Live deck qc-data -> NativeInitQCView + fip_closure & deck_checks CSV
    i_proc = _run_core_cli(conn.config, 'deck', 'qc-data', str(deck_id), '--json')
    i_ds = init_data.parse_dataset(i_proc.stdout, i_proc.returncode, deck_id, stderr=i_proc.stderr)
    i_view = NativeInitQCView()
    qtbot.addWidget(i_view)
    i_view.set_dataset(i_ds)
    assert i_view.export_fip_closure_btn.isEnabled()
    assert i_view.export_deck_checks_btn.isEnabled()
    assert 'oil,FOIP,ROIP,2,1000,1000,0,0,SM3,true' in init_data.export_fip_closure_csv(i_ds)
    assert 'components,components_approved,pass' in init_data.export_deck_checks_csv(i_ds)

    # 5. Strictly read-only SQLite guarantee
    after_sha = hashlib.sha256(conn.database.read_bytes()).hexdigest()
    assert after_sha == before_sha


@pytest.mark.real_core
def test_m5_live_schema_26_upgrade_gate_and_readonly_acceptance(tmp_path):
    """Schema-26 workspace is rejected read-only by Studio until explicitly upgraded by Core (#246 / #108)."""
    db = _import_core()
    db_path = tmp_path / 'data' / 'opm.db'
    db_path.parent.mkdir(parents=True, exist_ok=True)
    store = tmp_path / 'store'
    store.mkdir()
    cfg_path = tmp_path / 'arsnt.toml'
    cfg_path.write_text(
        f'[paths]\ndatabase = "{db_path}"\nfile_store = "{store}"\n',
        encoding='utf-8',
    )

    con = db.connect(db_path, upgrade=False, create=True)
    try:
        con.executescript(db.schema_sql())
        # Apply migrations up through schema 26 (before res_lab_scal / fluid_generation_*)
        for name, sql in db.MIGRATIONS[:26]:
            if not con.execute('SELECT 1 FROM sqlite_master WHERE name = ?', (name,)).fetchone():
                for stmt in db._statements(sql):
                    con.execute(stmt)
        con.execute('PRAGMA user_version = 26')
        con.execute("INSERT OR REPLACE INTO arsnt_meta(key, value) VALUES ('schema_by', '1.2.0')")
        con.commit()
    finally:
        con.close()

    conn = Connection.load(cfg_path)
    pre_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()

    # Studio must refuse an un-upgraded schema-26 database without mutating it
    pre_proc = _run_core_cli(conn.config, 'contract', '--json')
    assert pre_proc.returncode == 2
    with pytest.raises(ValueError):
        parse_contract(pre_proc.stdout, pre_proc.returncode, conn, stderr=pre_proc.stderr)
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == pre_sha

    # Explicit Core upgrade to current schema (29)
    expected_schema = db.schema_version()
    upgraded = db.connect(db_path, upgrade=True)
    try:
        assert upgraded.execute('PRAGMA user_version').fetchone()[0] == expected_schema
    finally:
        upgraded.close()

    post_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    post_proc = _run_core_cli(conn.config, 'contract', '--json')
    contract = parse_contract(post_proc.stdout, post_proc.returncode, conn, stderr=post_proc.stderr)
    assert contract['contract'] == 1
    assert contract['schema'] == expected_schema
    assert contract['workspace']['state'] == 'current'
    assert hashlib.sha256(db_path.read_bytes()).hexdigest() == post_sha


@pytest.mark.real_core
def test_m5_live_failed_and_missing_runs_exit_cleanly_readonly(tmp_path):
    """Missing or failed runs/decks degrade cleanly without mutating the SQLite workspace (#246 / #108)."""
    db = _import_core()
    conn, _w_vid, _run_id, deck_id = _seed_disposable_workspace(tmp_path, db)

    # Seed a failed run with non-zero returncode and no summary vectors
    fail_out = tmp_path / 'fail_out'
    fail_out.mkdir()
    fail_log = fail_out / 'run.log'
    fail_log.write_text('Error: solver diverged at step 1\n', encoding='utf-8')
    con = db.connect(conn.database)
    try:
        failed_run_id = con.execute(
            "INSERT INTO runs (deck_id, status, engine, out_dir, returncode, log_path, smspec_path, note) "
            "VALUES (?, 'failed', 'flow', ?, 1, ?, NULL, 'failed run gate')",
            (deck_id, str(fail_out), str(fail_log)),
        ).lastrowid
        con.commit()
    finally:
        con.close()

    before_sha = hashlib.sha256(conn.database.read_bytes()).hexdigest()

    # Missing run ID and missing deck ID exit non-zero and raise clean ValueError in Studio parsers
    missing_sim = _run_core_cli(conn.config, 'results', 'qc-data', '999999', '--json')
    assert missing_sim.returncode != 0
    with pytest.raises(ValueError):
        sim_data.parse_dataset(missing_sim.stdout, missing_sim.returncode, 999999, stderr=missing_sim.stderr)

    missing_deck = _run_core_cli(conn.config, 'deck', 'qc-data', '999999', '--json')
    assert missing_deck.returncode != 0
    with pytest.raises(ValueError):
        init_data.parse_dataset(missing_deck.stdout, missing_deck.returncode, 999999, stderr=missing_deck.stderr)

    # Failed run returns either a valid read-only dataset reporting status='failed' or a clean non-zero error
    failed_sim = _run_core_cli(conn.config, 'results', 'qc-data', str(failed_run_id), '--json')
    if failed_sim.returncode == 0:
        ds = sim_data.parse_dataset(failed_sim.stdout, failed_sim.returncode, failed_run_id, stderr=failed_sim.stderr)
        assert ds['run']['status'] == 'failed'
    else:
        with pytest.raises(ValueError):
            sim_data.parse_dataset(failed_sim.stdout, failed_sim.returncode, failed_run_id, stderr=failed_sim.stderr)

    assert hashlib.sha256(conn.database.read_bytes()).hexdigest() == before_sha

