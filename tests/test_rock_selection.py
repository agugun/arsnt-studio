"""Native selector evidence from actual Core #491 CLI, plus old and malformed responses."""
import gzip
import json
from pathlib import Path
import sqlite3

import pytest

from arsnt_studio import rock_data, rock_selection_data as selection, rock_pore_volume_data as pv
from arsnt_studio.rock_view import RockStoredView
from test_backend import core_contract, fake_core
from arsnt_studio.backend import StudyReader

FIX = Path(__file__).parent / 'fixtures'


def data(name):
    with gzip.open(FIX/f'rock-selector-{name}.json.gz', 'rt') as f:
        return rock_data.parse_dataset(f.read(), 0, 1)


@pytest.mark.parametrize('name,selector,basis,state,missing,unused', [
    ('default', 'PVTNUM', 'default_pvtnum', 'not_determined', None, None),
    ('explicit-pvt', 'PVTNUM', 'res_spec_rock_regions', 'not_determined', None, None),
    ('constant', 'ROCKNUM', 'res_spec_rock_regions', 'evaluated', [2], [1]),
    ('complete', 'ROCKNUM', 'res_spec_rock_regions', 'evaluated', [], [3]),
    ('gap', 'ROCKNUM', 'res_spec_rock_regions', 'evaluated', [2], []),
    ('absent', 'ROCKNUM', 'res_spec_rock_regions', 'evaluated', None, None),
    ('refused', 'ROCKNUM', 'res_spec_rock_regions', 'not_evaluated', None, None),
    ('unavailable', 'ROCKNUM', 'res_spec_rock_regions', 'not_evaluated', None, None),
    ('imported', 'ROCKNUM', 'imported_deck_rockopts', 'not_evaluated', None, None),
])
def test_actual_cli_evidence(name, selector, basis, state, missing, unused):
    d = data(name)
    p = selection.project(d)
    b = p['block']
    assert b['stored_selector'] == selector
    assert b['provenance']['basis'] == basis
    c = b['coverage']
    assert c['state'] == state
    assert (c['value_coverage'] or {}).get('missing_records') == missing
    assert (c['value_coverage'] or {}).get('records_not_referenced') == unused
    assert b['deck_behaviour']['state'] == 'not_determined' and b['rule'] is None
    assert pv.project(d)['selector']['stored_selector'] == selector
    assert d['engineering_eligibility'] == 'not_evaluated'


@pytest.mark.parametrize('fault', ['selector', 'origin', 'record', 'array', 'rule', 'deck', 'values'])
def test_malformed_optional_isolated(fault, qtbot):
    d = data('complete')
    b = d['rock_record_selection_qc']
    if fault == 'selector':
        b['stored_selector'] = 'PVTNUM'
    elif fault == 'origin':
        b['provenance']['basis'] = 'default_pvtnum'
    elif fault == 'record':
        b['coverage']['records'].pop()
    elif fault == 'array':
        b['coverage']['array']['state'] = 'refused'
    elif fault == 'rule':
        b['rule'] = 'invented'
    elif fault == 'deck':
        b['deck_behaviour']['state'] = 'known'
    else:
        b['coverage']['value_coverage']['missing_records'] = [77]
    with pytest.raises(ValueError, match='Invalid ROCK selector evidence'):
        selection.project(d)
    v = RockStoredView()
    qtbot.addWidget(v)
    v._show(d)
    assert v.regional_view.selector.projection is None
    assert 'Invalid ROCK selector evidence' in v.regional_view.selector.status.text()
    assert v.regional_view.pore_volume.projection is not None


def test_old_v1_remains_readable(qtbot):
    with gzip.open(FIX/'rock-pore-volume-v1-first.json.gz', 'rt') as f:
        d = rock_data.parse_dataset(f.read(), 0, 1)
    assert selection.project(d) is None
    v = RockStoredView()
    qtbot.addWidget(v)
    v._show(d)
    r = v.regional_view
    assert 'not supplied' in r.selector.status.text()
    assert 'not supplied' in r.pore_volume.context.text()
    assert r.pore_volume.projection is not None


def test_native_navigation_and_invalidation(qtbot):
    d = data('gap')
    v = RockStoredView()
    qtbot.addWidget(v)
    v.show()
    v._show(d)
    r = v.regional_view
    s = r.selector
    v.tabs.setCurrentWidget(r)
    r.pages.setCurrentWidget(s)
    assert 'ROCKNUM' in s.status.text()
    assert 'Missing ROCK records: 2' in s.details.toPlainText()
    assert 'Actual deck selection is not determined' in r.pore_volume.context.text()
    s.table.selectRow(1)
    assert s.inspect.isEnabled()
    ref = s.projection['rows'][1]['ref']
    s.inspect.click()
    index = v.source_table.selectionModel().selectedRows()[0].row()
    assert v.rows_model.rows[index]['ref'] == ref
    v.invalidate()
    assert s.projection is None and not s.inspect.isEnabled()
    assert not s.details.toPlainText()


@pytest.mark.parametrize('schema', [25, 26, 27, 28, 29])
def test_database_supported_and_contract_matches(workspace, monkeypatch, schema):
    with sqlite3.connect(workspace.database) as con:
        if schema >= 26:
            con.execute("ALTER TABLE res_model_versions ADD COLUMN rock_selector TEXT NOT NULL DEFAULT 'PVTNUM' CHECK(rock_selector IN ('PVTNUM','ROCKNUM'))")
        con.execute(f'PRAGMA user_version={schema}')
    before = workspace.database.read_bytes()
    fake_core(monkeypatch, core_contract(workspace, schema=schema))
    reader = StudyReader(workspace)
    assert reader.list_studies()[0]['name'] == 'SPE1'
    assert reader.inventory_command('SPE1')[0] == '/test/arsnt'
    assert workspace.database.read_bytes() == before


@pytest.mark.parametrize('db_schema,reported', [(25, 26), (26, 25), (26, 27), (27, 26), (25, 27), (27, 25)])
def test_schema_disagreement_refused(workspace, monkeypatch, db_schema, reported):
    with sqlite3.connect(workspace.database) as con:
        con.execute(f'PRAGMA user_version={db_schema}')
    fake_core(monkeypatch, core_contract(workspace, schema=reported))
    before = workspace.database.read_bytes()
    with pytest.raises(ValueError, match='schema disagree'):
        StudyReader(workspace).inventory_command('SPE1')
    assert workspace.database.read_bytes() == before


@pytest.mark.parametrize('declared', [True, False])
def test_transport_requires_declared_field(workspace, monkeypatch, declared):
    from subprocess import CompletedProcess
    from arsnt_studio import backend
    reader = StudyReader(workspace)
    fields = list(rock_data.FIELDS) + ['rock_pore_volume']
    if declared:
        fields.append('rock_record_selection_qc')
    reader.contract = {'commands': {'res qc-data': {'args': '<version_id> --json',
                       'dataset_schema': rock_data.SCHEMA, 'json': fields}}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: 'arsnt-fixture')
    monkeypatch.setattr(backend.subprocess, 'run',
                        lambda *a, **k: CompletedProcess(a, 0, json.dumps(data('complete')), ''))
    actual = reader.read_rock_qc_data(1)
    assert ('rock_record_selection_qc' in actual) == declared
    assert pv.project(actual)['selector']['stored_selector'] == 'ROCKNUM'
