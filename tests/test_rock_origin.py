"""Core #492 actual CLI provenance, optional failure isolation, native source links."""
import gzip
import json
from pathlib import Path

import pytest

from arsnt_studio import rock_data as rd, rock_origin_data as origin
from arsnt_studio.rock_view import RockStoredView

FIX = Path(__file__).parent / 'fixtures'


def dataset(name='mixed'):
    with gzip.open(FIX / f'rock-origin-{name}.json.gz', 'rt') as f:
        return rd.parse_dataset(f.read(), 0, 1)


def test_declared_origins():
    d = dataset()
    regions = origin.project(d)['regions']
    assert [v['state'] for v in regions.values()] == ['corey', 'measured_tables', 'corey', 'invalid', 'not_recorded']
    params = regions['integer', '1']['entry']['corey']
    assert len(params) == 10
    assert {p['parameter'] for p in params if p['state'] == 'given'} == {'nw'}
    assert all(p['state'] == 'given' for p in regions['integer', '3']['entry']['corey'])
    assert len(regions['integer', '2']['blanks']) == 2
    assert regions['integer', '2']['entry']['pc_not_given_unmatched'] == [{'table': 'swof', 'sw': .9}]
    assert {v['state'] for v in origin.project(dataset('imported'))['regions'].values()} == {'imported_deck'}


@pytest.mark.parametrize('mutation', ['duplicate', 'missing', 'bad-default', 'bad-ref', 'nonzero-ref', 'bad-label', 'unknown', 'bad-population'])
def test_optional_failure_isolation(mutation):
    d = dataset()
    entries = d['rock_table_origin']
    measured = entries[1]
    if mutation == 'duplicate':
        entries.append(measured)
    elif mutation == 'missing':
        entries.pop(1)
    elif mutation == 'bad-default':
        entries[0]['corey'][0]['default']['value'] = '999'
    elif mutation == 'bad-ref':
        measured['pc_not_given'][0]['key'][1]['value'] = '3'
    elif mutation == 'nonzero-ref':
        measured['pc_not_given'][0]['key'][-1]['value'] = '0.8'
    elif mutation == 'bad-label':
        measured['source']['state'] = 'invented'
    elif mutation == 'unknown':
        measured['satnum']['value'] = '99'
    else:
        d['rock_table_origin'] = {}
    p = origin.project(d)
    r = p['regions']
    assert r['integer', '3']['state'] == ('refused' if mutation == 'bad-population' else 'corey')
    assert r['integer', '1' if mutation == 'bad-default' else '2']['state'] == 'refused'
    assert r['integer', '2']['rows']


def test_old_core_and_pc_plot():
    d = dataset()
    source = next(t for t in d['tables'] if t['table'] == 'swof')
    rows = [r for r in source['rows'] if r['values']['satnum']['number'] == 2]
    fig = rd.figure(source, rows, ['pcow'], provenance=origin.project(d))
    assert len(fig['data']) == 2
    blank = next(t for t in fig['data'] if 'not given' in t['name'])
    supplied = next(t for t in fig['data'] if 'Table-supplied' in t['name'])
    assert blank['x'] == [.2] and blank['y'] == [0]
    assert blank['mode'] == 'markers' and blank['marker']['symbol'] == 'diamond'
    assert supplied['x'] == [.5, .8] and supplied['y'][0] == 0
    assert supplied['mode'] == 'markers'
    del d['rock_table_origin']
    p = origin.project(d)
    assert not p['supplied']
    assert all(v['state'] == 'unavailable' for v in p['regions'].values())
    assert rd.figure(source, rows, ['pcow'], provenance=p)['data'][0]['x'] == [.2,.5,.8]


def test_native_provenance_navigation(qtbot):
    v = RockStoredView()
    qtbot.addWidget(v)
    v._show(dataset())
    o = v.origin_view
    assert o.parameter_model.rowCount() == 10
    o.region.setCurrentIndex(1)
    assert o.omission_model.rowCount() == 3
    o.omissions.selectRow(2)
    assert not o.inspect_omission.isEnabled()
    o.omissions.selectRow(0)
    assert o.inspect_omission.isEnabled()
    ref = o._omission_refs[0]
    o.inspect_omission.click()
    row = v.source_table.selectionModel().selectedRows()[0].row()
    assert v.rows_model.rows[row]['ref'] == ref
    assert 'stored zero' in v.rows_model.data(v.rows_model.index(row, v.rows_model.columnCount()-1))
    o.region.setCurrentIndex(3)
    assert o.parameter_model.rowCount() == 0 and o.omission_model.rowCount() == 0
    v._clear()
    assert o.projection is None and not o.inspect_omission.isEnabled()


@pytest.mark.parametrize('declared', [True, False])
def test_transport_requires_declaration(workspace, monkeypatch, declared):
    from subprocess import CompletedProcess
    from arsnt_studio import backend
    reader = backend.StudyReader(workspace)
    fields = list(rd.FIELDS)
    if declared:
        fields.append('rock_table_origin')
    reader.contract = {'commands': {'res qc-data': {'args': '<version_id> --json',
                       'dataset_schema': rd.SCHEMA, 'json': fields}}}
    monkeypatch.setattr(reader, '_verified_cli', lambda: 'arsnt-fixture')
    monkeypatch.setattr(backend.subprocess, 'run',
                        lambda *a, **k: CompletedProcess(a, 0, json.dumps(dataset()), ''))
    actual = reader.read_rock_qc_data(1)
    assert origin.project(actual)['supplied'] == declared
