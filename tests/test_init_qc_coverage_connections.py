"""#281: Core's table coverage (agugun/arsnt#638) and well connections (#642) in NativeInitQCView, as Core gives them:
no colour, no verdict. Synthetic payloads in the shapes Core's arsnt/deck/init_view.py writes."""
from __future__ import annotations

import csv
import io
import json

import pytest
from PySide6.QtCore import Qt

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc import _accepted_dataset
from tests.test_init_qc_views import _full


def _value(v, lo, hi, cmin, cmax, below=0, above=0):
    return {'value': v, 'status': 'evaluated', 'table_min': lo, 'table_max': hi, 'cells': 10, 'pore_volume': 1000.0,
            'cell_min': cmin, 'cell_max': cmax, 'below_cells': below, 'below_pore_volume': 100.0 * below,
            'above_cells': above, 'above_pore_volume': 100.0 * above, 'non_finite': 0}


def _coverage(scaling=False) -> dict:
    sat = ({'array': 'SATNUM', 'written': True, 'note': None, 'status': 'evaluated', 'tables': [
        {'table': 'swof', 'column': 'sw', 'quantity': 'SWAT', 'status': 'evaluated',
         'values': [_value(1, 0.2, 1.0, 0.1, 1.0, below=2)]},
        {'table': 'sof3', 'column': 'so', 'quantity': 'SOIL', 'status': 'evaluated',
         'values': [{'value': 1, 'cells': 10, 'status': 'not_evaluated',
                     'reason': 'no sof3 for SATNUM 1 (see region_references)'}]}]}
           if not scaling else
           {'array': 'SATNUM', 'written': True, 'note': None, 'status': 'not_evaluated', 'tables': [],
            'reason': "end-point scaling is on (ENDSCALE): Flow rescales the saturation tables per cell"})
    return {
        'status': 'available', 'pore_volume': 'RPORV', 'judged': False,
        'endpoint_scaling': {'on': scaling, 'arrays': ['SWL'] if scaling else []}, 'units': {'pressure': 'BARSA'},
        'arrays': [
            {'array': 'PVTNUM', 'written': True, 'note': None, 'status': 'evaluated', 'tables': [
                {'table': 'pvto', 'column': 'pressure', 'quantity': 'PRESSURE', 'status': 'evaluated',
                 'values': [_value(1, 100.0, 250.0, 90.0, 240.0, below=1), _value(2, 100.0, 400.0, 150.0, 300.0)]},
                {'table': 'pvtg', 'column': 'rv', 'quantity': 'RV', 'status': 'not_evaluated', 'values': [],
                 'reason': 'the restart file has no RV at report step 0'}]},
            sat,
        ],
        'not_applicable': [{'array': 'PVTNUM', 'table': 'pvtw', 'values': [1, 2],
                            'reason': 'one reference pressure and a compressibility: no pressure range to span'}],
    }


def _conn(i, j, k, flags=(), **extra):
    row = {'i': i, 'j': j, 'k': k, 'state': 'OPEN', 'in_schedule': True, 'cf': 12.5, 'connection_depth': 2010.0,
           'active': True, 'cell_depth': 2010.0, 'eqlnum': 1, 'owc_depth': 2030.0, 'goc_depth': 1990.0,
           'below_owc_by': -20.0, 'above_goc_by': -20.0, 'swat': 0.2, 'sgas': 0.0, 'flags': list(flags)}
    row.update(extra)
    return row


def _completions() -> dict:
    return {
        'status': 'available', 'judged': False, 'unit_system': 'METRIC', 'units': {'depth': 'M', 'cf': 'CPM3/D/B'},
        'report_steps': 3,
        'wells': [
            {'well': 'PROD', 'defined_step': 0, 'defined_date': '2026-01-01', 'connections_step': 0,
             'connections_date': '2026-01-01', 'compdat_step': 0, 'note': None,
             'connections': [_conn(1, 1, 1), _conn(1, 1, 2, ['connected_twice']),
                             _conn(1, 1, 3, ['inactive_cell', 'not_in_schedule'], in_schedule=False, active=False,
                                   state=None, cf=None, connection_depth=None, cell_depth=None, eqlnum=None,
                                   below_owc_by=None, above_goc_by=None, swat=None, sgas=None)],
             'repeated_cells': [{'i': 1, 'j': 1, 'k': 2, 'records': [{'record': 1, 'cf_typed': 0.0},
                                                                    {'record': 2, 'cf_typed': 5.0}]}],
             'not_evaluated_records': []},
            {'well': 'INJ', 'defined_step': 0, 'defined_date': '2026-01-01', 'connections_step': 2,
             'connections_date': '2026-03-01', 'compdat_step': 2, 'note': None,
             'connections': [_conn(5, 5, 4, ['below_owc'], below_owc_by=5.0, cell_depth=2035.0, swat=1.0)],
             'repeated_cells': [], 'not_evaluated_records': [
                 {'well': 'INJ*', 'step': 2, 'reason': 'names wells by a pattern or a well list: not expanded'}]},
            {'well': 'LATE', 'defined_step': 1, 'defined_date': '2026-02-01', 'connections_step': None,
             'connections_date': None, 'compdat_step': None,
             'note': "OPM's Schedule gives it no connection at any report step", 'connections': [],
             'repeated_cells': [], 'not_evaluated_records': []},
        ],
        'flags': {'connected_twice': 1, 'inactive_cell': 1, 'not_in_schedule': 1, 'below_owc': 1},
    }


def _ds(scaling=False) -> dict:
    ds = _full()
    ds['table_coverage'] = _coverage(scaling)
    ds['completions'] = _completions()
    return ds


def _parse(ds: dict) -> dict:
    return idata.parse_dataset(json.dumps(ds), 0, ds['deck']['id'])


def _cells(tree, row: int) -> list[str]:
    item = tree.topLevelItem(row)
    return [item.text(c) for c in range(tree.columnCount())]


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


# --- reader ---

def test_the_reader_takes_both_blocks_and_an_older_core_without_them():
    ds = _parse(_ds())
    assert ds['table_coverage']['status'] == 'available' and ds['completions']['status'] == 'available'
    assert 'completions' not in _parse(_accepted_dataset())


@pytest.mark.parametrize('break_it', [
    lambda d: d.update(table_coverage=[]),
    lambda d: d['table_coverage'].update(arrays={}),
    lambda d: d['table_coverage']['arrays'][0]['tables'][0].update(values=None),
    lambda d: d['table_coverage']['arrays'][0]['tables'][0]['values'][0].update(value='1'),
    lambda d: d['table_coverage']['arrays'][0]['tables'][0]['values'][0].update(cell_min='low'),
    lambda d: d['completions'].update(wells={}),
    lambda d: d['completions']['wells'][0]['connections'][0].update(i=1.0),
    lambda d: d['completions']['wells'][0]['connections'][0].update(flags='inactive_cell'),
    lambda d: d['completions']['wells'][0]['connections'][0].update(cf='12'),
    lambda d: d['completions'].update(flags={'below_owc': '1'}),
])
def test_the_reader_refuses_a_block_of_the_wrong_shape(break_it):
    ds = _ds()
    break_it(ds)
    with pytest.raises(ValueError, match='Invalid or unsupported initialization QA/QC'):
        _parse(ds)


# --- rows, notes and the chart ---

def test_coverage_rows_say_not_tested_never_covered():
    rows = idata.coverage_rows(_ds())
    got = [(r['array'], r['table'], r['column'], r['value'], r['status']) for r in rows]
    assert got == [('PVTNUM', 'pvto', 'pressure', 1, 'evaluated'), ('PVTNUM', 'pvto', 'pressure', 2, 'evaluated'),
                   ('PVTNUM', 'pvtg', 'rv', None, 'not tested'), ('SATNUM', 'swof', 'sw', 1, 'evaluated'),
                   ('SATNUM', 'sof3', 'so', 1, 'not tested')]
    assert rows[0]['below_cells'] == 1 and rows[0]['below_pore_volume'] == 100.0
    assert 'no RV at report step 0' in rows[2]['reason']
    scaled = idata.coverage_rows(_ds(scaling=True))
    assert scaled[-1]['array'] == 'SATNUM' and scaled[-1]['status'] == 'not tested'
    assert 'end-point scaling is on' in scaled[-1]['reason']


def test_coverage_notes_give_scaling_and_the_tables_with_no_range():
    assert idata.coverage_notes(_ds())[0] == 'End-point scaling: off (end-point arrays in the INIT: none)'
    assert idata.coverage_notes(_ds(scaling=True))[0] == 'End-point scaling: on (end-point arrays in the INIT: SWL)'
    ds = _ds()
    ds['table_coverage']['endpoint_scaling']['on'] = None
    assert 'cannot be told' in idata.coverage_notes(ds)[0]
    assert idata.coverage_notes(ds)[1].startswith('pvtw (PVTNUM 1, 2): not applicable, one reference pressure')
    ds['table_coverage']['arrays'][1].update(written=False, note='not in the INIT file: every active cell counts as '
                                                                 'region 1, as Flow reads a deck without it')
    assert idata.coverage_notes(ds)[1] == ('SATNUM: not in the INIT file: every active cell counts as region 1, as '
                                           'Flow reads a deck without it')


def test_the_range_chart_puts_each_value_s_table_and_cells_side_by_side():
    ds = _ds()
    assert idata.coverage_choices(ds) == [('PVTNUM', 'pvto', 'pressure'), ('SATNUM', 'swof', 'sw')]
    fig = idata.coverage_figure(ds, 'PVTNUM', 'pvto', 'pressure')
    spans = {(t['meta']['value'], t['meta']['range']): t['x'] for t in fig['data']}
    assert spans == {(1, 'Table range'): [100.0, 250.0], (1, 'Cells range'): [90.0, 240.0],
                     (2, 'Table range'): [100.0, 400.0], (2, 'Cells range'): [150.0, 300.0]}
    assert {t['line']['color'] for t in fig['data']} == {'#7F7F7F', '#1F77B4'}       # one colour per range, no verdict
    assert fig['layout']['yaxis']['ticktext'] == ['PVTNUM 1', 'PVTNUM 2']
    assert fig['layout']['xaxis']['title']['text'] == 'pressure (BARSA)'
    assert idata.coverage_figure(ds, 'SATNUM', 'swof', 'sw')['layout']['xaxis']['title']['text'] == 'sw'
    assert idata.coverage_figure(ds, 'PVTNUM', 'pvtg', 'rv') is None


def test_connection_rows_wells_repeats_and_records():
    ds = _ds()
    rows = idata.connection_rows(ds)
    assert [(r['well'], r['i'], r['j'], r['k']) for r in rows] == [
        ('PROD', 1, 1, 1), ('PROD', 1, 1, 2), ('PROD', 1, 1, 3), ('INJ', 5, 5, 4)]
    assert [r['k'] for r in idata.connection_rows(ds, only_flagged=True)] == [2, 3, 4]
    wells = {w['well']: w for w in idata.well_rows(ds)}
    assert wells['INJ']['connections_step'] == 2 and wells['LATE']['connections'] == 0
    assert 'no connection at any report step' in wells['LATE']['note']
    assert idata.repeated_cell_rows(ds) == [{'well': 'PROD', 'i': 1, 'j': 1, 'k': 2,
                                             'records': 'record 1: CF 0.0; record 2: CF 5.0'}]
    assert idata.unexpanded_records(ds)[0]['well'] == 'INJ*'
    text = idata.flag_counts_text(ds)
    assert 'below_owc: 1' in text and 'not judged' in text and 'depth M' in text


# --- exports ---

def test_the_two_exports():
    ds = _ds()
    cov = _rows(idata.export_coverage_csv(ds))
    assert len(cov) == 5 and cov[0]['table_min'] == '100' and cov[2]['status'] == 'not tested'
    conns = _rows(idata.export_connections_csv(ds))
    assert len(conns) == 4 and conns[2]['in_schedule'] == 'false'
    assert conns[2]['flags'] == 'inactive_cell not_in_schedule'
    assert conns[2]['cf'] == ''
    for export in (idata.export_coverage_csv, idata.export_connections_csv):
        with pytest.raises(ValueError, match='not_provided'):
            export(_accepted_dataset())


# --- the view ---

def test_the_view_shows_coverage_and_connections_without_colour(qtbot, tmp_path):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.resize(1200, 900)
    view.set_dataset(_parse(_ds()))
    assert view.coverage_combo.count() == 2 and view.coverage_combo.currentData() == ('PVTNUM', 'pvto', 'pressure')
    assert 'End-point scaling: off' in view.coverage_notes.text() and 'pvtw' in view.coverage_notes.text()
    assert view.coverage_canvas._figure is not None and view.coverage_canvas._subplots
    view.coverage_combo.setCurrentIndex(1)
    assert view.coverage_canvas._figure['data'][0]['meta']['array'] == 'SATNUM'
    cov = view.coverage_table
    assert cov.topLevelItemCount() == 5 and _cells(cov, 2)[15] == 'not tested'
    assert _cells(cov, 0)[:4] == ['PVTNUM', 'pvto', 'pressure', '1'] and _cells(cov, 0)[10] == '1'
    conns = view.connections_table
    assert conns.topLevelItemCount() == 4 and _cells(conns, 2)[15] == 'inactive_cell, not_in_schedule'
    assert _cells(conns, 0)[15] == '—'
    view.only_flagged_check.setChecked(True)
    assert conns.topLevelItemCount() == 3
    view.only_flagged_check.setChecked(False)
    assert conns.topLevelItemCount() == 4
    for tree in (cov, conns):                                         # D4: no colour, no bold
        for r in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(r)
            for c in range(tree.columnCount()):
                assert not item.font(c).bold() and item.foreground(c).style() == Qt.NoBrush
    assert view.wells_table.topLevelItemCount() == 3 and view.repeated_cells_table.topLevelItemCount() == 1
    assert view.unexpanded_table.topLevelItemCount() == 1
    assert 'below_owc: 1' in view.connection_flags_label.text()
    for btn, export in ((view.export_coverage_btn, view.export_coverage_csv),
                        (view.export_connections_btn, view.export_connections_csv)):
        assert btn.isEnabled()
        assert export(tmp_path / f'{btn.text()[:8]}.csv').read_text(encoding='utf-8').count('\n') > 1
    view.clear()
    assert view.coverage_combo.count() == 0 and view.connections_table.topLevelItemCount() == 0
    assert not view.export_connections_btn.isEnabled() and view.connection_flags_label.text() == ''


def test_an_older_core_and_blocks_core_could_not_make(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.set_dataset(_parse(_accepted_dataset()))
    for tree in (view.coverage_table, view.connections_table):
        assert tree.topLevelItemCount() == 1 and idata.NOT_PROVIDED in ' '.join(_cells(tree, 0))
    assert view.coverage_combo.count() == 0 and idata.NOT_PROVIDED in view.coverage_notes.text()
    assert idata.NOT_PROVIDED in view.connection_flags_label.text()
    assert not view.export_coverage_btn.isEnabled()

    ds = _ds()
    ds['completions'] = {'status': 'not_available', 'reason': 'opm.io is not installed'}
    ds['table_coverage'] = {'status': 'not_available', 'reason': 'the INIT file has no PORV, so no active cells'}
    view.set_dataset(_parse(ds))
    assert 'not_available: opm.io is not installed' in ' '.join(_cells(view.connections_table, 0))
    assert 'no PORV' in ' '.join(_cells(view.coverage_table, 0))
    assert view.wells_table.topLevelItemCount() == 0


def test_scaling_on_leaves_saturations_untested_in_the_view(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.set_dataset(_parse(_ds(scaling=True)))
    assert view.coverage_combo.count() == 1
    last = view.coverage_table.topLevelItemCount() - 1
    assert _cells(view.coverage_table, last)[0] == 'SATNUM' and _cells(view.coverage_table, last)[15] == 'not tested'
