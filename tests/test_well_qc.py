"""Tests for native stored well QA/QC reader and view (#158)."""
from __future__ import annotations

import copy
import json

import pytest

from arsnt_studio import well_data as wd
from arsnt_studio.well_view import NativeWellQCView


def _valid_contract() -> dict:
    return {
        'commands': {
            'well qc-data': {
                'args': '<version_id> --json',
                'dataset_schema': {'name': 'arsnt.well_qc_dataset', 'version': 1},
                'json': sorted(wd.REQUIRED_FIELDS),
            },
        },
    }


def _populated_dataset(version_id: int = 42) -> dict:
    return {
        'schema': {'name': 'arsnt.well_qc_dataset', 'version': 1},
        'revision': {
            'version_id': version_id,
            'model_name': 'SYNTH_WELLS',
            'version': 2,
            'status': 'draft',
            'unit_system': 'METRIC',
            'origin': 'imported',
            'geo_revision': {'version_id': 7, 'model_name': 'SYNTH_GEO', 'version': 1, 'status': 'approved'},
        },
        'stored_source_fingerprint': 'sha256:abcdef0123456789abcdef0123456789abcdef0123456789',
        'tables': {
            'well_groups': [
                {'group_name': 'FIELD', 'parent_group': None},
                {'group_name': 'G_PROD', 'parent_group': 'FIELD'},
            ],
            'wells': [
                {'well_name': 'P-1', 'well_type': 'PRODUCER', 'preferred_phase': 'OIL', 'group_name': 'G_PROD'},
                {'well_name': 'I-1', 'well_type': 'INJECTOR', 'preferred_phase': 'WATER', 'group_name': 'FIELD'},
            ],
            'well_trajectory': [
                {'well_name': 'P-1', 'md': 0.0, 'x': 100.0, 'y': 200.0, 'tvd': 0.0},
                {'well_name': 'P-1', 'md': 1500.0, 'x': 120.0, 'y': 210.0, 'tvd': 1480.0},
                {'well_name': 'P-1', 'md': 2500.0, 'x': 300.0, 'y': 250.0, 'tvd': 2200.0},
            ],
            'well_completions': [
                {
                    'well_name': 'P-1', 'event_date': '2025-01-01', 'state': 'OPEN',
                    'i': 5, 'j': 6, 'k1': 1, 'k2': 3,
                    'top_md': 2000.0, 'bottom_md': 2400.0,
                    'diameter': 0.2, 'skin': 0.5, 'conn_factor': 12.4, 'kh': 450.0,
                },
                {
                    'well_name': 'I-1', 'event_date': '2025-01-01', 'state': 'SHUT',
                    'i': 1, 'j': 1, 'k1': 1, 'k2': 2,
                    'top_md': None, 'bottom_md': None,
                    'diameter': 0.2, 'skin': 0.0, 'conn_factor': 8.0, 'kh': 300.0,
                },
            ],
            'well_events': [
                {
                    'well_name': 'P-1', 'event_date': '2025-01-01', 'mode': 'history',
                    'status': 'OPEN', 'control': 'ORAT',
                    'oil_rate': 500.0, 'water_rate': 50.0, 'gas_rate': 25000.0,
                    'liquid_rate': 550.0, 'inj_rate': None, 'bhp': 180.0, 'thp': 40.0,
                },
                {
                    'well_name': 'P-1', 'event_date': '2025-06-01', 'mode': 'prediction',
                    'status': 'OPEN', 'control': 'ORAT',
                    'oil_rate': 420.0, 'water_rate': 110.0, 'gas_rate': 21000.0,
                    'liquid_rate': 530.0, 'inj_rate': None, 'bhp': 170.0, 'thp': 38.0,
                },
                {
                    'well_name': 'I-1', 'event_date': '2025-01-01', 'mode': 'history',
                    'status': 'OPEN', 'control': 'RATE',
                    'oil_rate': None, 'water_rate': None, 'gas_rate': None,
                    'liquid_rate': None, 'inj_rate': 600.0, 'bhp': 260.0, 'thp': None,
                },
            ],
            'well_econ_limits': [
                {
                    'well_name': 'P-1', 'min_oil_rate': 10.0, 'min_gas_rate': None,
                    'max_wct': 0.95, 'max_gor': 5000.0, 'max_wgr': None,
                    'workover': 'CON', 'end_run': False,
                },
            ],
        },
        'well_summaries': [
            {
                'well_name': 'P-1', 'well_type': 'PRODUCER', 'preferred_phase': 'OIL',
                'group_name': 'G_PROD', 'coordinate_mode': 'md_trajectory',
                'trajectory_station_count': 3, 'completion_count': 1, 'open_completion_count': 1,
                'history_event_count': 1, 'prediction_event_count': 1, 'has_econ_limits': True,
            },
            {
                'well_name': 'I-1', 'well_type': 'INJECTOR', 'preferred_phase': 'WATER',
                'group_name': 'FIELD', 'coordinate_mode': 'ijk_only',
                'trajectory_station_count': 0, 'completion_count': 1, 'open_completion_count': 0,
                'history_event_count': 1, 'prediction_event_count': 0, 'has_econ_limits': False,
            },
        ],
        'qc_summary': {
            'status': 'available',
            'findings': [
                {'area': 'trajectory', 'check': 'monotonic_md', 'status': 'PASS', 'detail': 'MD strictly increasing'},
                {'area': 'completions', 'check': 'ijk_bounds', 'status': 'WARN', 'detail': 'I-1 has no MD survey'},
            ],
        },
        'counts': {
            'wells': 2, 'producers': 1, 'injectors': 1,
            'wells_with_trajectory': 1, 'trajectory_stations': 3,
            'completions': 2, 'events': 3, 'history_events': 2, 'prediction_events': 1,
            'findings_total': 2,
        },
        'scope_gaps': ['no_vfp_tables'],
        'engineering_eligibility': {'eligible': False, 'reasons': ['draft_revision']},
    }


def _ijk_only_dataset(version_id: int = 99) -> dict:
    ds = _populated_dataset(version_id=version_id)
    ds['revision']['geo_revision'] = None
    ds['revision']['unit_system'] = 'FIELD'
    ds['tables']['well_trajectory'] = []
    ds['tables']['well_completions'] = [ds['tables']['well_completions'][1]]
    ds['tables']['well_events'] = []
    ds['tables']['well_econ_limits'] = []
    ds['well_summaries'] = [ds['well_summaries'][1]]
    ds['qc_summary'] = {'status': 'not_available', 'reason': 'no recorded QC report', 'findings': []}
    ds['counts'] = {
        'wells': 1, 'producers': 0, 'injectors': 1,
        'wells_with_trajectory': 0, 'trajectory_stations': 0,
        'completions': 1, 'events': 0, 'history_events': 0, 'prediction_events': 0,
        'findings_total': 0,
    }
    ds['scope_gaps'] = ['ijk_only_no_trajectory', 'no_well_events']
    return ds


# --- Contract declaration validation ---

def test_check_declaration_accepts_valid_v1():
    wd.check_declaration(_valid_contract())


def test_check_declaration_rejects_missing_command():
    with pytest.raises(ValueError, match='does not declare stored well QA/QC'):
        wd.check_declaration({'commands': {}})


@pytest.mark.parametrize('mutator', [
    lambda c: c['commands']['well qc-data'].update(dataset_schema={'name': 'arsnt.well_qc_dataset', 'version': 2}),
    lambda c: c['commands']['well qc-data'].update(dataset_schema={'name': 'arsnt.well_qc_dataset', 'version': True}),
    lambda c: c['commands']['well qc-data'].update(args='--json'),
    lambda c: c['commands']['well qc-data'].update(json=['schema', 'revision']),
])
def test_check_declaration_rejects_bad_schema_or_fields(mutator):
    contract = _valid_contract()
    mutator(contract)
    with pytest.raises(ValueError, match='command declaration'):
        wd.check_declaration(contract)


# --- Dataset parsing & strict validation ---

def test_parse_dataset_accepts_populated_and_ijk_only():
    pop = _populated_dataset(42)
    assert wd.parse_dataset(json.dumps(pop), 0, 42) == pop

    ijk = _ijk_only_dataset(99)
    assert wd.parse_dataset(json.dumps(ijk), 0, 99) == ijk


def test_parse_dataset_rejects_nonzero_exit():
    with pytest.raises(ValueError, match='Core refused stored well QA/QC \\(exit 2\\): missing version'):
        wd.parse_dataset('', 2, 42, stderr='missing version\n')


@pytest.mark.parametrize('bad_json', [
    '{"schema": NaN}',
    '{"schema": Infinity}',
    '{"schema": -Infinity}',
    'not-json',
])
def test_parse_dataset_rejects_malformed_or_nonfinite_json(bad_json):
    with pytest.raises(ValueError, match='malformed JSON'):
        wd.parse_dataset(bad_json, 0, 42)


def test_parse_dataset_rejects_version_id_mismatch():
    ds = _populated_dataset(42)
    with pytest.raises(ValueError, match='version_id mismatch'):
        wd.parse_dataset(json.dumps(ds), 0, 43)


def test_parse_dataset_rejects_missing_required_fields():
    ds = _populated_dataset(42)
    del ds['qc_summary']
    with pytest.raises(ValueError, match='missing top-level fields: qc_summary'):
        wd.parse_dataset(json.dumps(ds), 0, 42)


def test_parse_dataset_rejects_missing_table():
    ds = _populated_dataset(42)
    del ds['tables']['well_events']
    with pytest.raises(ValueError, match='table well_events'):
        wd.parse_dataset(json.dumps(ds), 0, 42)


# --- Figure builders ---

def test_trajectory_figure_populated_and_ijk_only():
    ds = _populated_dataset()
    fig = wd.trajectory_figure(ds, 'P-1')
    assert fig is not None
    assert fig['layout']['yaxis']['autorange'] == 'reversed'
    assert 'MD (m)' in fig['layout']['xaxis']['title']['text']
    assert 'TVD (m)' in fig['layout']['yaxis']['title']['text']
    assert fig['data'][0]['x'] == [0.0, 1500.0, 2500.0]
    assert fig['data'][0]['y'] == [0.0, 1480.0, 2200.0]
    # MD-based completion interval shape overlaid
    assert len(fig['layout']['shapes']) == 1
    assert fig['layout']['shapes'][0]['x0'] == 2000.0
    assert fig['layout']['shapes'][0]['x1'] == 2400.0

    # I-1 has no trajectory stations
    assert wd.trajectory_figure(ds, 'I-1') is None


def test_events_figure_uses_iso_date_axis_and_handles_empty():
    ds = _populated_dataset()
    fig_p1 = wd.events_figure(ds, 'P-1')
    assert fig_p1 is not None
    assert fig_p1['layout']['xaxis']['type'] == 'date'
    names = [t['name'] for t in fig_p1['data']]
    assert names == ['Oil rate', 'Water rate', 'Gas rate']
    assert fig_p1['data'][0]['x'] == ['2025-01-01', '2025-06-01']

    fig_i1 = wd.events_figure(ds, 'I-1')
    assert fig_i1 is not None
    assert [t['name'] for t in fig_i1['data']] == ['Injection rate']

    assert wd.events_figure(_ijk_only_dataset(), 'I-1') is None


def test_schedule_figure_groups_by_status_and_handles_empty():
    ds = _populated_dataset()
    fig = wd.schedule_figure(ds)
    assert fig is not None
    assert fig['layout']['xaxis']['type'] == 'date'
    assert fig['data'][0]['name'] == 'OPEN'
    assert len(fig['data'][0]['x']) == 3

    assert wd.schedule_figure(_ijk_only_dataset()) is None


# --- Native Qt view ---

def test_native_well_qc_view_populated_and_well_switching(qtbot):
    view = NativeWellQCView()
    qtbot.addWidget(view)
    view.resize(900, 700)
    view.show()

    ds = _populated_dataset(42)
    view.set_dataset(ds)

    assert 'SYNTH_WELLS v2' in view.header_label.text()
    assert 'SYNTH_GEO v1' in view.header_label.text()
    assert 'Wells: 2 (1 producers, 1 injectors)' in view.summary_label.text()
    assert '2 recorded (available)' in view.summary_label.text()
    assert 'no_vfp_tables' in view.notice_label.text()

    assert view.well_combo.count() == 2
    assert view.well_combo.currentText() == 'P-1'
    assert view.wells_table.topLevelItemCount() == 2
    assert view.completions_table.topLevelItemCount() == 2
    assert view.events_table.topLevelItemCount() == 3
    assert view.trajectory_table.topLevelItemCount() == 3
    assert view.groups_table.topLevelItemCount() == 2
    assert view.econ_table.topLevelItemCount() == 1
    assert view.findings_table.topLevelItemCount() == 2

    # P-1 has trajectory, events, and field schedule figures rendered
    assert view.trajectory_canvas._figure is not None
    assert view.events_canvas._figure is not None
    assert view.schedule_canvas._figure is not None

    # Switch to I-1 (IJK-only, no trajectory, has injection event)
    view.well_combo.setCurrentText('I-1')
    assert view.trajectory_canvas._figure is None
    assert view.events_canvas._figure is not None

    # Clear resets everything
    view.clear('Cleared for test')
    assert view.header_label.text() == 'Cleared for test'
    assert view.well_combo.count() == 0
    assert view.wells_table.topLevelItemCount() == 0
    assert view.schedule_canvas._figure is None


def test_native_well_qc_view_ijk_only_and_unavailable_qc(qtbot):
    view = NativeWellQCView()
    qtbot.addWidget(view)
    view.set_dataset(_ijk_only_dataset(99))

    assert 'geo: none linked' in view.header_label.text()
    assert 'not available (no recorded QC report)' in view.summary_label.text()
    assert 'ijk_only_no_trajectory' in view.notice_label.text()
    assert view.trajectory_canvas._figure is None
    assert view.events_canvas._figure is None
    assert view.schedule_canvas._figure is None
    # Unavailable QC summary is explicitly represented, never silently empty/passed
    assert view.findings_table.topLevelItemCount() == 1
    row = view.findings_table.topLevelItem(0)
    assert row.text(2) == 'not_available'
    assert 'no recorded QC report' in row.text(3)


# --- Backend & Workbench wiring (M0E.3) ---

def _dummy_connection(tmp_path):
    from arsnt_studio.backend import Connection
    cfg = tmp_path / 'arsnt.toml'
    cfg.write_text('dummy = true\n', encoding='utf-8')
    return Connection(
        config=cfg, database=tmp_path / 'study.db', file_store=tmp_path, working_dir=tmp_path,
    )


def test_read_well_qc_data_validates_and_runs_cli(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from arsnt_studio.backend import Connection, StudyReader

    conn = _dummy_connection(tmp_path)
    reader = object.__new__(StudyReader)
    reader.connection = conn
    reader.contract = _valid_contract()
    monkeypatch.setattr(reader, '_verified_cli', lambda: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))

    with pytest.raises(ValueError, match='positive integer'):
        reader.read_well_qc_data(0)
    with pytest.raises(ValueError, match='positive integer'):
        reader.read_well_qc_data(True)  # type: ignore[arg-type]

    ds = _populated_dataset(42)
    seen_cmd = []

    def fake_run(cmd, **kwargs):
        seen_cmd.extend(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps(ds), stderr='')

    monkeypatch.setattr('arsnt_studio.backend.subprocess.run', fake_run)
    out = reader.read_well_qc_data(42)
    assert out == ds
    assert seen_cmd == ['/usr/bin/arsnt', '--config', str(conn.config), 'well', 'qc-data', '42', '--json']


def test_workbench_stored_well_button_and_view_wiring(qtbot, monkeypatch, tmp_path):
    from arsnt_studio.workbench import NativeQCWorkbench

    wb = NativeQCWorkbench()
    qtbot.addWidget(wb)
    wb.set_active(True)
    wb.set_study('SYNTH_STUDY')
    wb.set_model_versions([
        {'kind': 'fluid', 'model_name': 'PVT1', 'version': 1, 'status': 'draft', 'version_id': 10},
        {'kind': 'res', 'model_name': 'ROCK1', 'version': 1, 'status': 'draft', 'version_id': 20},
        {'kind': 'well', 'model_name': 'SYNTH_WELLS', 'version': 2, 'status': 'draft', 'version_id': 42},
        {'kind': 'well', 'model_name': 'SYNTH_WELLS', 'version': 3, 'status': 'draft', 'version_id': 43},
    ])

    # Select well revision 42 -> Load well QA/QC button visible & enabled
    assert wb.select_model_version('well', 42)
    assert wb.stored_well_btn.isEnabled()
    assert not wb.stored_well_btn.isHidden()
    assert wb.stored_fluid_btn.isHidden()
    assert wb.stored_rock_btn.isHidden()

    requested = []
    wb.stored_well_requested.connect(requested.append)
    wb.stored_well_btn.click()
    assert requested == [42]

    # Open stored well view (mock load so no background CLI runs)
    conn = _dummy_connection(tmp_path)
    loaded_calls = []

    def fake_load(c, vid):
        loaded_calls.append((c, vid))
        wb.stored_well.target = (c, vid)
        wb.stored_well.loading = False
        wb.stored_well.set_dataset(_populated_dataset(vid))
        wb.stored_well.changed.emit()

    monkeypatch.setattr(wb.stored_well, 'load', fake_load)
    wb.open_stored_well(conn, 42)

    assert loaded_calls == [(conn, 42)]
    assert wb._stored_visible
    assert wb.session_stack.currentWidget() is wb.stored_well
    assert wb.decision_bar.isHidden()
    assert 'Stored well QA/QC' in wb.context_label.text()

    # Theme & reset_zoom propagate cleanly
    wb.set_theme('dark')
    wb.stored_well.reset_zoom()

    # Switching to another well revision invalidates instead of showing stale data
    assert wb.select_model_version('well', 43)
    assert wb._stored_visible
    assert wb.stored_well.target is None
    assert 'Selection changed' in wb.stored_well.header_label.text()

    # Switching to a fluid revision leaves the stored well view
    assert wb.select_model_version('fluid', 10)
    assert not wb._stored_visible
    assert not wb.decision_bar.isHidden()
    assert wb.stored_well_btn.isHidden()


def test_well_view_finished_handles_stale_generation_and_errors(qtbot, monkeypatch, tmp_path):
    from arsnt_studio.backend import Connection

    view = NativeWellQCView()
    qtbot.addWidget(view)
    conn = _dummy_connection(tmp_path)
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))

    view.target = (conn, 42)
    view.loading = True
    gen = view._generation

    # Stale generation is ignored
    view._finished(gen - 1, _populated_dataset(42), '')
    assert view.loading is True

    # Error is surfaced cleanly
    view._finished(gen, None, 'Core refused')
    assert view.loading is False
    assert 'Core refused' in view.header_label.text()

    # Valid payload populates view
    view.loading = True
    view._finished(gen, _populated_dataset(42), '')
    assert view.loading is False
    assert 'SYNTH_WELLS v2' in view.header_label.text()


# --- M0E.4: Trajectory plan view, BHP/THP pressures, and field X–Y map (#164) ---

def test_trajectory_plan_figure_populated_and_absent():
    ds = _populated_dataset()
    fig = wd.trajectory_plan_figure(ds, 'P-1')
    assert fig is not None
    assert fig['layout']['yaxis']['scaleanchor'] == 'x'
    assert fig['layout']['yaxis']['scaleratio'] == 1
    assert 'X (m)' in fig['layout']['xaxis']['title']['text']
    assert 'Y (m)' in fig['layout']['yaxis']['title']['text']
    # Path trace + Surface marker + TD marker
    assert len(fig['data']) == 3
    assert fig['data'][0]['x'] == [100.0, 120.0, 300.0]
    assert fig['data'][1]['x'] == [100.0]
    assert fig['data'][2]['x'] == [300.0]

    # I-1 has no trajectory stations -> None
    assert wd.trajectory_plan_figure(ds, 'I-1') is None


def test_pressure_figure_bhp_thp_and_absent():
    ds = _populated_dataset()
    fig_p1 = wd.pressure_figure(ds, 'P-1')
    assert fig_p1 is not None
    assert fig_p1['layout']['xaxis']['type'] == 'date'
    assert 'bara' in fig_p1['layout']['yaxis']['title']['text']
    assert [t['name'] for t in fig_p1['data']] == ['BHP', 'THP']
    assert fig_p1['data'][0]['y'] == [180.0, 170.0]
    assert fig_p1['data'][1]['y'] == [40.0, 38.0]

    # I-1 has BHP only (THP is None)
    fig_i1 = wd.pressure_figure(ds, 'I-1')
    assert fig_i1 is not None
    assert [t['name'] for t in fig_i1['data']] == ['BHP']

    # IJK-only dataset has no events -> None
    assert wd.pressure_figure(_ijk_only_dataset(), 'I-1') is None


def test_field_map_figure_populated_and_absent():
    ds = _populated_dataset()
    fig = wd.field_map_figure(ds)
    assert fig is not None
    assert fig['layout']['yaxis']['scaleanchor'] == 'x'
    assert len(fig['data']) == 1
    assert fig['data'][0]['name'] == 'P-1 (PRODUCER)'
    assert fig['layout']['annotations'][0]['text'] == 'P-1'

    assert wd.field_map_figure(_ijk_only_dataset()) is None


def test_well_view_renders_plan_pressure_and_field_map_tabs(qtbot):
    view = NativeWellQCView()
    qtbot.addWidget(view)
    view.resize(900, 700)
    view.show()

    view.set_dataset(_populated_dataset(42))
    assert view.plot_tabs.count() == 6
    assert view.plan_canvas._figure is not None
    assert view.pressure_canvas._figure is not None
    assert view.field_map_canvas._figure is not None

    # Switch to I-1: no plan view, BHP pressure exists, field map stays populated
    view.well_combo.setCurrentText('I-1')
    assert view.plan_canvas._figure is None
    assert view.pressure_canvas._figure is not None
    assert view.field_map_canvas._figure is not None

    # Theme and clear cover all 6 canvases
    view.set_theme('dark')
    view.clear('Cleared')
    for canvas in view._all_canvases:
        assert canvas._figure is None


# --- M0E.5: Well summaries, completions, and events CSV export (#185) ---

def test_well_data_csv_exporters_and_filtering():
    ds = _populated_dataset(42)

    wells_lines = wd.export_wells_csv(ds).splitlines()
    assert wells_lines[0].startswith('well_name,well_type,preferred_phase,')
    assert len(wells_lines) == 3
    assert wells_lines[1].startswith('P-1,PRODUCER,OIL,G_PROD,md_trajectory,3,1,1,1,1,true')

    comp_all = wd.export_completions_csv(ds).splitlines()
    assert len(comp_all) == 3
    comp_p1 = wd.export_completions_csv(ds, well_name='P-1').splitlines()
    assert len(comp_p1) == 2
    assert comp_p1[1].startswith('P-1,2025-01-01,OPEN,5,6,1,3,2000,2400')

    ev_all = wd.export_events_csv(ds).splitlines()
    assert len(ev_all) == 4
    ev_i1 = wd.export_events_csv(ds, well_name='I-1').splitlines()
    assert len(ev_i1) == 2
    assert 'I-1,2025-01-01,history,OPEN,RATE,,,,,600,260,' == ev_i1[1]

    ijk = _ijk_only_dataset(99)
    with pytest.raises(ValueError, match='No stored well events'):
        wd.export_events_csv(ijk)


def test_native_well_qc_view_csv_export_buttons_and_files(qtbot, tmp_path):
    view = NativeWellQCView()
    qtbot.addWidget(view)

    assert not view.export_wells_btn.isEnabled()
    assert not view.export_completions_btn.isEnabled()
    assert not view.export_events_btn.isEnabled()

    view.set_dataset(_populated_dataset(42))
    assert view.export_wells_btn.isEnabled()
    assert view.export_completions_btn.isEnabled()
    assert view.export_events_btn.isEnabled()

    w_out = view.export_wells_csv(tmp_path / 'wells.csv')
    c_out = view.export_completions_csv(tmp_path / 'comps.csv', well_name='P-1')
    e_out = view.export_events_csv(tmp_path / 'events.csv')
    assert 'P-1,PRODUCER' in w_out.read_text(encoding='utf-8')
    assert len(c_out.read_text(encoding='utf-8').splitlines()) == 2
    assert len(e_out.read_text(encoding='utf-8').splitlines()) == 4

    # IJK-only dataset has no events -> export_events_btn disabled, others enabled
    view.set_dataset(_ijk_only_dataset(99))
    assert view.export_wells_btn.isEnabled()
    assert view.export_completions_btn.isEnabled()
    assert not view.export_events_btn.isEnabled()

    view.clear('Cleared')
    assert not view.export_wells_btn.isEnabled()
    assert not view.export_completions_btn.isEnabled()
    assert not view.export_events_btn.isEnabled()


# --- M0E.7: Well consistency checks tab, banner, and CSV export (#198) ---

def _well_tree_rows(tree):
    return [
        [tree.topLevelItem(i).text(c) for c in range(tree.columnCount())]
        for i in range(tree.topLevelItemCount())
    ]


def test_native_well_qc_view_checks_tab_banner_and_csv_export(qtbot, tmp_path):
    view = NativeWellQCView()
    qtbot.addWidget(view)
    assert not view.export_checks_btn.isEnabled()

    # Older Core omits well_checks -> graceful message, no failure banner, button disabled
    ds_old = _populated_dataset(42)
    ds_old.pop('well_checks', None)
    view.set_dataset(ds_old)
    assert 'WELL CONSISTENCY CHECK FAILURES' not in view.notice_label.text()
    assert not view.export_checks_btn.isEnabled()
    assert _well_tree_rows(view.checks_table) == [
        ['—', 'Consistency checks', '—', 'not provided', 'not provided by this Core version'],
    ]
    with pytest.raises(ValueError, match='not provided'):
        wd.export_well_checks_csv(ds_old)

    # not_available -> graceful message, button disabled
    ds_unavail = _populated_dataset(42)
    ds_unavail['well_checks'] = {
        'status': 'not_available',
        'reason': 'no wells stored for this revision',
        'counts': {'pass': 0, 'warn': 0, 'fail': 0},
        'checks': [],
    }
    view.set_dataset(ds_unavail)
    assert not view.export_checks_btn.isEnabled()
    assert _well_tree_rows(view.checks_table) == [
        ['—', 'Consistency checks', '—', 'not_available', 'no wells stored for this revision'],
    ]
    with pytest.raises(ValueError, match='not available'):
        wd.export_well_checks_csv(ds_unavail)

    # available with a failure -> prominent notice banner, rows populated, CSV exported
    ds_fail = _populated_dataset(42)
    ds_fail['well_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 1},
        'checks': [
            {
                'area': 'trajectory',
                'check': 'md_monotonic',
                'well_name': 'P-1',
                'status': 'pass',
                'detail': '3 stations strictly increasing in MD',
            },
            {
                'area': 'trajectory',
                'check': 'tvd_le_md',
                'well_name': 'P-1',
                'status': 'fail',
                'detail': '1 station(s) have TVD > MD',
            },
        ],
    }
    view.set_dataset(ds_fail)
    assert 'WELL CONSISTENCY CHECK FAILURES · ' in view.notice_label.text()
    assert view.export_checks_btn.isEnabled()
    rows = _well_tree_rows(view.checks_table)
    assert rows == [
        ['trajectory', 'md_monotonic', 'P-1', 'pass', '3 stations strictly increasing in MD'],
        ['trajectory', 'tvd_le_md', 'P-1', 'fail', '1 station(s) have TVD > MD'],
    ]

    out = view.export_well_checks_csv(tmp_path / 'well_checks.csv')
    lines = out.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'area,check,well_name,status,detail'
    assert lines[1] == 'trajectory,md_monotonic,P-1,pass,3 stations strictly increasing in MD'
    assert lines[2] == 'trajectory,tvd_le_md,P-1,fail,1 station(s) have TVD > MD'

    view.clear('Cleared')
    assert view.checks_table.topLevelItemCount() == 0
    assert not view.export_checks_btn.isEnabled()




