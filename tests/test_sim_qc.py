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
