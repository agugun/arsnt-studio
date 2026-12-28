"""Tests for native stored initialization & FIP QA/QC reader and view (#173)."""
from __future__ import annotations

import json

import pytest

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView


def _valid_contract() -> dict:
    return {
        'commands': {
            'deck qc-data': {
                'args': '<deck_id> --json',
                'dataset_schema': {'name': 'arsnt.init_qc_dataset', 'version': 1},
                'json': sorted(idata.REQUIRED_FIELDS),
            },
        },
    }


def _accepted_dataset(deck_id: int = 5) -> dict:
    return {
        'schema': {'name': 'arsnt.init_qc_dataset', 'version': 1},
        'deck': {
            'id': deck_id,
            'name': 'SYNTH_DECK',
            'requirement_text': 'Base case',
            'status': 'validated',
            'origin': 'built',
            'deck_file_id': 10,
            'created_at': '2025-01-01T00:00:00',
        },
        'components': [
            {'kind': 'fluid', 'version_id': 1, 'model_name': 'F1', 'version': 1, 'status': 'approved', 'unit_system': 'METRIC'},
            {'kind': 'geo', 'version_id': 2, 'model_name': 'G1', 'version': 1, 'status': 'approved', 'unit_system': 'METRIC'},
            {'kind': 'well', 'version_id': 3, 'model_name': 'W1', 'version': 1, 'status': 'approved', 'unit_system': 'METRIC'},
            {'kind': 'res', 'version_id': 4, 'model_name': 'R1', 'version': 1, 'status': 'approved', 'unit_system': 'METRIC'},
        ],
        'stored_source_fingerprint': 'sha256:fedcba9876543210fedcba9876543210fedcba9876543210',
        'init_view': {
            'status': 'available',
            'reason': None,
            'view_sha256': 'aaa111',
            'in_place': {'FOIP': 1250000.0, 'FGIP': 45000000.0, 'FWIP': 900000.0, 'FPR': 250.5},
            'units': {'FOIP': 'SM3', 'FGIP': 'SM3', 'FWIP': 'SM3', 'FPR': 'BARSA'},
            'regions': [
                {'region': '1', 'ROIP': 750000.0, 'RWIP': 500000.0},
                {'region': '2', 'ROIP': 500000.0, 'RWIP': 400000.0},
            ],
            'pressure': [240.0, 265.0],
            'hydrocarbon_pv_fraction': 0.62,
            'checks': [
                {'check': 'owc_water_below', 'status': 'pass', 'detail': 'OK'},
                {'check': 'goc_gas_above', 'status': 'warn', 'detail': 'Transition zone'},
            ],
            'made_from': {'deck_file_id': 10, 'deck_sha256': 'abc'},
        },
        'init_review': {
            'state': 'accepted_current',
            'review_count': 1,
            'latest': {
                'id': 1, 'decision': 'accepted', 'reviewer': 'lead_eng',
                'comment': 'FIP verified', 'init_view_sha256': 'aaa111', 'decided_at': '2025-01-02T00:00:00',
            },
        },
        'counts': {
            'components': 4, 'approved_components': 4, 'regions': 2,
            'checks': 2, 'warn_checks': 1, 'fail_checks': 0, 'reviews': 1,
        },
        'scope_gaps': ['independent_fip_reconciliation_not_evaluated'],
        'acceptance_gate': {
            'deck_status': 'validated',
            'review_state': 'accepted_current',
            'view_sha256': 'aaa111',
            'accepted_sha256': 'aaa111',
            'unit_systems': ['METRIC'],
            'all_components_approved': True,
            'human_acceptance_required': True,
        },
    }


def _stale_missing_dataset(deck_id: int = 6) -> dict:
    ds = _accepted_dataset(deck_id=deck_id)
    ds['init_view'] = {
        'status': 'not_available',
        'reason': 'init_view.json not found',
        'view_sha256': None,
        'in_place': {},
        'units': {},
        'regions': [],
        'pressure': None,
        'hydrocarbon_pv_fraction': None,
        'checks': [],
        'made_from': None,
    }
    ds['init_review']['state'] = 'stale_acceptance'
    ds['acceptance_gate']['review_state'] = 'stale_acceptance'
    ds['acceptance_gate']['view_sha256'] = None
    ds['counts']['regions'] = 0
    ds['counts']['checks'] = 0
    ds['counts']['warn_checks'] = 0
    ds['scope_gaps'] = ['init_view_unavailable', 'stale_init_acceptance']
    return ds


# --- Contract declaration validation ---

def test_check_declaration_accepts_valid_v1():
    idata.check_declaration(_valid_contract())


def test_check_declaration_rejects_missing_command():
    with pytest.raises(ValueError, match='does not declare stored initialization QA/QC'):
        idata.check_declaration({'commands': {}})


@pytest.mark.parametrize('mutator', [
    lambda c: c['commands']['deck qc-data'].update(dataset_schema={'name': 'arsnt.init_qc_dataset', 'version': 2}),
    lambda c: c['commands']['deck qc-data'].update(dataset_schema={'name': 'arsnt.init_qc_dataset', 'version': True}),
    lambda c: c['commands']['deck qc-data'].update(args='--json'),
    lambda c: c['commands']['deck qc-data'].update(json=['schema', 'deck']),
])
def test_check_declaration_rejects_bad_schema_or_fields(mutator):
    contract = _valid_contract()
    mutator(contract)
    with pytest.raises(ValueError, match='command declaration'):
        idata.check_declaration(contract)


# --- Dataset parsing & strict validation ---

def test_parse_dataset_accepts_current_and_stale():
    ds = _accepted_dataset(5)
    assert idata.parse_dataset(json.dumps(ds), 0, 5) == ds

    stale = _stale_missing_dataset(6)
    assert idata.parse_dataset(json.dumps(stale), 0, 6) == stale


def test_parse_dataset_rejects_nonzero_exit():
    with pytest.raises(ValueError, match='Core refused initialization QA/QC \\(exit 1\\): deck not found'):
        idata.parse_dataset('', 1, 5, stderr='deck not found\n')


@pytest.mark.parametrize('bad_json', [
    '{"schema": NaN}',
    '{"schema": Infinity}',
    '{"schema": -Infinity}',
    'not-json',
])
def test_parse_dataset_rejects_malformed_or_nonfinite_json(bad_json):
    with pytest.raises(ValueError, match='malformed JSON'):
        idata.parse_dataset(bad_json, 0, 5)


def test_parse_dataset_rejects_deck_id_mismatch():
    ds = _accepted_dataset(5)
    with pytest.raises(ValueError, match='deck id mismatch'):
        idata.parse_dataset(json.dumps(ds), 0, 99)


# --- Figure builders ---

def test_fip_and_region_figures():
    ds = _accepted_dataset(5)
    fip_fig = idata.fip_bar_figure(ds)
    assert fip_fig is not None
    assert fip_fig['data'][0]['type'] == 'bar'
    assert fip_fig['data'][0]['y'] == [1250000.0, 45000000.0, 900000.0]

    reg_fig = idata.region_fip_figure(ds)
    assert reg_fig is not None
    assert reg_fig['layout']['barmode'] == 'group'
    assert [t['name'] for t in reg_fig['data']] == ['Oil (ROIP)', 'Water (RWIP)']
    assert reg_fig['data'][0]['y'] == [750000.0, 500000.0]

    stale = _stale_missing_dataset(6)
    assert idata.fip_bar_figure(stale) is None
    assert idata.region_fip_figure(stale) is None


# --- Native Qt view ---

def test_native_init_qc_view_accepted_current_and_clear(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.resize(900, 700)
    view.show()

    view.set_dataset(_accepted_dataset(5))
    assert 'Deck #5 (SYNTH_DECK' in view.header_label.text()
    assert 'components approved: 4/4' in view.header_label.text()
    assert 'review state: accepted_current' in view.header_label.text()
    assert 'FOIP: 1.25e+06 SM3' in view.summary_label.text()
    assert 'STALE ACCEPTANCE' not in view.notice_label.text()

    assert view.components_table.topLevelItemCount() == 4
    assert view.fip_table.topLevelItemCount() == 8  # 4 field + 4 regional
    assert view.checks_table.topLevelItemCount() == 2
    assert view.gate_table.topLevelItemCount() == 13   # + view current, not current because (#277)
    assert view.fip_canvas._figure is not None
    assert view.region_canvas._figure is not None

    view.set_theme('dark')
    view.reset_zoom()
    view.clear('Cleared for test')
    assert view.header_label.text() == 'Cleared for test'
    assert view.components_table.topLevelItemCount() == 0
    assert view.fip_canvas._figure is None
    assert view.region_canvas._figure is None


def test_native_init_qc_view_stale_acceptance_and_missing_init_view(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.set_dataset(_stale_missing_dataset(6))

    assert 'review state: stale_acceptance' in view.header_label.text()
    assert 'STALE ACCEPTANCE' in view.notice_label.text()
    assert 'init_view_unavailable' in view.notice_label.text()
    assert view.fip_canvas._figure is None
    assert view.region_canvas._figure is None
    assert view.checks_table.topLevelItemCount() == 1
    assert view.checks_table.topLevelItem(0).text(1) == 'not_available'


# --- Backend & Workbench wiring (M3.3 / #177) ---

def _dummy_connection(tmp_path):
    from arsnt_studio.backend import Connection
    cfg = tmp_path / 'arsnt.toml'
    cfg.write_text('dummy = true\n', encoding='utf-8')
    return Connection(
        config=cfg, database=tmp_path / 'study.db', file_store=tmp_path, working_dir=tmp_path,
    )


def test_read_init_qc_data_validates_and_runs_cli(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from arsnt_studio.backend import Connection, StudyReader

    conn = _dummy_connection(tmp_path)
    reader = object.__new__(StudyReader)
    reader.connection = conn
    reader.contract = _valid_contract()
    monkeypatch.setattr(reader, '_verified_cli', lambda: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))

    with pytest.raises(ValueError, match='positive integer'):
        reader.read_init_qc_data(0)
    with pytest.raises(ValueError, match='positive integer'):
        reader.read_init_qc_data(True)  # type: ignore[arg-type]

    ds = _accepted_dataset(5)
    seen_cmd = []

    def fake_run(cmd, **kwargs):
        seen_cmd.extend(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps(ds), stderr='')

    monkeypatch.setattr('arsnt_studio.backend.subprocess.run', fake_run)
    out = reader.read_init_qc_data(5)
    assert out == ds
    assert seen_cmd == ['/usr/bin/arsnt', '--config', str(conn.config), 'deck', 'qc-data', '5', '--json']


def test_workbench_open_stored_init_and_lifecycle(qtbot, monkeypatch, tmp_path):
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

    def fake_load(c, did):
        loaded.append((c, did))
        wb.stored_init.target = (c, did)
        wb.stored_init.loading = False
        wb.stored_init.set_dataset(_accepted_dataset(did))
        wb.stored_init.changed.emit()

    monkeypatch.setattr(wb.stored_init, 'load', fake_load)
    wb.open_stored_init(conn, 5)

    assert loaded == [(conn, 5)]
    assert wb._stored_visible
    assert wb.session_stack.currentWidget() is wb.stored_init
    assert wb.decision_bar.isHidden()
    assert 'Stored initialization & FIP QA/QC' in wb.context_label.text()

    # Theme & zoom propagate; model selection change does not clobber stored_init
    wb.set_theme('dark')
    wb.stored_init.reset_zoom()
    assert wb.select_model_version('fluid', 10)
    assert wb._stored_visible
    assert wb.session_stack.currentWidget() is wb.stored_init

    # Switching study leaves stored_init cleanly
    wb.set_study('OTHER_STUDY')
    assert not wb._stored_visible
    assert not wb.decision_bar.isHidden()


def test_init_view_finished_handles_stale_generation_and_errors(qtbot, monkeypatch, tmp_path):
    from arsnt_studio.backend import Connection

    view = NativeInitQCView()
    qtbot.addWidget(view)
    conn = _dummy_connection(tmp_path)
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))

    view.target = (conn, 5)
    view.loading = True
    gen = view._generation

    view._finished(gen - 1, _accepted_dataset(5), '')
    assert view.loading is True

    view._finished(gen, None, 'Core refused')
    assert view.loading is False
    assert 'Core refused' in view.header_label.text()

    view.loading = True
    view._finished(gen, _accepted_dataset(5), '')
    assert view.loading is False
    assert 'Deck #5 (SYNTH_DECK' in view.header_label.text()


# --- M3.4: FIP and components CSV export (#181) ---

def test_export_fip_and_components_csv():
    ds = _accepted_dataset(5)
    fip_lines = idata.export_fip_csv(ds).splitlines()
    assert fip_lines[0] == 'scope,quantity,value,unit'
    assert 'Field,FOIP,1250000,SM3' in fip_lines
    assert 'Field,FPR,250.5,BARSA' in fip_lines
    assert 'Region 1,ROIP,750000,' in fip_lines
    assert 'Region 2,RWIP,400000,' in fip_lines

    comp_lines = idata.export_components_csv(ds).splitlines()
    assert comp_lines[0] == 'deck_id,deck_name,kind,model_name,version,version_id,status,unit_system'
    assert comp_lines[1] == '5,SYNTH_DECK,fluid,F1,1,1,approved,METRIC'
    assert len(comp_lines) == 5

    # Missing init_view raises on FIP export, but components export still works
    stale = _stale_missing_dataset(6)
    with pytest.raises(ValueError, match='not available'):
        idata.export_fip_csv(stale)
    assert len(idata.export_components_csv(stale).splitlines()) == 5


def test_native_init_qc_view_csv_export_buttons_and_files(qtbot, tmp_path):
    view = NativeInitQCView()
    qtbot.addWidget(view)

    assert not view.export_fip_btn.isEnabled()
    assert not view.export_components_btn.isEnabled()

    view.set_dataset(_accepted_dataset(5))
    assert view.export_fip_btn.isEnabled()
    assert view.export_components_btn.isEnabled()

    fip_out = view.export_fip_csv(tmp_path / 'fip.csv')
    comp_out = view.export_components_csv(tmp_path / 'comps.csv')
    assert 'Field,FOIP,1250000,SM3' in fip_out.read_text(encoding='utf-8')
    assert '5,SYNTH_DECK,geo,G1,1,2,approved,METRIC' in comp_out.read_text(encoding='utf-8')

    # Missing init_view disables FIP export while keeping components export enabled
    view.set_dataset(_stale_missing_dataset(6))
    assert not view.export_fip_btn.isEnabled()
    assert view.export_components_btn.isEnabled()

    view.clear('Cleared')
    assert not view.export_fip_btn.isEnabled()
    assert not view.export_components_btn.isEnabled()


# --- M3.6: Regional FIP closure diagnostics tab & banner (#192) ---

def _init_tree_rows(tree):
    return [
        [tree.topLevelItem(i).text(c) for c in range(tree.columnCount())]
        for i in range(tree.topLevelItemCount())
    ]


def test_native_init_qc_view_fip_closure_closed_and_mismatch_banner(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)

    # All phases closed -> no mismatch banner
    ds_closed = _accepted_dataset(5)
    ds_closed['fip_reconciliation'] = {
        'status': 'available',
        'reason': None,
        'basis': 'stored_region_sum_vs_field_total',
        'relative_tolerance': 1e-4,
        'phases': [
            {
                'phase': 'oil',
                'field_key': 'FOIP',
                'region_key': 'ROIP',
                'region_count': 2,
                'field_value': 1250000.0,
                'region_sum': 1250000.0,
                'abs_delta': 0.0,
                'rel_delta': 0.0,
                'unit': 'SM3',
                'closed': True,
            },
        ],
        'all_closed': True,
    }
    view.set_dataset(ds_closed)
    assert 'REGIONAL FIP CLOSURE MISMATCH' not in view.notice_label.text()
    rows = _init_tree_rows(view.fip_closure_table)
    assert rows == [['oil', 'FOIP', '1.25e+06', '1.25e+06', '0', '0', 'SM3', 'YES']]

    # Mismatched phase -> prominent banner + NO row
    ds_mismatch = _accepted_dataset(5)
    ds_mismatch['fip_reconciliation'] = {
        'status': 'available',
        'reason': None,
        'basis': 'stored_region_sum_vs_field_total',
        'relative_tolerance': 1e-4,
        'phases': [
            {
                'phase': 'oil',
                'field_key': 'FOIP',
                'region_key': 'ROIP',
                'region_count': 2,
                'field_value': 1250000.0,
                'region_sum': 1200000.0,
                'abs_delta': 50000.0,
                'rel_delta': 0.04,
                'unit': 'SM3',
                'closed': False,
            },
        ],
        'all_closed': False,
    }
    view.set_dataset(ds_mismatch)
    assert 'REGIONAL FIP CLOSURE MISMATCH · ' in view.notice_label.text()
    rows_m = _init_tree_rows(view.fip_closure_table)
    assert rows_m == [['oil', 'FOIP', '1.25e+06', '1.2e+06', '50000', '0.04', 'SM3', 'NO']]

    view.clear('Cleared')
    assert view.fip_closure_table.topLevelItemCount() == 0


def test_native_init_qc_view_fip_closure_unavailable_and_older_core(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)

    # Older Core omits fip_reconciliation completely
    ds_old = _accepted_dataset(5)
    ds_old.pop('fip_reconciliation', None)
    view.set_dataset(ds_old)
    assert 'REGIONAL FIP CLOSURE MISMATCH' not in view.notice_label.text()
    rows_old = _init_tree_rows(view.fip_closure_table)
    assert rows_old == [['Status', 'not provided by this Core version', '—', '—', '—', '—', '—', '—']]

    # Core reports not_available with reason
    ds_unavail = _accepted_dataset(5)
    ds_unavail['fip_reconciliation'] = {
        'status': 'not_available',
        'reason': 'no regional FIP breakdown stored',
        'basis': 'stored_region_sum_vs_field_total',
        'relative_tolerance': 1e-4,
        'phases': [],
        'all_closed': None,
    }
    view.set_dataset(ds_unavail)
    assert 'REGIONAL FIP CLOSURE MISMATCH' not in view.notice_label.text()
    rows_unavail = _init_tree_rows(view.fip_closure_table)
    assert rows_unavail == [
        ['Status', 'not_available (no regional FIP breakdown stored)', '—', '—', '—', '—', '—', '—'],
    ]


# --- M3.7: Regional FIP closure CSV export (#195) ---

def test_export_fip_closure_csv_and_view_button(qtbot, tmp_path):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    assert not view.export_fip_closure_btn.isEnabled()

    # Older Core omits fip_reconciliation -> disabled & raises
    ds_old = _accepted_dataset(5)
    ds_old.pop('fip_reconciliation', None)
    view.set_dataset(ds_old)
    assert not view.export_fip_closure_btn.isEnabled()
    with pytest.raises(ValueError, match='not provided'):
        idata.export_fip_closure_csv(ds_old)

    # not_available -> disabled & raises
    ds_unavail = _accepted_dataset(5)
    ds_unavail['fip_reconciliation'] = {
        'status': 'not_available',
        'reason': 'no regional FIP breakdown stored',
        'phases': [],
        'all_closed': None,
    }
    view.set_dataset(ds_unavail)
    assert not view.export_fip_closure_btn.isEnabled()
    with pytest.raises(ValueError, match='not available'):
        idata.export_fip_closure_csv(ds_unavail)

    # available -> enabled & deterministic CSV
    ds_ok = _accepted_dataset(5)
    ds_ok['fip_reconciliation'] = {
        'status': 'available',
        'reason': None,
        'basis': 'stored_region_sum_vs_field_total',
        'relative_tolerance': 1e-4,
        'phases': [
            {
                'phase': 'oil',
                'field_key': 'FOIP',
                'region_key': 'ROIP',
                'region_count': 2,
                'field_value': 1250000.0,
                'region_sum': 1200000.0,
                'abs_delta': 50000.0,
                'rel_delta': 0.04,
                'unit': 'SM3',
                'closed': False,
            },
        ],
        'all_closed': False,
    }
    view.set_dataset(ds_ok)
    assert view.export_fip_closure_btn.isEnabled()

    out = view.export_fip_closure_csv(tmp_path / 'fip_closure.csv')
    lines = out.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'phase,field_key,region_key,region_count,field_value,region_sum,abs_delta,rel_delta,unit,closed'
    assert lines[1] == 'oil,FOIP,ROIP,2,1250000,1200000,50000,0.04,SM3,false'

    view.clear('Cleared')
    assert not view.export_fip_closure_btn.isEnabled()


# --- M3.9: Deck consistency checks tab, banner, and CSV export (#209) ---

def test_native_init_qc_view_deck_checks_tab_banner_and_csv_export(qtbot, tmp_path):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    assert not view.export_deck_checks_btn.isEnabled()

    # Older Core omits deck_checks -> graceful message, no banner, button disabled
    ds_old = _accepted_dataset(5)
    ds_old.pop('deck_checks', None)
    view.set_dataset(ds_old)
    assert 'DECK CONSISTENCY CHECK FAILURES' not in view.notice_label.text()
    assert not view.export_deck_checks_btn.isEnabled()
    assert _init_tree_rows(view.deck_checks_table) == [
        ['—', 'Deck checks', 'not provided', 'not provided by this Core version'],
    ]
    with pytest.raises(ValueError, match='not provided'):
        idata.export_deck_checks_csv(ds_old)

    # not_available -> graceful message, button disabled
    ds_unavail = _accepted_dataset(5)
    ds_unavail['deck_checks'] = {
        'status': 'not_available',
        'reason': 'unavailable',
        'counts': {'pass': 0, 'warn': 0, 'fail': 0},
        'checks': [],
    }
    view.set_dataset(ds_unavail)
    assert not view.export_deck_checks_btn.isEnabled()
    assert _init_tree_rows(view.deck_checks_table) == [
        ['—', 'Deck checks', 'not_available', 'unavailable'],
    ]
    with pytest.raises(ValueError, match='not available'):
        idata.export_deck_checks_csv(ds_unavail)

    # available with failure -> prominent banner, table populated, CSV exported
    ds_fail = _accepted_dataset(5)
    ds_fail['deck_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 1},
        'checks': [
            {'area': 'components', 'check': 'components_approved', 'status': 'pass', 'detail': 'all 4 approved'},
            {'area': 'fip', 'check': 'fip_non_negative', 'status': 'fail', 'detail': 'negative value(s): Field FOIP=-10'},
        ],
    }
    view.set_dataset(ds_fail)
    assert 'DECK CONSISTENCY CHECK FAILURES · ' in view.notice_label.text()
    assert view.export_deck_checks_btn.isEnabled()
    assert _init_tree_rows(view.deck_checks_table) == [
        ['components', 'components_approved', 'pass', 'all 4 approved'],
        ['fip', 'fip_non_negative', 'fail', 'negative value(s): Field FOIP=-10'],
    ]

    out = view.export_deck_checks_csv(tmp_path / 'deck_checks.csv')
    lines = out.read_text(encoding='utf-8').splitlines()
    assert lines[0] == 'area,check,status,detail'
    assert lines[1] == 'components,components_approved,pass,all 4 approved'
    assert lines[2] == 'fip,fip_non_negative,fail,negative value(s): Field FOIP=-10'

    view.clear('Cleared')
    assert view.deck_checks_table.topLevelItemCount() == 0
    assert not view.export_deck_checks_btn.isEnabled()





