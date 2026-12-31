"""Tests for native stored simulation run QA/QC reader and view (#167)."""
from __future__ import annotations

import json

import pytest

from arsnt_studio import sim_data as sd
from arsnt_studio.sim_view import NativeSimQCView


def _valid_contract() -> dict:
    return {
        'commands': {
            'results qc-data': {
                'args': '<run_id> --json',
                'dataset_schema': {'name': 'arsnt.sim_qc_dataset', 'version': 1},
                'json': sorted(sd.REQUIRED_FIELDS),
            },
        },
    }


def _done_dataset(run_id: int = 7) -> dict:
    return {
        'schema': {'name': 'arsnt.sim_qc_dataset', 'version': 1},
        'run': {
            'id': run_id,
            'deck_id': 3,
            'status': 'done',
            'engine': 'flow',
            'out_dir': '/tmp/run_7',
            'pid': 1234,
            'returncode': 0,
            'log_path': '/tmp/run_7/run.log',
            'smspec_path': '/tmp/run_7/CASE.SMSPEC',
            'note': 'base case',
            'started_at': '2025-01-01T00:00:00',
            'finished_at': '2025-01-01T00:01:00',
            'created_at': '2025-01-01T00:00:00',
        },
        'deck': {
            'id': 3,
            'name': 'SYNTH_DECK',
            'status': 'ready',
            'origin': 'built',
            'fluid_version_id': 1,
            'geo_version_id': 2,
            'well_version_id': 3,
            'res_version_id': 4,
            'deck_file_id': 10,
            'created_at': '2025-01-01T00:00:00',
        },
        'stored_source_fingerprint': 'sha256:0123456789abcdef0123456789abcdef0123456789abcdef',
        'summary_vectors': [
            {
                'vector': 'FOPR', 'scope': 'field', 'quantity': 'FOPR', 'entity': None,
                'point_count': 3, 'time_min_days': 0.0, 'time_max_days': 60.0,
                'value_min': 0.0, 'value_max': 500.0, 'value_last': 480.0,
            },
            {
                'vector': 'GOPR:GPROD', 'scope': 'group', 'quantity': 'GOPR', 'entity': 'GPROD',
                'point_count': 2, 'time_min_days': 30.0, 'time_max_days': 60.0,
                'value_min': 480.0, 'value_max': 500.0, 'value_last': 480.0,
            },
            {
                'vector': 'WBHP:P1', 'scope': 'well', 'quantity': 'WBHP', 'entity': 'P1',
                'point_count': 2, 'time_min_days': 30.0, 'time_max_days': 60.0,
                'value_min': 172.5, 'value_max': 180.0, 'value_last': 172.5,
            },
        ],
        'series': {
            'FOPR': {'time_days': [0.0, 30.0, 60.0], 'values': [0.0, 500.0, 480.0]},
            'GOPR:GPROD': {'time_days': [30.0, 60.0], 'values': [500.0, 480.0]},
            'WBHP:P1': {'time_days': [30.0, 60.0], 'values': [180.0, 172.5]},
        },
        'log_diagnostics': {
            'status': 'available',
            'state': 'finished',
            'report_step': 2,
            'report_steps': 2,
            'date': '2025-03-02',
            'total_days': 60.0,
            'day': None,
            'pct': None,
            'sim_s': 1.25,
            'errors': [],
        },
        'output_artifacts': {
            'status': 'available',
            'files': [
                {'name': 'CASE.SMSPEC', 'ext': '.SMSPEC', 'size_bytes': 128},
                {'name': 'CASE.UNRST', 'ext': '.UNRST', 'size_bytes': 4096},
            ],
        },
        'counts': {
            'vectors': 3, 'field_vectors': 1, 'well_vectors': 1, 'group_vectors': 1,
            'other_vectors': 0, 'total_points': 7, 'log_errors': 0, 'output_files': 2,
        },
        'scope_gaps': ['numerical_convergence_not_evaluated', 'history_alignment_not_evaluated'],
        'execution_vs_qc': {
            'execution_status': 'done',
            'returncode': 0,
            'qc_evaluated': False,
            'human_review_required': True,
        },
    }


def _failed_empty_dataset(run_id: int = 8) -> dict:
    ds = _done_dataset(run_id=run_id)
    ds['run']['status'] = 'failed'
    ds['run']['returncode'] = 1
    ds['summary_vectors'] = []
    ds['series'] = {}
    ds['log_diagnostics'] = {
        'status': 'not_available',
        'reason': 'log file not found',
        'errors': [],
    }
    ds['output_artifacts'] = {
        'status': 'not_available',
        'reason': 'out_dir not found',
        'files': [],
    }
    ds['counts'] = {
        'vectors': 0, 'field_vectors': 0, 'well_vectors': 0, 'group_vectors': 0,
        'other_vectors': 0, 'total_points': 0, 'log_errors': 0, 'output_files': 0,
    }
    ds['scope_gaps'] = ['no_summary_results', 'log_file_unavailable', 'out_dir_unavailable']
    ds['execution_vs_qc'] = {
        'execution_status': 'failed',
        'returncode': 1,
        'qc_evaluated': False,
        'human_review_required': True,
    }
    return ds


# --- Contract declaration validation ---

def test_check_declaration_accepts_valid_v1():
    sd.check_declaration(_valid_contract())


def test_check_declaration_rejects_missing_command():
    with pytest.raises(ValueError, match='does not declare stored simulation QA/QC'):
        sd.check_declaration({'commands': {}})


@pytest.mark.parametrize('mutator', [
    lambda c: c['commands']['results qc-data'].update(dataset_schema={'name': 'arsnt.sim_qc_dataset', 'version': 2}),
    lambda c: c['commands']['results qc-data'].update(dataset_schema={'name': 'arsnt.sim_qc_dataset', 'version': True}),
    lambda c: c['commands']['results qc-data'].update(args='--json'),
    lambda c: c['commands']['results qc-data'].update(json=['schema', 'run']),
])
def test_check_declaration_rejects_bad_schema_or_fields(mutator):
    contract = _valid_contract()
    mutator(contract)
    with pytest.raises(ValueError, match='command declaration'):
        sd.check_declaration(contract)


# --- Dataset parsing & strict validation ---

def test_parse_dataset_accepts_done_and_failed_empty():
    done = _done_dataset(7)
    assert sd.parse_dataset(json.dumps(done), 0, 7) == done

    failed = _failed_empty_dataset(8)
    assert sd.parse_dataset(json.dumps(failed), 0, 8) == failed


def test_parse_dataset_rejects_nonzero_exit():
    with pytest.raises(ValueError, match='Core refused simulation QA/QC \\(exit 1\\): run not found'):
        sd.parse_dataset('', 1, 7, stderr='run not found\n')


@pytest.mark.parametrize('bad_json', [
    '{"schema": NaN}',
    '{"schema": Infinity}',
    '{"schema": -Infinity}',
    'not-json',
])
def test_parse_dataset_rejects_malformed_or_nonfinite_json(bad_json):
    with pytest.raises(ValueError, match='malformed JSON'):
        sd.parse_dataset(bad_json, 0, 7)


def test_parse_dataset_rejects_run_id_mismatch_and_mismatched_series():
    ds = _done_dataset(7)
    with pytest.raises(ValueError, match='run id mismatch'):
        sd.parse_dataset(json.dumps(ds), 0, 99)

    ds['series']['FOPR']['values'] = [0.0]
    with pytest.raises(ValueError, match='equal-length'):
        sd.parse_dataset(json.dumps(ds), 0, 7)


# --- Figure builders ---

def test_summary_and_field_overview_figures():
    ds = _done_dataset(7)
    assert sd.vector_names(ds) == ['FOPR', 'GOPR:GPROD', 'WBHP:P1']
    assert sd.vector_names(ds, scope='field') == ['FOPR']
    assert sd.vector_names(ds, scope='well') == ['WBHP:P1']

    fig = sd.summary_figure(ds, ['WBHP:P1'])
    assert fig is not None
    assert fig['data'][0]['name'] == 'WBHP:P1'
    assert fig['data'][0]['x'] == [30.0, 60.0]
    assert fig['data'][0]['y'] == [180.0, 172.5]

    f_fig = sd.field_overview_figure(ds)
    assert f_fig is not None
    assert [t['name'] for t in f_fig['data']] == ['FOPR']

    assert sd.summary_figure(_failed_empty_dataset(), ['FOPR']) is None
    assert sd.field_overview_figure(_failed_empty_dataset()) is None


# --- Native Qt view ---

def test_native_sim_qc_view_populated_scope_filter_and_clear(qtbot):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    view.resize(900, 700)
    view.show()

    view.set_dataset(_done_dataset(7))
    assert 'Run #7 (SYNTH_DECK' in view.header_label.text()
    assert 'execution: done (rc=0)' in view.header_label.text()
    assert 'Vectors: 3 (1 field, 1 well, 1 group)' in view.summary_label.text()
    assert 'QC not evaluated' in view.notice_label.text()

    assert view.vectors_table.topLevelItemCount() == 3
    assert view.log_table.topLevelItemCount() >= 6
    assert view.artifacts_table.topLevelItemCount() == 2
    assert view.vector_canvas._figure is not None
    assert view.field_canvas._figure is not None

    # Scope filter to 'well' -> only WBHP:P1
    view.scope_combo.setCurrentText('well')
    assert view.vector_combo.count() == 1
    assert view.vector_combo.currentText() == 'WBHP:P1'
    assert view.vector_canvas._figure['data'][0]['name'] == 'WBHP:P1'

    # Scope filter to 'other' -> empty canvas
    view.scope_combo.setCurrentText('other')
    assert view.vector_combo.count() == 0
    assert view.vector_canvas._figure is None

    # Theme & reset_zoom & clear
    view.set_theme('dark')
    view.reset_zoom()
    view.clear('Cleared for test')
    assert view.header_label.text() == 'Cleared for test'
    assert view.vectors_table.topLevelItemCount() == 0
    assert view.vector_canvas._figure is None
    assert view.field_canvas._figure is None


def test_native_sim_qc_view_failed_run_and_unavailable_log_artifacts(qtbot):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    view.set_dataset(_failed_empty_dataset(8))

    assert 'execution: failed (rc=1)' in view.header_label.text()
    assert 'not available (log file not found)' in view.summary_label.text()
    assert 'no_summary_results' in view.notice_label.text()
    assert view.vector_canvas._figure is None
    assert view.field_canvas._figure is None
    assert view.log_table.topLevelItemCount() == 1
    assert 'not_available' in view.log_table.topLevelItem(0).text(1)
    assert view.artifacts_table.topLevelItemCount() == 1
    assert view.artifacts_table.topLevelItem(0).text(1) == 'not_available'


# --- Backend & Workbench wiring (M4.3 / #169) ---

def _dummy_connection(tmp_path):
    from arsnt_studio.backend import Connection
    cfg = tmp_path / 'arsnt.toml'
    cfg.write_text('dummy = true\n', encoding='utf-8')
    return Connection(
        config=cfg, database=tmp_path / 'study.db', file_store=tmp_path, working_dir=tmp_path,
    )


def test_read_sim_qc_data_validates_and_runs_cli(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from arsnt_studio.backend import Connection, StudyReader

    conn = _dummy_connection(tmp_path)
    reader = object.__new__(StudyReader)
    reader.connection = conn
    reader.contract = _valid_contract()
    monkeypatch.setattr(reader, '_verified_cli', lambda: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))

    with pytest.raises(ValueError, match='positive integer'):
        reader.read_sim_qc_data(0)
    with pytest.raises(ValueError, match='positive integer'):
        reader.read_sim_qc_data(True)  # type: ignore[arg-type]

    ds = _done_dataset(7)
    seen_cmd = []

    def fake_run(cmd, **kwargs):
        seen_cmd.extend(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps(ds), stderr='')

    monkeypatch.setattr('arsnt_studio.backend.subprocess.run', fake_run)
    out = reader.read_sim_qc_data(7)
    assert out == ds
    assert seen_cmd == ['/usr/bin/arsnt', '--config', str(conn.config), 'results', 'qc-data', '7', '--json']


def test_workbench_open_stored_sim_and_lifecycle(qtbot, monkeypatch, tmp_path):
    from arsnt_studio.workbench import NativeQCWorkbench

    wb = NativeQCWorkbench()
    qtbot.addWidget(wb)
    wb.set_active(True)
    wb.set_study('SYNTH_STUDY')
    wb.set_model_versions([
        {'kind': 'fluid', 'model_name': 'PVT1', 'version': 1, 'status': 'draft', 'version_id': 10},
    ])

    conn = _dummy_connection(tmp_path)
    loaded = []

    def fake_load(c, rid):
        loaded.append((c, rid))
        wb.stored_sim.target = (c, rid)
        wb.stored_sim.loading = False
        wb.stored_sim.set_dataset(_done_dataset(rid))
        wb.stored_sim.changed.emit()

    monkeypatch.setattr(wb.stored_sim, 'load', fake_load)
    wb.open_stored_sim(conn, 7)

    assert loaded == [(conn, 7)]
    assert wb._stored_visible
    assert wb.session_stack.currentWidget() is wb.stored_sim
    assert wb.decision_bar.isHidden()
    assert 'Stored simulation QA/QC' in wb.context_label.text()

    # Theme & zoom propagate; model selection change does not clobber stored_sim
    wb.set_theme('dark')
    wb.stored_sim.reset_zoom()
    assert wb.select_model_version('fluid', 10)
    assert wb._stored_visible
    assert wb.session_stack.currentWidget() is wb.stored_sim

    # Switching study leaves stored_sim cleanly
    wb.set_study('OTHER_STUDY')
    assert not wb._stored_visible
    assert not wb.decision_bar.isHidden()


def test_sim_view_finished_handles_stale_generation_and_errors(qtbot, monkeypatch, tmp_path):
    from arsnt_studio.backend import Connection

    view = NativeSimQCView()
    qtbot.addWidget(view)
    conn = _dummy_connection(tmp_path)
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))

    view.target = (conn, 7)
    view.loading = True
    gen = view._generation

    view._finished(gen - 1, _done_dataset(7), '')
    assert view.loading is True

    view._finished(gen, None, 'Core refused')
    assert view.loading is False
    assert 'Core refused' in view.header_label.text()

    view.loading = True
    view._finished(gen, _done_dataset(7), '')
    assert view.loading is False
    assert 'Run #7 (SYNTH_DECK' in view.header_label.text()


# --- M4.4: Multi-vector overlay and CSV export (#175) ---

def test_export_vectors_csv_aligns_timestamps_without_interpolation():
    ds = _done_dataset(7)
    # FOPR has [0, 30, 60]; WBHP:P1 has [30, 60] -> t=0 must have empty cell for WBHP:P1
    csv_text = sd.export_vectors_csv(ds, ['FOPR', 'WBHP:P1', 'FOPR'])
    lines = csv_text.splitlines()
    assert lines[0] == 'time_days,FOPR,WBHP:P1'
    assert lines[1] == '0,0,'
    assert lines[2] == '30,500,180'
    assert lines[3] == '60,480,172.5'

    with pytest.raises(ValueError, match='No stored summary vectors'):
        sd.export_vectors_csv(ds, ['NONEXISTENT'])


def test_native_sim_qc_view_overlay_and_csv_export(qtbot, tmp_path):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    view.set_dataset(_done_dataset(7))

    assert view.overlay_btn.isEnabled()
    assert not view.clear_overlays_btn.isEnabled()
    assert view.export_csv_btn.isEnabled()
    assert view.active_vectors() == ['FOPR']

    # Pin FOPR as overlay, then switch primary vector to WBHP:P1 -> 2 traces plotted
    view.overlay_btn.click()
    assert view.clear_overlays_btn.isEnabled()
    assert 'FOPR' in view.overlay_label.text()

    view.vector_combo.setCurrentText('WBHP:P1')
    assert view.active_vectors() == ['WBHP:P1', 'FOPR']
    trace_names = [t['name'] for t in view.vector_canvas._figure['data']]
    assert trace_names == ['WBHP:P1', 'FOPR']

    # Export active overlay vectors to CSV
    out_csv = view.export_active_csv(tmp_path / 'overlay.csv')
    content = out_csv.read_text(encoding='utf-8').splitlines()
    assert content[0] == 'time_days,WBHP:P1,FOPR'
    assert content[1] == '0,,0'
    assert content[2] == '30,180,500'

    # Clear overlays reverts to single primary vector
    view.clear_overlays_btn.click()
    assert not view.clear_overlays_btn.isEnabled()
    assert view.active_vectors() == ['WBHP:P1']
    assert [t['name'] for t in view.vector_canvas._figure['data']] == ['WBHP:P1']

    # Clear disables all controls
    view.clear('Reset')
    assert not view.overlay_btn.isEnabled()
    assert not view.clear_overlays_btn.isEnabled()
    assert not view.export_csv_btn.isEnabled()


# --- M4.6: Numerical convergence diagnostics tab (#192) ---

def _tree_rows(tree):
    return [
        [tree.topLevelItem(i).text(c) for c in range(tree.columnCount())]
        for i in range(tree.topLevelItemCount())
    ]


def test_native_sim_qc_view_numerical_diagnostics_available_and_warnings(qtbot):
    ds = _done_dataset(7)
    ds['numerical_diagnostics'] = {
        'status': 'available',
        'reason': None,
        'total_time_steps': 124,
        'nonlinear_iterations': 412,
        'linear_iterations': 1980,
        'failed_time_steps': 3,
        'timestep_cuts': 5,
        'solver_time_s': 42.75,
        'convergence_warnings': [
            'Timestep chopped at report step 4',
            'Convergence failure near well P1',
        ],
    }

    view = NativeSimQCView()
    qtbot.addWidget(view)
    view.set_dataset(ds)

    rows = dict(_tree_rows(view.numerical_table))
    assert rows['Total time steps'] == '124'
    assert rows['Nonlinear iterations'] == '412'
    assert rows['Linear iterations'] == '1980'
    assert rows['Failed time steps'] == '3'
    assert rows['Timestep cuts'] == '5'
    assert rows['Solver time (s)'] == '42.75'
    assert rows['Warning 1'] == 'Timestep chopped at report step 4'
    assert rows['Warning 2'] == 'Convergence failure near well P1'

    view.clear('Cleared')
    assert view.numerical_table.topLevelItemCount() == 0


def test_native_sim_qc_view_numerical_diagnostics_partial_unavailable_and_older_core(qtbot):
    view = NativeSimQCView()
    qtbot.addWidget(view)

    # Older Core omits numerical_diagnostics completely
    ds_old = _done_dataset(7)
    ds_old.pop('numerical_diagnostics', None)
    view.set_dataset(ds_old)
    rows_old = _tree_rows(view.numerical_table)
    assert rows_old == [['Status', 'not provided by this Core version']]

    # Core reports not_available with reason
    ds_unavail = _done_dataset(7)
    ds_unavail['numerical_diagnostics'] = {
        'status': 'not_available',
        'reason': 'log file not found',
        'total_time_steps': None,
        'nonlinear_iterations': None,
        'linear_iterations': None,
        'failed_time_steps': None,
        'timestep_cuts': 0,
        'solver_time_s': None,
        'convergence_warnings': [],
    }
    view.set_dataset(ds_unavail)
    rows_unavail = _tree_rows(view.numerical_table)
    assert rows_unavail == [['Status', 'not_available (log file not found)']]

    # Core reports partial (e.g. timestep cuts found without summary block)
    ds_partial = _done_dataset(7)
    ds_partial['numerical_diagnostics'] = {
        'status': 'partial',
        'reason': 'summary block missing',
        'total_time_steps': None,
        'nonlinear_iterations': None,
        'linear_iterations': None,
        'failed_time_steps': None,
        'timestep_cuts': 2,
        'solver_time_s': None,
        'convergence_warnings': [],
    }
    view.set_dataset(ds_partial)
    rows_partial = dict(_tree_rows(view.numerical_table))
    assert rows_partial['Status'] == 'partial (summary block missing)'
    assert rows_partial['Timestep cuts'] == '2'
    assert rows_partial['Convergence warnings'] == 'none recorded'


# --- M4.7: Numerical convergence diagnostics CSV export (#195) ---

def test_export_numerical_csv_and_view_button(qtbot, tmp_path):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    assert not view.export_numerical_btn.isEnabled()

    # Older Core omits numerical_diagnostics -> disabled & raises
    ds_old = _done_dataset(7)
    ds_old.pop('numerical_diagnostics', None)
    view.set_dataset(ds_old)
    assert not view.export_numerical_btn.isEnabled()
    with pytest.raises(ValueError, match='not provided'):
        sd.export_numerical_csv(ds_old)

    # not_available -> disabled & raises
    ds_unavail = _done_dataset(7)
    ds_unavail['numerical_diagnostics'] = {
        'status': 'not_available',
        'reason': 'log file not found',
    }
    view.set_dataset(ds_unavail)
    assert not view.export_numerical_btn.isEnabled()
    with pytest.raises(ValueError, match='not available'):
        sd.export_numerical_csv(ds_unavail)

    # available -> enabled & deterministic CSV
    ds_ok = _done_dataset(7)
    ds_ok['numerical_diagnostics'] = {
        'status': 'available',
        'reason': None,
        'total_time_steps': 124,
        'nonlinear_iterations': 412,
        'linear_iterations': 1980,
        'failed_time_steps': 3,
        'timestep_cuts': 5,
        'solver_time_s': 42.75,
        'convergence_warnings': ['Timestep chopped at report step 4'],
    }
    view.set_dataset(ds_ok)
    assert view.export_numerical_btn.isEnabled()

    out = view.export_numerical_csv(tmp_path / 'numerical.csv')
    lines = out.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'metric,value'
    assert 'status,available' in lines
    assert 'total_time_steps,124' in lines
    assert 'solver_time_s,42.75' in lines
    assert 'warning_1,Timestep chopped at report step 4' in lines

    view.clear('Cleared')
    assert not view.export_numerical_btn.isEnabled()


# --- M4.9: Summary consistency checks tab, banner, and CSV export (#203) ---

def test_native_sim_qc_view_summary_checks_tab_banner_and_csv_export(qtbot, tmp_path):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    assert not view.export_checks_btn.isEnabled()

    # Older Core omits summary_checks -> graceful message, no banner, button disabled
    ds_old = _done_dataset(7)
    ds_old.pop('summary_checks', None)
    view.set_dataset(ds_old)
    assert 'SUMMARY CONSISTENCY CHECK FAILURES' not in view.notice_label.text()
    assert not view.export_checks_btn.isEnabled()
    assert _tree_rows(view.checks_table) == [
        ['—', 'Summary checks', 'not provided', 'not provided by this Core version'],
    ]
    with pytest.raises(ValueError, match='not provided'):
        sd.export_summary_checks_csv(ds_old)

    # not_available -> graceful message, button disabled
    ds_unavail = _done_dataset(7)
    ds_unavail['summary_checks'] = {
        'status': 'not_available',
        'reason': 'no stored summary vectors',
        'counts': {'pass': 0, 'warn': 0, 'fail': 0},
        'checks': [],
    }
    view.set_dataset(ds_unavail)
    assert not view.export_checks_btn.isEnabled()
    assert _tree_rows(view.checks_table) == [
        ['—', 'Summary checks', 'not_available', 'no stored summary vectors'],
    ]
    with pytest.raises(ValueError, match='not available'):
        sd.export_summary_checks_csv(ds_unavail)

    # available with failure -> prominent banner, table populated, CSV exported
    ds_fail = _done_dataset(7)
    ds_fail['summary_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 1},
        'checks': [
            {'vector': 'FPR', 'check': 'pressure_non_negative', 'status': 'pass', 'detail': 'all 3 point(s) >= 0'},
            {'vector': 'FOPT', 'check': 'cumulative_monotonic', 'status': 'fail', 'detail': '1 step(s) decreased'},
        ],
    }
    view.set_dataset(ds_fail)
    assert 'SUMMARY CONSISTENCY CHECK FAILURES · ' in view.notice_label.text()
    assert view.export_checks_btn.isEnabled()
    assert _tree_rows(view.checks_table) == [
        ['FPR', 'pressure_non_negative', 'pass', 'all 3 point(s) >= 0'],
        ['FOPT', 'cumulative_monotonic', 'fail', '1 step(s) decreased'],
    ]

    out = view.export_summary_checks_csv(tmp_path / 'summary_checks.csv')
    lines = out.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'vector,check,status,detail'
    assert lines[1] == 'FPR,pressure_non_negative,pass,all 3 point(s) >= 0'
    assert lines[2] == 'FOPT,cumulative_monotonic,fail,1 step(s) decreased'

    view.clear('Cleared')
    assert view.checks_table.topLevelItemCount() == 0
    assert not view.export_checks_btn.isEnabled()


# --- M4.12: Material balance tab, CSV export, and timestep-size convergence plot (#263) ---

def test_native_sim_qc_view_material_balance_and_timestep_plot(qtbot, tmp_path):
    view = NativeSimQCView()
    qtbot.addWidget(view)

    # 1. Older Core omitting material_balance and step_series degrades cleanly
    ds_old = _done_dataset(7)
    ds_old.pop('material_balance', None)
    view.set_dataset(ds_old)
    assert not view.export_mb_btn.isEnabled()
    assert 'not provided by this Core version' in view.material_balance_table.topLevelItem(0).text(10)
    assert view.convergence_canvas._figure is None
    with pytest.raises(ValueError, match='not provided'):
        sd.export_material_balance_csv(ds_old)

    # 2. Populated material_balance (pass + fail + not_tested) and step_series + cnv_max/mb_max
    ds = _done_dataset(7)
    ds['numerical_diagnostics'] = {
        'status': 'available',
        'reason': None,
        'total_time_steps': 15,
        'nonlinear_iterations': 42,
        'linear_iterations': 200,
        'failed_time_steps': 0,
        'timestep_cuts': 1,
        'solver_time_s': 2.1,
        'cnv_max': 2.5e-4,
        'mb_max': 8.0e-7,
        'step_series': [
            {'step': 1, 'day': 10.0, 'dt_days': 10.0},
            {'step': 2, 'day': 30.0, 'dt_days': 20.0},
            {'step': 3, 'day': 60.0, 'dt_days': 30.0},
        ],
        'convergence_warnings': [],
    }
    ds['material_balance'] = {
        'status': 'partial',
        'reason': '1 phase(s) not tested due to missing summary vectors',
        'relative_tolerance': 1e-3,
        'counts': {'pass': 1, 'fail': 1, 'not_tested': 1},
        'phases': [
            {
                'phase': 'oil', 'status': 'fail',
                'reason': 'max relative residual 5% exceeds tolerance 0.1% at day 30',
                'inventory_vector': 'FOIP', 'production_vector': 'FOPT',
                'injection_vector': None, 'influx_vector': None,
                'point_count': 2, 'initial_in_place': 100000.0, 'final_in_place': 90000.0,
                'net_produced': 5000.0, 'cumulative_injected': 0.0, 'cumulative_influx': 0.0,
                'max_abs_residual': 5000.0, 'max_rel_residual': 0.05, 'worst_time_days': 30.0,
                'assumptions': 'oil assumption',
            },
            {
                'phase': 'water', 'status': 'pass', 'reason': None,
                'inventory_vector': 'FWIP', 'production_vector': 'FWPT',
                'injection_vector': 'FWIT', 'influx_vector': 'FAQT',
                'point_count': 2, 'initial_in_place': 50000.0, 'final_in_place': 51500.0,
                'net_produced': 1000.0, 'cumulative_injected': 2000.0, 'cumulative_influx': 500.0,
                'max_abs_residual': 0.0, 'max_rel_residual': 0.0, 'worst_time_days': 0.0,
                'assumptions': 'water assumption',
            },
            {
                'phase': 'gas', 'status': 'not_tested',
                'reason': 'missing required summary vector(s): FGIP, FGPT',
                'inventory_vector': 'FGIP', 'production_vector': 'FGPT',
                'injection_vector': None, 'influx_vector': None,
                'point_count': 0, 'initial_in_place': None, 'final_in_place': None,
                'net_produced': None, 'cumulative_injected': None, 'cumulative_influx': None,
                'max_abs_residual': None, 'max_rel_residual': None, 'worst_time_days': None,
                'assumptions': 'gas assumption',
            },
        ],
    }

    view.set_dataset(ds)
    assert 'MATERIAL BALANCE FAILURES · ' in view.notice_label.text()
    assert view.export_mb_btn.isEnabled()
    assert view.material_balance_table.topLevelItemCount() == 3
    assert view.material_balance_table.topLevelItem(0).text(0) == 'oil'
    assert view.material_balance_table.topLevelItem(0).text(1) == 'fail'
    assert view.material_balance_table.topLevelItem(2).text(1) == 'not_tested'

    # Timestep Sizes plot populated & CNV/MB rows visible
    assert view.convergence_canvas._figure is not None
    assert view.convergence_canvas._figure['data'][0]['y'] == [10.0, 20.0, 30.0]
    num_rows = dict(_tree_rows(view.numerical_table))
    assert 'Max CNV residual' in num_rows
    assert 'Max MB residual' in num_rows

    # Deterministic CSV export
    out = view.export_material_balance_csv(tmp_path / 'mb.csv')
    csv_lines = out.read_text(encoding='utf-8').splitlines()
    assert csv_lines[0].startswith('phase,status,inventory_vector,production_vector,')
    assert 'oil,fail,FOIP,FOPT,' in csv_lines[1]
    assert 'water,pass,FWIP,FWPT,FWIT,FAQT,' in csv_lines[2]
    assert 'gas,not_tested,FGIP,FGPT,' in csv_lines[3]

    view.clear('Cleared')
    assert view.material_balance_table.topLevelItemCount() == 0
    assert not view.export_mb_btn.isEnabled()


# --- M4.14: Operational Controls and History Alignment tabs & CSV exports (#269) ---

def test_native_sim_qc_view_operational_controls_and_history_alignment(qtbot, tmp_path):
    view = NativeSimQCView()
    qtbot.addWidget(view)

    # 1. Older Core omitting operational_controls and history_alignment degrades cleanly
    ds_old = _done_dataset(7)
    ds_old.pop('operational_controls', None)
    ds_old.pop('history_alignment', None)
    view.set_dataset(ds_old)
    assert not view.export_controls_btn.isEnabled()
    assert not view.export_history_btn.isEnabled()
    assert 'not provided by this Core version' in view.controls_table.topLevelItem(0).text(10)
    assert 'not provided by this Core version' in view.history_table.topLevelItem(0).text(3)
    with pytest.raises(ValueError, match='not provided'):
        sd.export_operational_controls_csv(ds_old)
    with pytest.raises(ValueError, match='not provided'):
        sd.export_history_alignment_csv(ds_old)

    # 2. Populated operational_controls (including shortfall_info — never a failure banner) + history_alignment
    ds = _done_dataset(7)
    ds['series']['WOPRH:P1'] = {'time_days': [30.0, 60.0], 'values': [510.0, 490.0]}
    ds['series']['WOPR:P1'] = {'time_days': [30.0, 60.0], 'values': [500.0, 480.0]}
    ds['operational_controls'] = {
        'status': 'available',
        'reason': None,
        'shortfall_tolerance': 0.05,
        'counts': {'met': 0, 'shortfall_info': 1, 'bhp_limit_reached': 0, 'not_tested': 0},
        'wells': [{
            'well_name': 'P1', 'control': 'ORAT', 'target_vector': 'WOPR:P1',
            'scheduled_target': 600.0, 'achieved_peak': 500.0, 'achieved_last': 480.0,
            'shortfall_pct': 16.67, 'bhp_limit': 150.0, 'min_bhp': 172.5,
            'status': 'shortfall_info',
            'detail': 'target shortfall alone is not an error',
        }],
    }
    ds['history_alignment'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pairs': 1, 'independent_observations': 0, 'imposed_controls': 1},
        'pairs': [{
            'observed_vector': 'WOPRH:P1', 'simulated_vector': 'WOPR:P1',
            'entity': 'P1', 'role': 'imposed_control_or_rate',
            'n_points': 2, 'observed_points': 2, 'coverage_pct': 100.0,
            'rmse': 10.0, 'mae': 10.0, 'bias': -10.0,
        }],
    }

    view.set_dataset(ds)
    assert view.export_controls_btn.isEnabled()
    assert view.export_history_btn.isEnabled()
    assert 'FAILURES' not in view.notice_label.text()
    assert view.controls_table.topLevelItemCount() == 1
    assert view.controls_table.topLevelItem(0).text(9) == 'shortfall_info'
    assert view.history_table.topLevelItemCount() == 1
    assert view.history_table.topLevelItem(0).text(0) == 'WOPRH:P1'

    # Double-clicking a history pair overlays observed + simulated on Selected Vector
    view._on_history_pair_activated(view.history_table.topLevelItem(0), 0)
    assert view.plot_tabs.currentWidget() is view.vector_canvas
    trace_names = [t['name'] for t in view.vector_canvas._figure['data']]
    assert trace_names == ['WOPRH:P1', 'WOPR:P1']

    # Deterministic CSV exports
    ctrl_csv = view.export_operational_controls_csv(tmp_path / 'controls.csv').read_text(encoding='utf-8').splitlines()
    assert ctrl_csv[0].startswith('well_name,control,target_vector,')
    assert 'P1,ORAT,WOPR:P1,600,500,480,' in ctrl_csv[1]

    hist_csv = view.export_history_alignment_csv(tmp_path / 'history.csv').read_text(encoding='utf-8').splitlines()
    assert hist_csv[0].startswith('observed_vector,simulated_vector,entity,role,')
    assert 'WOPRH:P1,WOPR:P1,P1,imposed_control_or_rate,2,2,100,10,10,-10' in hist_csv[1]

    view.clear('Cleared')
    assert view.controls_table.topLevelItemCount() == 0
    assert view.history_table.topLevelItemCount() == 0
    assert not view.export_controls_btn.isEnabled()
    assert not view.export_history_btn.isEnabled()


# --- M4.17: Run lifecycle bar and direct Open Run in ResInsight handoff (#274 / #102 / #107) ---

def test_native_sim_qc_view_lifecycle_bar_and_resinsight_handoff(qtbot):
    view = NativeSimQCView()
    qtbot.addWidget(view)

    emitted: list[int] = []
    view.resinsight_run_requested.connect(emitted.append)

    # Done run with output artifacts -> ResInsight button enabled and emits run_id
    ds = _done_dataset(7)
    view.set_dataset(ds)
    assert 'Lifecycle: done' in view.lifecycle_label.text()
    assert view.resinsight_btn.isEnabled()
    view.resinsight_btn.click()
    assert emitted == [7]

    # Failed run with unavailable output artifacts -> ResInsight button disabled, lifecycle shows failed
    ds_fail = _done_dataset(9)
    ds_fail['run']['status'] = 'failed'
    ds_fail['run']['returncode'] = 1
    ds_fail['output_artifacts'] = {'status': 'not_available', 'reason': 'missing', 'files': []}
    view.set_dataset(ds_fail)
    assert 'Lifecycle: failed' in view.lifecycle_label.text()
    assert not view.resinsight_btn.isEnabled()

    view.clear('Cleared')
    assert view.lifecycle_label.text() == ''
    assert not view.resinsight_btn.isEnabled()







# --- A run that stopped before its simulation ended (#316) ---

def test_native_sim_qc_view_says_first_that_a_stored_run_stopped_partway(qtbot):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    view.set_dataset(_done_dataset(7))                  # an older Core, or a complete run: nothing is claimed
    assert 'STOPPED' not in view.notice_label.text()

    ds = _done_dataset(7)
    ds['log_diagnostics'].update(state='running', report_step=11, report_steps=123, pct=8.9)
    ds['scope_gaps'].append('simulation_did_not_reach_its_end')
    view.set_dataset(ds)
    assert view.notice_label.text().startswith(
        'SIMULATION STOPPED BEFORE ITS END (report step 11 of 123) · Read-only Core snapshot')
    assert ['Simulated time done (%)', '8.9'] in _tree_rows(view.log_table)

    ds['log_diagnostics'].update(report_step=None, report_steps=None)          # stopped before its first step
    view.set_dataset(ds)
    assert view.notice_label.text().startswith('SIMULATION STOPPED BEFORE ITS END · ')


def test_studio_leaves_it_to_core_whether_a_run_stopped_partway(qtbot):
    view = NativeSimQCView()
    qtbot.addWidget(view)
    ds = _done_dataset(7)                               # still running: Core reports no gap
    ds['run']['status'] = ds['execution_vs_qc']['execution_status'] = 'running'
    ds['execution_vs_qc']['simulation_ended'] = False
    view.set_dataset(ds)
    assert 'STOPPED' not in view.notice_label.text()
