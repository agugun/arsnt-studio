"""Cross-repository Core–Studio v1 QC dataset contract compatibility matrix (#183 / #108).

Verifies all five declared v1 QC dataset readers (`fluid_data`, `rock_data`, `well_data`,
`sim_data`, `init_data`) and their `StudyReader.read_*_qc_data` entry points against Core's
declared `arsnt contract --json` structure:
  - canonical v1 acceptance and additive-field forward compatibility;
  - graceful, explicit refusal when an older Core omits any individual command (without breaking others);
  - strict rejection of unsupported schema versions, boolean versions, and missing required fields;
  - strict positive-integer ID validation before subprocess execution.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from arsnt_studio import fluid_data, init_data, rock_data, sim_data, well_data
from arsnt_studio.backend import Connection, StudyReader


def _canonical_core_v1_contract() -> dict:
    """Schema-29 CLI fixture (49 commands), source-aligned to Core #833; live parity in paired CI."""
    return json.loads((Path(__file__).parent / 'fixtures' / 'contract-1-schema-29.json').read_text())


READER_MATRIX = [
    ('fluid qc-data', fluid_data, 'read_fluid_qc_data'),
    ('res qc-data', rock_data, 'read_rock_qc_data'),
    ('well qc-data', well_data, 'read_well_qc_data'),
    ('results qc-data', sim_data, 'read_sim_qc_data'),
    ('deck qc-data', init_data, 'read_init_qc_data'),
]


@pytest.mark.parametrize('cmd_name,mod,_method', READER_MATRIX)
def test_canonical_v1_contract_accepted_and_forward_compatible(cmd_name, mod, _method):
    contract = _canonical_core_v1_contract()
    mod.check_declaration(contract)

    # Additive future fields in Core's contract must remain compatible without bumping contract version
    extended = copy.deepcopy(contract)
    extended['commands'][cmd_name]['json'].append('future_optional_section')
    extended['commands']['future command'] = {'args': '--json', 'json': ['ok']}
    mod.check_declaration(extended)


@pytest.mark.parametrize('omitted_cmd,omitted_mod,_method', READER_MATRIX)
def test_older_core_omitting_one_command_degrades_gracefully(omitted_cmd, omitted_mod, _method):
    contract = _canonical_core_v1_contract()
    del contract['commands'][omitted_cmd]

    # The omitted reader raises an explicit ValueError
    with pytest.raises(ValueError):
        omitted_mod.check_declaration(contract)

    # All other readers remain unaffected and continue to accept the contract
    for other_cmd, other_mod, _ in READER_MATRIX:
        if other_cmd != omitted_cmd:
            other_mod.check_declaration(contract)


@pytest.mark.parametrize('cmd_name,mod,_method', READER_MATRIX)
@pytest.mark.parametrize('bad_version', [2, 0, '1', True, None])
def test_schema_version_mismatch_rejected_strictly(cmd_name, mod, _method, bad_version):
    contract = _canonical_core_v1_contract()
    contract['commands'][cmd_name]['dataset_schema']['version'] = bad_version
    with pytest.raises(ValueError):
        mod.check_declaration(contract)


@pytest.mark.parametrize('cmd_name,mod,_method', READER_MATRIX)
def test_missing_required_json_field_rejected_strictly(cmd_name, mod, _method):
    contract = _canonical_core_v1_contract()
    contract['commands'][cmd_name]['json'] = ['schema']
    with pytest.raises(ValueError):
        mod.check_declaration(contract)


@pytest.mark.parametrize('_cmd_name,_mod,method_name', READER_MATRIX)
@pytest.mark.parametrize('bad_id', [0, -1, True, False, '1'])
def test_study_reader_rejects_invalid_id_before_subprocess(_cmd_name, _mod, method_name, bad_id, monkeypatch, tmp_path):
    conn = Connection(
        config=tmp_path / 'arsnt.toml',
        database=tmp_path / 'study.db',
        file_store=tmp_path,
        working_dir=tmp_path,
    )
    reader = object.__new__(StudyReader)
    reader.connection = conn
    reader.contract = _canonical_core_v1_contract()

    def _forbid_subprocess(*args, **kwargs):
        raise AssertionError('subprocess.run must not be called for invalid IDs')

    monkeypatch.setattr('arsnt_studio.backend.subprocess.run', _forbid_subprocess)
    fn = getattr(reader, method_name)
    with pytest.raises(ValueError):
        fn(bad_id)


# --- M5.2: Additive v1 diagnostic sections (Core #530/#532/#536; Studio #192/#195/#198/#200) ---

ADDITIVE_DIAGNOSTICS = [
    ('well qc-data', well_data, 'well_checks'),
    ('results qc-data', sim_data, 'numerical_diagnostics'),
    ('results qc-data', sim_data, 'summary_checks'),
    ('deck qc-data', init_data, 'fip_reconciliation'),
    ('deck qc-data', init_data, 'deck_checks'),
]


@pytest.mark.parametrize('cmd_name,mod,additive_key', ADDITIVE_DIAGNOSTICS)
def test_additive_v1_diagnostic_contract_keys_optional_and_accepted(cmd_name, mod, additive_key):
    base = _canonical_core_v1_contract()
    assert additive_key in base['commands'][cmd_name]['json']

    # Older Core without additive key in contract -> still accepted
    without = copy.deepcopy(base)
    without['commands'][cmd_name]['json'] = [
        k for k in without['commands'][cmd_name]['json'] if k != additive_key
    ]
    mod.check_declaration(without)

    # Newer Core declaring additive key in contract -> accepted
    with_key = copy.deepcopy(without)
    with_key['commands'][cmd_name]['json'].append(additive_key)
    mod.check_declaration(with_key)


def test_additive_v1_diagnostics_view_and_csv_compatibility_matrix(qtbot):
    from arsnt_studio.init_view import NativeInitQCView
    from arsnt_studio.sim_view import NativeSimQCView
    from arsnt_studio.well_view import NativeWellQCView
    from tests.test_init_qc import _accepted_dataset
    from tests.test_sim_qc import _done_dataset
    from tests.test_well_qc import _populated_dataset

    # 1. Well QC: well_checks omitted vs present
    w_view = NativeWellQCView()
    qtbot.addWidget(w_view)
    w_old = _populated_dataset(42)
    w_old.pop('well_checks', None)
    well_data.parse_dataset(json.dumps(w_old), 0, 42)
    w_view.set_dataset(w_old)
    assert not w_view.export_checks_btn.isEnabled()
    assert 'not provided by this Core version' in w_view.checks_table.topLevelItem(0).text(4)
    with pytest.raises(ValueError, match='not provided'):
        well_data.export_well_checks_csv(w_old)

    w_new = copy.deepcopy(w_old)
    w_new['well_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 0},
        'checks': [{'area': 'trajectory', 'check': 'md_monotonic', 'well_name': 'P-1', 'status': 'pass', 'detail': 'ok'}],
    }
    well_data.parse_dataset(json.dumps(w_new), 0, 42)
    w_view.set_dataset(w_new)
    assert w_view.export_checks_btn.isEnabled()
    assert 'trajectory,md_monotonic,P-1,pass,ok' in well_data.export_well_checks_csv(w_new)

    # 2. Sim QC: numerical_diagnostics & summary_checks omitted vs present
    s_view = NativeSimQCView()
    qtbot.addWidget(s_view)
    s_old = _done_dataset(7)
    s_old.pop('numerical_diagnostics', None)
    s_old.pop('summary_checks', None)
    sim_data.parse_dataset(json.dumps(s_old), 0, 7)
    s_view.set_dataset(s_old)
    assert not s_view.export_numerical_btn.isEnabled()
    assert not s_view.export_checks_btn.isEnabled()
    assert 'not provided by this Core version' in s_view.numerical_table.topLevelItem(0).text(1)
    assert 'not provided by this Core version' in s_view.checks_table.topLevelItem(0).text(3)
    with pytest.raises(ValueError, match='not provided'):
        sim_data.export_numerical_csv(s_old)
    with pytest.raises(ValueError, match='not provided'):
        sim_data.export_summary_checks_csv(s_old)

    s_new = copy.deepcopy(s_old)
    s_new['numerical_diagnostics'] = {
        'status': 'available',
        'reason': None,
        'total_time_steps': 50,
        'nonlinear_iterations': 120,
        'linear_iterations': 600,
        'failed_time_steps': 0,
        'timestep_cuts': 0,
        'solver_time_s': 12.5,
        'convergence_warnings': [],
    }
    s_new['summary_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 0},
        'checks': [{'vector': 'FPR', 'check': 'pressure_non_negative', 'status': 'pass', 'detail': 'ok'}],
    }
    sim_data.parse_dataset(json.dumps(s_new), 0, 7)
    s_view.set_dataset(s_new)
    assert s_view.export_numerical_btn.isEnabled()
    assert s_view.export_checks_btn.isEnabled()
    assert 'total_time_steps,50' in sim_data.export_numerical_csv(s_new)
    assert 'FPR,pressure_non_negative,pass,ok' in sim_data.export_summary_checks_csv(s_new)

    # 3. Init QC: fip_reconciliation & deck_checks omitted vs present
    i_view = NativeInitQCView()
    qtbot.addWidget(i_view)
    i_old = _accepted_dataset(5)
    i_old.pop('fip_reconciliation', None)
    i_old.pop('deck_checks', None)
    init_data.parse_dataset(json.dumps(i_old), 0, 5)
    i_view.set_dataset(i_old)
    assert not i_view.export_fip_closure_btn.isEnabled()
    assert not i_view.export_deck_checks_btn.isEnabled()
    assert 'not provided by this Core version' in i_view.fip_closure_table.topLevelItem(0).text(1)
    assert 'not provided by this Core version' in i_view.deck_checks_table.topLevelItem(0).text(3)
    with pytest.raises(ValueError, match='not provided'):
        init_data.export_fip_closure_csv(i_old)
    with pytest.raises(ValueError, match='not provided'):
        init_data.export_deck_checks_csv(i_old)

    i_new = copy.deepcopy(i_old)
    i_new['fip_reconciliation'] = {
        'status': 'available',
        'reason': None,
        'basis': 'stored_region_sum_vs_field_total',
        'relative_tolerance': 1e-4,
        'phases': [{
            'phase': 'oil', 'field_key': 'FOIP', 'region_key': 'ROIP', 'region_count': 2,
            'field_value': 1250000.0, 'region_sum': 1250000.0, 'abs_delta': 0.0, 'rel_delta': 0.0,
            'unit': 'SM3', 'closed': True,
        }],
        'all_closed': True,
    }
    i_new['deck_checks'] = {
        'status': 'available',
        'reason': None,
        'counts': {'pass': 1, 'warn': 0, 'fail': 0},
        'checks': [{'area': 'components', 'check': 'components_approved', 'status': 'pass', 'detail': 'ok'}],
    }
    init_data.parse_dataset(json.dumps(i_new), 0, 5)
    i_view.set_dataset(i_new)
    assert i_view.export_fip_closure_btn.isEnabled()
    assert i_view.export_deck_checks_btn.isEnabled()
    assert 'oil,FOIP,ROIP,2,1250000,1250000,0,0,SM3,true' in init_data.export_fip_closure_csv(i_new)
    assert 'components,components_approved,pass,ok' in init_data.export_deck_checks_csv(i_new)


# --- M5.5: Restart state slices command (Core #546/#553; Studio #219/#224) ---

def test_results_state_contract_declared_and_optional_for_older_core():
    from arsnt_studio import sim_state_data

    contract = _canonical_core_v1_contract()
    assert 'results state' in contract['commands']
    sim_state_data.check_state_declaration(contract)

    # Older Core omitting `results state` raises NotDeclared without affecting any QC dataset reader
    older = copy.deepcopy(contract)
    del older['commands']['results state']
    with pytest.raises(sim_state_data.NotDeclared):
        sim_state_data.check_state_declaration(older)
    for _cmd_name, mod, _method in READER_MATRIX:
        mod.check_declaration(older)


# --- M5.10: Fluid review transport commands (Core #580; Studio #234/#237/#241) ---

def test_fluid_review_transport_commands_declared_and_optional_for_older_core():
    from arsnt_studio import fluid_review_data

    contract = _canonical_core_v1_contract()
    assert 'fluid review-data' in contract['commands']
    assert 'fluid review-evidence' in contract['commands']
    fluid_review_data.check_declaration(contract)

    # Older Core omitting either fluid review command raises ValueError without affecting any QC dataset reader
    for omitted in ('fluid review-data', 'fluid review-evidence'):
        older = copy.deepcopy(contract)
        del older['commands'][omitted]
        with pytest.raises(ValueError):
            fluid_review_data.check_declaration(older)
        for _cmd_name, mod, _method in READER_MATRIX:
            mod.check_declaration(older)


# --- M5.18: Fluid review receipt & preflight transport commands (Core #602/#604; Studio #258) ---

def test_fluid_review_receipt_and_preflight_commands_declared():
    contract = _canonical_core_v1_contract()
    cmds = contract['commands']

    for name in ('fluid review-register', 'fluid review-receipt'):
        assert name in cmds
        spec = cmds[name]
        assert spec['dataset_schema'] == {'name': 'arsnt.fluid_review_receipt', 'version': 1}
        assert {'schema', 'version_id', 'review_id', 'inventory_sha256', 'file_id', 'file_sha256'} <= set(spec['json'])

    pre = cmds['fluid review-preflight']
    assert pre['dataset_schema'] == {'name': 'arsnt.fluid_preflight', 'version': 1}
    assert pre['request_schema'] == {'name': 'arsnt.fluid_preflight_request', 'version': 1}
    assert pre['max_request_bytes'] == 262144
    assert pre['max_intents'] == 512
    assert {'schema', 'version_id', 'review_id', 'inventory_sha256', 'receipt', 'blockers'} <= set(pre['json'])


# --- M5.19: Post-M4 results qc-data keys & fluid auto-review (Core #610/#613/#619; Studio #271) ---

def test_post_m4_results_qc_data_keys_and_fluid_auto_review_declared():
    contract = _canonical_core_v1_contract()
    cmds = contract['commands']

    sim_json = set(cmds['results qc-data']['json'])
    assert {'material_balance', 'operational_controls', 'history_alignment'} <= sim_json
    assert 'fluid auto-review' in cmds
    assert {
        'independent_fip',
        'depth_profiles',
        'saturation_distributions',
        'region_references',
        'table_coverage',
        'completions',
    } <= set(cmds['deck qc-data']['json'])


# --- M5.21: Schema 29 Core contract sync (Core #624/#638/#642/#660/#669/#680/#695/#701/#743/#747; Studio #302) ---

def test_schema_29_study_auto_qc_and_init_state_commands_declared():
    contract = _canonical_core_v1_contract()
    assert contract['schema'] == 29
    cmds = contract['commands']

    assert {'schema', 'study', 'statuses', 'components', 'reservoir', 'engineering_acceptance'} <= set(
        cmds['study readiness']['json']
    )
    assert cmds['study adopt']['dataset_schema'] == {'name': 'arsnt.study_adoption', 'version': 1}
    assert {'deck', 'view_sha256', 'files', 'grid', 'unit_system'} <= set(cmds['deck init-state']['json'])

    assert cmds['fluid auto-qc-status']['dataset_schema'] == {'name': 'arsnt.fluid_auto_qc_status', 'version': 1}
    assert cmds['fluid retry-auto-qc']['dataset_schema'] == {'name': 'arsnt.fluid_auto_qc_retry', 'version': 1}
    for kind in ('geo', 'res', 'well'):
        assert cmds[f'{kind} auto-qc-status']['dataset_schema'] == {'name': 'arsnt.model_auto_qc_status', 'version': 1}
        assert cmds[f'{kind} retry-auto-qc']['dataset_schema'] == {'name': 'arsnt.model_auto_qc_retry', 'version': 1}


# --- M5.22: Init auxiliary commands (Core #747/#761/#766; Studio #298/#304/#306/#308) ---

@pytest.mark.parametrize('cmd_name,checker_path', [
    ('deck init-state', 'sim_state_data.deck'),
    ('deck init-zones', 'init_zones_data'),
    ('deck init-mobile-water', 'mobile_water_data'),
])
def test_deck_init_auxiliary_commands_declared_and_optional_for_older_core(cmd_name, checker_path):
    from arsnt_studio import init_zones_data, mobile_water_data, sim_state_data

    def _check(c: dict) -> None:
        if checker_path == 'sim_state_data.deck':
            sim_state_data.check_state_declaration(c, owner='deck')
        elif checker_path == 'init_zones_data':
            init_zones_data.check_zones_declaration(c)
        else:
            mobile_water_data.check_mobile_water_declaration(c)

    contract = _canonical_core_v1_contract()
    assert cmd_name in contract['commands']
    _check(contract)

    # Older Core omitting the auxiliary init command raises NotDeclared without affecting any QC dataset reader
    older = copy.deepcopy(contract)
    del older['commands'][cmd_name]
    with pytest.raises(sim_state_data.NotDeclared):
        _check(older)
    for _cmd_name, mod, _method in READER_MATRIX:
        mod.check_declaration(older)

