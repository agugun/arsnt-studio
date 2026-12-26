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

import pytest

from arsnt_studio import fluid_data, init_data, rock_data, sim_data, well_data
from arsnt_studio.backend import Connection, StudyReader


def _canonical_core_v1_contract() -> dict:
    """Canonical snapshot of Core's declared v1 QC dataset commands (`arsnt contract --json`)."""
    return {
        'contract': 1,
        'schema': 26,
        'commands': {
            'fluid qc-data': {
                'args': '<version_id> --json',
                'dataset_schema': {'name': 'arsnt.fluid_qc_dataset', 'version': 1},
                'json': [
                    'schema', 'revision', 'stored_source_fingerprint', 'tables', 'rule_catalog',
                    'outcomes', 'counts', 'laboratory_matching', 'scope_gaps', 'engineering_eligibility',
                ],
            },
            'res qc-data': {
                'args': '<version_id> --json',
                'dataset_schema': {'name': 'arsnt.rock_qc_dataset', 'version': 1},
                'json': [
                    'schema', 'revision', 'saturation_family', 'grid_cells', 'region_sources',
                    'rocknum_rock_evidence', 'derived_end_points', 'simulator_endpoints', 'rock_pore_volume',
                    'rock_record_selection_qc', 'rock_table_origin', 'stored_source_fingerprint', 'tables',
                    'rule_catalog', 'outcomes', 'counts', 'scope_gaps', 'engineering_eligibility',
                ],
            },
            'well qc-data': {
                'args': '<version_id> --json',
                'dataset_schema': {'name': 'arsnt.well_qc_dataset', 'version': 1},
                'json': [
                    'schema', 'revision', 'stored_source_fingerprint', 'tables', 'well_summaries',
                    'qc_summary', 'counts', 'scope_gaps', 'engineering_eligibility',
                ],
            },
            'results qc-data': {
                'args': '<run_id> --json',
                'dataset_schema': {'name': 'arsnt.sim_qc_dataset', 'version': 1},
                'json': [
                    'schema', 'run', 'deck', 'stored_source_fingerprint', 'summary_vectors',
                    'series', 'log_diagnostics', 'output_artifacts', 'counts', 'scope_gaps',
                    'execution_vs_qc',
                ],
            },
            'deck qc-data': {
                'args': '<deck_id> --json',
                'dataset_schema': {'name': 'arsnt.init_qc_dataset', 'version': 1},
                'json': [
                    'schema', 'deck', 'components', 'stored_source_fingerprint', 'init_view',
                    'init_review', 'counts', 'scope_gaps', 'acceptance_gate',
                ],
            },
        },
    }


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
