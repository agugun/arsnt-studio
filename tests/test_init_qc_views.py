"""#277: Core's fluid in place from the cells (agugun/arsnt#608), depth profiles (#609), region references (#618)
and view currency (#622), drawn in NativeInitQCView as Core gives them. Synthetic payloads in the shapes Core's
arsnt/deck/init_view.py writes."""
from __future__ import annotations

import copy
import csv
import io
import json

import pytest

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc import _accepted_dataset

BASIS = {
    'pore_volume': "RPORV: Flow's pore volume at the cell's pressure",
    'formation_volume_factors': "Flow's per-cell values at report step 0",
    'oil_saturation': '1 - SWAT - SGAS',
    'pvt_evaluation': "not evaluated: Flow's formation volume factors are used, not Core's own (#608 D2)",
    'judged': False,
}


def _row(component, vector, unit, core, flow, **extra):
    d = None if core is None or flow is None else core - flow
    return {'component': component, 'sums': 'PV·…', 'flow_vector': vector, 'unit': unit, 'missing': [],
            'status': 'evaluated', 'core': core, 'flow': flow, 'abs_delta': d,
            'rel_delta': None if d is None or flow == 0 else d / abs(flow), 'flow_zero': None if d is None else flow == 0,
            **extra}


def _independent_fip() -> dict:
    return {
        'status': 'available', 'basis': BASIS, 'cells': 300, 'fvf_arrays': ['1OVERBO', '1OVERBG', '1OVERBW'],
        'field': [
            _row('oil_liquid', 'FOIPL', 'SM3', 1000.0, 990.0),
            _row('oil_vaporized', 'FOIPG', 'SM3', 0.0, 0.0),
            _row('gas_total', 'FGIP', 'SM3', 5.0e5, 5.0e5),
            {**_row('water', 'FWIP', 'SM3', None, 800.0), 'status': 'not_evaluated', 'missing': ['BW'],
             'reason': 'the restart file has no BW'},
        ],
        'regions': [
            {'region': 1, 'components': [
                {'component': 'oil_liquid', 'flow_vector': 'ROIPL:1', 'status': 'evaluated', 'core': 600.0,
                 'flow': 595.0, 'abs_delta': 5.0, 'rel_delta': 5.0 / 595.0, 'flow_zero': False}]},
            {'region': 2, 'components': [
                {'component': 'oil_liquid', 'flow_vector': 'ROIPL:2', 'status': 'evaluated', 'core': 400.0,
                 'flow': 395.0, 'abs_delta': 5.0, 'rel_delta': 5.0 / 395.0, 'flow_zero': False}]},
        ],
    }


def _stats(lo, hi, mean):
    return {'min': lo, 'max': hi, 'pv_mean': mean, 'non_finite': 0}


def _depth_profiles() -> dict:
    def bins(top):
        return [{'top': top + 10.0 * i, 'bottom': top + 10.0 * (i + 1), 'cells': 10, 'pore_volume': 1000.0,
                 'PRESSURE': _stats(250.0 + i, 252.0 + i, 251.0 + i), 'SWAT': _stats(0.2, 0.3 + 0.2 * i, 0.25 + 0.2 * i),
                 'SGAS': _stats(0.0, 0.1, 0.05), 'SOIL': _stats(0.5, 0.7, 0.6)} for i in range(3)]
    return {
        'status': 'available', 'pore_volume': 'RPORV', 'quantities': ['PRESSURE', 'SWAT', 'SGAS', 'SOIL'],
        'units': {'pressure': 'BARSA'}, 'soil': '1 - SWAT - SGAS', 'hydrostatic_profile': 'not computed',
        'judged': False,
        'regions': [
            {'eqlnum': 1, 'cells': 30, 'status': 'available', 'bin_thickness': 10.0, 'bins': bins(2000.0),
             'contacts': {'datum_depth': 2010.0, 'datum_pressure': 251.0, 'owc_depth': 2025.0, 'goc_depth': None},
             'contacts_reason': None},
            {'eqlnum': 2, 'cells': 30, 'status': 'available', 'bin_thickness': 10.0, 'bins': bins(2100.0),
             'contacts': None, 'contacts_reason': 'the res model stores no contacts for this region'},
        ],
    }


def _region_references() -> dict:
    return {
        'status': 'available', 'pore_volume': 'RPORV', 'rock_selector': 'PVTNUM',
        'arrays': [
            {'array': 'SATNUM', 'written': True, 'note': None, 'status': 'fail', 'values': [
                {'value': 1, 'cells': 200, 'pore_volume': 2.0e4, 'tables': {'sgof': True, 'swof': True},
                 'missing': [], 'status': 'pass'},
                {'value': 2, 'cells': 100, 'pore_volume': 1.0e4, 'tables': {'sgof': False, 'swof': True},
                 'missing': ['sgof'], 'status': 'fail'}],
             'unused': [{'table': 'swof', 'value': 3}]},
            {'array': 'PVTNUM', 'written': False,
             'note': 'not in the INIT file: every active cell counts as region 1', 'status': 'pass', 'values': [
                 {'value': 1, 'cells': 300, 'pore_volume': 3.0e4, 'tables': {'pvto': True}, 'missing': [],
                  'status': 'pass'}],
             'unused': []},
            {'array': 'EQLNUM', 'written': True, 'note': None, 'status': 'not_evaluated', 'values': [], 'unused': [],
             'reason': "the deck's stored models hold no table selected by EQLNUM"},
        ],
    }


def _full(current=True, reason=None) -> dict:
    ds = _accepted_dataset()
    ds['independent_fip'] = _independent_fip()
    ds['depth_profiles'] = _depth_profiles()
    ds['region_references'] = _region_references()
    ds['init_view'].update({'current': current, 'not_current_reason': reason})
    ds['acceptance_gate']['view_current'] = current
    return ds


def _parse(ds: dict) -> dict:
    return idata.parse_dataset(json.dumps(ds), 0, ds['deck']['id'])


def _rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def _cells(tree, row: int) -> list[str]:
    item = tree.topLevelItem(row)
    return [item.text(c) for c in range(tree.columnCount())]


# --- reader ---

def test_the_reader_takes_the_blocks_and_an_older_core_without_them():
    assert _parse(_full())['independent_fip']['status'] == 'available'
    assert 'independent_fip' not in _parse(_accepted_dataset())       # an older Core: nothing to refuse


@pytest.mark.parametrize('break_it', [
    lambda d: d.update(independent_fip=[]),
    lambda d: d['independent_fip'].update(field={}),
    lambda d: d['independent_fip']['field'][0].update(core='1.0'),
    lambda d: d['independent_fip']['regions'][0].update(components=None),
    lambda d: d['depth_profiles']['regions'][0].update(eqlnum='1'),
    lambda d: d['depth_profiles']['regions'][0]['bins'][0].update(top=None),
    lambda d: d['depth_profiles']['regions'][0].update(contacts={'owc_depth': 'deep'}),
    lambda d: d['region_references'].update(arrays={}),
    lambda d: d['region_references']['arrays'][0]['values'][0].update(tables=[]),
    lambda d: d['init_view'].update(current='yes'),
    lambda d: d['init_view'].update(not_current_reason=3),
    lambda d: d['acceptance_gate'].update(view_current=1),
])
def test_the_reader_refuses_a_block_of_the_wrong_shape(break_it):
    ds = _full()
    break_it(ds)
    with pytest.raises(ValueError, match='Invalid or unsupported initialization QA/QC'):
        _parse(ds)


def test_a_block_core_could_not_make_is_read_without_its_contents():
    ds = _full()
    ds['independent_fip'] = {'status': 'not_available', 'reason': 'the restart file has no RPORV'}
    assert idata.block_state(_parse(ds), 'independent_fip') == ('not_available', 'the restart file has no RPORV')
    assert idata.block_state(_accepted_dataset(), 'depth_profiles') == ('not_provided', idata.NOT_PROVIDED)


# --- figures and rows ---

def test_cells_vs_flow_rows_and_figure_are_core_s_numbers():
    ds = _full()
    rows = idata.independent_fip_rows(ds)
    assert [r['scope'] for r in rows] == ['Field'] * 4 + ['Region 1', 'Region 2']
    assert rows[4]['unit'] == 'SM3'                                    # the field row's, for the same component
    assert idata.rel_delta_text(rows[1]) == 'Flow 0, no relative difference'
    assert idata.rel_delta_text(rows[3]) == ''
    fig = idata.independent_fip_figure(ds)
    core, flow = fig['data']
    assert core['meta']['components'] == ['oil_liquid', 'oil_vaporized', 'gas_total']   # water not evaluated
    assert fig['layout']['xaxis']['ticktext'] == core['meta']['components']
    assert core['x'] == [-0.2, 0.8, 1.8] and flow['x'] == [0.2, 1.2, 2.2]
    assert core['y'] == [1000.0, 0.0, 5.0e5] and flow['y'] == [990.0, 0.0, 5.0e5]
    assert fig['layout']['yaxis']['title']['text'] == 'SM3'


def test_cells_vs_flow_puts_each_unit_on_its_own_axis():
    ds = _full()
    ds['independent_fip']['field'][2]['unit'] = 'MSCF'
    fig = idata.independent_fip_figure(ds)
    assert {t['meta']['unit'] for t in fig['data']} == {'SM3', 'MSCF'}
    assert fig['layout']['yaxis2']['title']['text'] == 'MSCF'
    assert {t['yaxis'] for t in fig['data'] if t['meta']['unit'] == 'MSCF'} == {'y2'}


def test_a_depth_profile_draws_one_region_depth_down_with_its_contacts():
    ds = _full()
    assert idata.depth_profile_regions(ds) == [1, 2]
    fig = idata.depth_profile_figure(ds, 1)
    means = {t['meta']['quantity']: t for t in fig['data'] if t['meta']['stat'] == 'pv_mean'}
    assert set(means) == {'PRESSURE', 'SWAT', 'SGAS', 'SOIL'}
    assert means['PRESSURE']['x'] == [251.0, 252.0, 253.0] and means['PRESSURE']['y'] == [2005.0, 2015.0, 2025.0]
    assert means['PRESSURE']['xaxis'] == 'x' and means['SWAT']['xaxis'] == 'x2'
    assert all(t['meta']['eqlnum'] == 1 for t in fig['data'])
    lo, hi = fig['layout']['yaxis']['range']
    assert lo > hi                                                     # depth increases downward
    labels = [a['text'] for a in fig['layout']['annotations']]
    assert labels == ['Datum 2010', 'OWC 2025']                        # no GOC stored: none drawn
    assert len(fig['layout']['shapes']) == 4                           # each line across both panels
    assert 'hydrostatic profile not computed' in fig['layout']['title']['text']
    assert idata.depth_profile_note(ds, 1) == ''
    assert 'no contacts stored' in idata.depth_profile_note(ds, 2)
    assert idata.depth_profile_figure(ds, 2)['layout']['shapes'] == []


def test_region_reference_rows_say_not_tested_never_passed():
    ds = _full()
    rows = idata.region_reference_rows(ds)
    assert [(r['array'], r['value'], r['status']) for r in rows] == [
        ('SATNUM', 1, 'pass'), ('SATNUM', 2, 'fail'), ('PVTNUM', 1, 'pass'), ('EQLNUM', None, 'not tested')]
    assert rows[1]['missing'] == ['sgof']
    assert 'every active cell counts as region 1' in rows[2]['note']
    assert 'no table selected by EQLNUM' in rows[3]['note']
    assert idata.region_reference_kinds(ds) == ['sgof', 'swof', 'pvto']
    assert idata.unused_tables(ds) == [{'array': 'SATNUM', 'table': 'swof', 'value': 3}]


# --- exports ---

def test_the_three_exports():
    ds = _full()
    fip = _rows(idata.export_independent_fip_csv(ds))
    assert len(fip) == 6 and fip[0]['core'] == '1000' and fip[1]['flow_zero'] == 'true'
    assert fip[3]['status'] == 'not_evaluated' and fip[3]['core'] == ''
    bins = _rows(idata.export_depth_profiles_csv(ds))
    assert len(bins) == 6 and bins[0]['eqlnum'] == '1' and bins[0]['PRESSURE_pv_mean'] == '251'
    refs = _rows(idata.export_region_references_csv(ds))
    assert [r['status'] for r in refs] == ['pass', 'fail', 'pass', 'not tested', '']
    assert refs[1]['sgof'] == 'false' and refs[1]['missing'] == 'sgof'
    assert refs[-1]['unused_table'] == 'swof' and refs[-1]['value'] == '3'
    older = _accepted_dataset()
    for export in (idata.export_independent_fip_csv, idata.export_depth_profiles_csv,
                   idata.export_region_references_csv):
        with pytest.raises(ValueError, match='not_provided'):
            export(older)


# --- the view ---

def test_the_view_shows_the_three_blocks(qtbot, tmp_path):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.set_dataset(_parse(_full()))
    assert not view.currency_label.isVisibleTo(view)
    assert 'VIEW NOT CURRENT' not in view.notice_label.text()
    assert 'not evaluated' in view.independent_fip_basis.text() and 'not judged' in view.independent_fip_basis.text()
    assert view.independent_fip_table.topLevelItemCount() == 6
    assert _cells(view.independent_fip_table, 1)[7] == 'Flow 0, no relative difference'
    assert view.depth_region_combo.count() == 2 and view.depth_region_combo.currentData() == 1
    assert view.depth_bins_table.topLevelItemCount() == 6
    assert view.depth_bins_table.columnCount() == 5 + 4 * 4
    view.depth_region_combo.setCurrentIndex(1)
    assert 'no contacts stored' in view.depth_note.text()
    refs = view.region_refs_table
    assert refs.columnCount() == 4 + 3 + 3
    assert _cells(refs, 1)[:7] == ['SATNUM', '2', '100', '10000', '✗', '✓', '']
    assert _cells(refs, 1)[7] == 'fail' and _cells(refs, 3)[7] == 'not tested'
    assert refs.topLevelItem(1).font(7).bold() and not refs.topLevelItem(0).font(7).bold()
    assert view.unused_tables_table.topLevelItemCount() == 1
    gate = {view.gate_table.topLevelItem(i).text(0): view.gate_table.topLevelItem(i).text(1)
            for i in range(view.gate_table.topLevelItemCount())}
    assert gate['View describes the deck now'] == 'yes' and gate['Not current because'] == '—'
    for btn, export in ((view.export_independent_fip_btn, view.export_independent_fip_csv),
                        (view.export_depth_profiles_btn, view.export_depth_profiles_csv),
                        (view.export_region_references_btn, view.export_region_references_csv)):
        assert btn.isEnabled()
        assert export(tmp_path / f'{btn.text()[:6]}.csv').read_text(encoding='utf-8').count('\n') > 1
    view.clear()
    assert view.depth_region_combo.count() == 0 and view.region_refs_table.topLevelItemCount() == 0
    assert not view.export_region_references_btn.isEnabled()


def test_a_view_that_no_longer_describes_the_deck_says_so_above_everything(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.set_dataset(_parse(_full(current=False, reason='its deck file changed')))
    assert view.currency_label.isVisibleTo(view)
    text = view.currency_label.text()
    assert 'no longer describes the deck: its deck file changed' in text and 'arsnt deck init 5' in text
    assert 'describe the earlier deck' in text
    assert view.notice_label.text().startswith('VIEW NOT CURRENT · ')
    gate = {view.gate_table.topLevelItem(i).text(0): view.gate_table.topLevelItem(i).text(1)
            for i in range(view.gate_table.topLevelItemCount())}
    assert gate['View describes the deck now'] == 'no' and gate['Not current because'] == 'its deck file changed'
    assert view.independent_fip_table.topLevelItemCount() == 6           # still shown, described as earlier
    view.set_dataset(_parse(_full()))
    assert not view.currency_label.isVisibleTo(view)


def test_an_older_core_and_blocks_core_could_not_make(qtbot):
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.set_dataset(_parse(_accepted_dataset()))
    assert not view.currency_label.isVisibleTo(view)
    for tree in (view.independent_fip_table, view.depth_bins_table, view.region_refs_table):
        assert tree.topLevelItemCount() == 1 and idata.NOT_PROVIDED in ' '.join(_cells(tree, 0))
    assert view.depth_region_combo.count() == 0 and idata.NOT_PROVIDED in view.depth_note.text()
    gate = {view.gate_table.topLevelItem(i).text(0): view.gate_table.topLevelItem(i).text(1)
            for i in range(view.gate_table.topLevelItemCount())}
    assert gate['View describes the deck now'] == idata.NOT_PROVIDED
    assert not view.export_independent_fip_btn.isEnabled()

    ds = _full()
    ds['independent_fip'] = {'status': 'not_available', 'basis': BASIS, 'reason': 'the restart file has no RPORV'}
    ds['depth_profiles'] = {'status': 'not_available', 'reason': 'the initial state has no PORV, DEPTH or PRESSURE'}
    ds['region_references'] = {'status': 'not_available', 'reason': 'the INIT file has no PORV'}
    view.set_dataset(_parse(ds))
    assert 'not_available: the restart file has no RPORV' in ' '.join(_cells(view.independent_fip_table, 0))
    assert 'not_available: the INIT file has no PORV' in ' '.join(_cells(view.region_refs_table, 0))
    assert 'no RPORV' in view.independent_fip_basis.text()
    assert not view.export_depth_profiles_btn.isEnabled()


def test_every_figure_draws_on_the_canvas(qtbot):
    """The canvas accepts each figure: no 'cannot read' or 'not drawn' message."""
    view = NativeInitQCView()
    qtbot.addWidget(view)
    view.resize(1200, 900)
    view.set_dataset(_parse(_full()))
    for canvas in (view.independent_fip_canvas, view.depth_canvas):
        assert canvas._figure is not None and canvas._subplots
    assert all(canvas._bar_rects(t) for t in view.independent_fip_canvas._figure['data'])   # bars, not points
    assert len(view.depth_canvas._subplots) == 2
    ds = copy.deepcopy(_full())
    ds['independent_fip']['field'][2]['unit'] = 'MSCF'
    view.set_dataset(_parse(ds))
    assert len(view.independent_fip_canvas._subplots) == 2
