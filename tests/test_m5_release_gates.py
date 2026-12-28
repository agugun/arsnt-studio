"""M5 release-gate verification suite (#229 / #108).

Automated, offline-runnable checks for the cross-repository v1.3.0 release gates:
  1. Schema 25/26/27 capability negotiation and strict refusal of unsupported/mismatched/pending schemas.
  2. Preservation of Remaster and ResInsight handoff command declarations in the Core contract.
  3. Approval-gate, failed-run, and stale-acceptance isolation across native QC views.
  4. Packaging, license metadata, retired-asset absence, and lightweight import hygiene.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from arsnt_studio.backend import SUPPORTED_SCHEMAS, Connection, parse_contract

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACT_FIXTURE = REPO_ROOT / 'tests' / 'fixtures' / 'contract-1-schema-27.json'


def _contract_for(conn: Connection, *, core_schema: int = 27, ws_schema: int = 27, state: str = 'current') -> dict:
    data = json.loads(CONTRACT_FIXTURE.read_text(encoding='utf-8'))
    data['schema'] = core_schema
    data['workspace'] = {
        'config': str(conn.config),
        'database': str(conn.database),
        'schema': ws_schema,
        'schema_by': '1.2.1',
        'pending': [] if state == 'current' else ['migration_pending'],
        'state': state,
        'message': f'{conn.database} state={state} schema={ws_schema}',
    }
    return data


def _conn(tmp_path: Path) -> Connection:
    cfg = tmp_path / 'arsnt.toml'
    cfg.write_text('dummy = true\n', encoding='utf-8')
    db = tmp_path / 'opm.db'
    db.write_bytes(b'')
    return Connection(config=cfg, database=db, file_store=tmp_path, working_dir=tmp_path)


# --- 1. Schema 25/26/27 capability negotiation & strict refusal ---

@pytest.mark.parametrize('schema', sorted(SUPPORTED_SCHEMAS))
def test_m5_supported_schemas_25_26_27_accepted_when_current(tmp_path, schema):
    conn = _conn(tmp_path)
    payload = _contract_for(conn, core_schema=schema, ws_schema=schema, state='current')
    parsed = parse_contract(json.dumps(payload), 0, conn)
    assert parsed['contract'] == 1
    assert parsed['schema'] == schema
    assert parsed['workspace']['state'] == 'current'


@pytest.mark.parametrize('bad_schema', [24, 28, 99])
def test_m5_unsupported_schemas_refused_strictly(tmp_path, bad_schema):
    conn = _conn(tmp_path)
    payload = _contract_for(conn, core_schema=bad_schema, ws_schema=bad_schema, state='current')
    with pytest.raises(ValueError):
        parse_contract(json.dumps(payload), 0, conn)


def test_m5_database_mismatch_contract_mismatch_and_pending_upgrade_refused(tmp_path):
    conn = _conn(tmp_path)

    # Different database path reported by Core -> refused
    other_db = _contract_for(conn, core_schema=27, ws_schema=27, state='current')
    other_db['workspace']['database'] = str(tmp_path / 'other.db')
    with pytest.raises(ValueError, match='different database'):
        parse_contract(json.dumps(other_db), 0, conn)

    # Unsupported contract version (e.g. 2) -> refused
    bad_contract = _contract_for(conn, core_schema=27, ws_schema=27, state='current')
    bad_contract['contract'] = 2
    with pytest.raises(ValueError, match='contract'):
        parse_contract(json.dumps(bad_contract), 0, conn)

    # Pending upgrade (returncode 2 / state='upgrade') -> refused
    pending = _contract_for(conn, core_schema=27, ws_schema=26, state='upgrade')
    with pytest.raises(ValueError):
        parse_contract(json.dumps(pending), 2, conn)

    # Newer database (state='newer') -> refused
    newer = _contract_for(conn, core_schema=27, ws_schema=28, state='newer')
    with pytest.raises(ValueError):
        parse_contract(json.dumps(newer), 2, conn)


# --- 2. Remaster & ResInsight handoff preservation ---

def test_m5_remaster_and_resinsight_handoff_preserved_in_contract():
    contract = json.loads(CONTRACT_FIXTURE.read_text(encoding='utf-8'))
    cmds = contract['commands']

    # ResInsight handoff
    ro = cmds['results open']
    assert '--dry-run' in ro['args']
    assert {'ok', 'spoken_summary'} <= set(ro['json'])
    assert '0' in ro['exit'] and '2' in ro['exit']

    # Remaster & projects handoff
    for name in ('remaster run', 'remaster status', 'remaster list', 'remaster remove', 'projects'):
        assert name in cmds, f'Missing preserved handoff command: {name}'
        assert isinstance(cmds[name].get('json'), list)


# --- 3. Approval-gate, failed-run & stale-acceptance isolation ---

def test_m5_approval_failed_run_and_stale_acceptance_isolation(qtbot):
    from arsnt_studio.init_view import NativeInitQCView
    from arsnt_studio.sim_view import NativeSimQCView
    from arsnt_studio.well_view import NativeWellQCView
    from tests.test_init_qc import _stale_missing_dataset
    from tests.test_sim_qc import _failed_empty_dataset
    from tests.test_well_qc import _populated_dataset

    # Failed simulation run stays separated from engineering QC
    sim_view = NativeSimQCView()
    qtbot.addWidget(sim_view)
    sim_view.set_dataset(_failed_empty_dataset(8))
    assert 'execution: failed (rc=1)' in sim_view.header_label.text()
    assert 'QC not evaluated' in sim_view.notice_label.text()

    # Stale init acceptance surfaces prominent banner and preserves human-acceptance notice
    init_view = NativeInitQCView()
    qtbot.addWidget(init_view)
    init_view.set_dataset(_stale_missing_dataset(6))
    assert 'STALE ACCEPTANCE' in init_view.notice_label.text()
    assert 'human acceptance required' in init_view.notice_label.text()

    # Well QC view preserves read-only / human approval notice
    well_view = NativeWellQCView()
    qtbot.addWidget(well_view)
    well_view.set_dataset(_populated_dataset(42))
    assert 'human approval still required' in well_view.notice_label.text()


# --- 4. Packaging, licensing & lightweight import hygiene ---

def test_m5_packaging_license_and_retired_asset_hygiene():
    pyproject = (REPO_ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    assert 'GPL-3.0-or-later' in pyproject
    assert (REPO_ROOT / 'LICENSE').is_file()

    # No retired Troll West screenshots or assets in repository
    assets_dir = REPO_ROOT / 'docs' / 'assets'
    if assets_dir.is_dir():
        for p in assets_dir.rglob('*'):
            assert 'troll' not in p.name.lower(), f'Retired asset found: {p}'

    # All native QC data modules import cleanly (pure stdlib; no numpy/pandas requirement)
    from arsnt_studio import fluid_data, fluid_review_data, init_data, rock_data, sim_data, sim_state_data, well_data

    for mod in (fluid_data, fluid_review_data, rock_data, well_data, sim_data, init_data, sim_state_data):
        assert mod is not None
