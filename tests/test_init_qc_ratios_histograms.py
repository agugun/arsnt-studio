"""#296: Core's Rs and Rv against depth and initial saturation histograms (agugun/arsnt#743), drawn as Core gives
them. Synthetic payloads in the shapes Core's arsnt/deck/init_view.py writes."""
from __future__ import annotations

import copy

import pytest

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc_views import _full, _parse, _rows

NO_RV = 'Flow wrote no RV in the initial state'


def _ratio(lo, hi, mean, absent=0):
    return {'min': lo, 'max': hi, 'pv_mean': mean, 'non_finite': 0, 'phase_absent': absent, 'phase_unknown': 0}


def _hist(first, last, below=0):
    zero = {'cells': 0, 'pore_volume': 0.0}
    return {'cells': [first, 0, 0, last], 'pore_volume': [first * 100.0, 0.0, 0.0, last * 100.0],
            'below_0': {'cells': below, 'pore_volume': below * 100.0}, 'above_1': zero, 'non_finite': zero}


def _new(rv=True) -> dict:
    ds = _full()
    p = ds['depth_profiles']
    p.update(ratio_quantities=['RS', 'RV'] if rv else ['RS'], saturation_tolerance=1e-6,
             ratios_not_available={} if rv else {'RV': NO_RV})
    p['units'].update({'RS': 'sm3/sm3', **({'RV': 'sm3/sm3'} if rv else {})})
    for r in p['regions']:
        for i, b in enumerate(r['bins']):
            b['RS'] = _ratio(100.0 + i, 102.0 + i, 101.0 + i) if i < 2 else _ratio(None, None, None, absent=10)
            if rv:
                b['RV'] = _ratio(1e-4, 3e-4, 2e-4)
    ds['saturation_distributions'] = {
        'status': 'available', 'pore_volume': 'RPORV', 'quantities': ['SWAT', 'SGAS', 'SOIL'], 'not_available': {},
        'edges': [0.0, 0.25, 0.5, 0.75, 1.0], 'saturation_tolerance': 1e-6, 'judged': False,
        'regions': [{'eqlnum': n, 'cells': 30, 'pore_volume': 3000.0, 'saturations': {
            'SWAT': _hist(20, 10), 'SGAS': _hist(30, 0), 'SOIL': _hist(10, 18, below=2)}} for n in (1, 2)]}
    return ds


@pytest.fixture
def view(qtbot):
    v = NativeInitQCView()
    qtbot.addWidget(v)
    v.resize(1200, 900)
    return v


# --- reader ---

@pytest.mark.parametrize('break_it', [
    lambda d: d['depth_profiles'].update(ratio_quantities='RS'),
    lambda d: d['depth_profiles'].update(ratios_not_available=[]),
    lambda d: d['depth_profiles']['regions'][0]['bins'][0].pop('RS'),
    lambda d: d['saturation_distributions'].update(edges=[0.0, 0.5, 0.5, 0.75, 1.0]),
    lambda d: d['saturation_distributions'].update(regions={}),
    lambda d: d['saturation_distributions']['regions'][0]['saturations'].pop('SGAS'),
    lambda d: d['saturation_distributions']['regions'][0]['saturations']['SWAT'].update(cells=[1, 2]),
    lambda d: d['saturation_distributions']['regions'][0]['saturations']['SWAT'].update(below_0=None),
])
def test_the_reader_refuses_a_wrong_shape(break_it):
    ds = _new()
    _parse(ds)
    break_it(ds)
    with pytest.raises(ValueError, match='Invalid or unsupported initialization QA/QC'):
        _parse(ds)


# --- figures ---

def test_rs_and_rv_are_on_their_own_axes_with_units_and_contacts():
    fig = idata.ratio_depth_figure(_new(), 1)
    means = {t['meta']['quantity']: t for t in fig['data'] if t['meta']['stat'] == 'pv_mean'}
    assert (means['RS']['xaxis'], means['RV']['xaxis']) == ('x', 'x2')
    assert means['RS']['x'] == [101.0, 102.0] and means['RS']['y'] == [2005.0, 2015.0]     # no oil: no point
    assert len(means['RV']['x']) == 3
    assert 'sm3/sm3' in fig['layout']['xaxis']['title']['text'] and 'oil' in fig['layout']['xaxis']['title']['text']
    assert fig['layout']['yaxis']['range'][0] > fig['layout']['yaxis']['range'][1]
    assert {s['y0'] for s in fig['layout']['shapes']} == {2010.0, 2025.0}                  # datum and OWC as stored
    assert '10 cells without the phase' in idata.ratio_note(_new(), 1)


def test_only_rs_fills_the_plot_and_says_why_rv_is_missing():
    fig = idata.ratio_depth_figure(_new(rv=False), 1)
    assert {t['meta']['quantity'] for t in fig['data']} == {'RS'} and fig['layout']['xaxis']['domain'] == [0.0, 1.0]
    assert 'xaxis2' not in fig['layout'] and NO_RV in idata.ratio_note(_new(rv=False), 1)


def test_histograms_are_core_s_bins():
    ds = _new()
    fig = idata.saturation_figure(ds, 1)
    assert [t['name'] for t in fig['data']] == ['SWAT', 'SGAS', 'SOIL']
    assert [t['xaxis'] for t in fig['data']] == ['x', 'x2', 'x3']
    soil = fig['data'][2]
    assert soil['y'] == [10, 0, 0, 18] and soil['x'] == [0.125, 0.375, 0.625, 0.875] and set(soil['width']) == {0.25}
    assert idata.saturation_figure(ds, 1, 'pore_volume')['data'][2]['y'] == [1000.0, 0.0, 0.0, 1800.0]
    assert 'SOIL: 2 cells below 0 (pore volume 200)' in idata.saturation_note(ds, 1)


def test_the_existing_figures_don_t_change():
    for build in (idata.depth_profile_figure, idata.pore_volume_depth_figure):
        assert build(_new(), 1) == build(_full(), 1)


# --- exports ---

def test_the_exports_carry_core_s_values():
    rows = _rows(idata.export_depth_profiles_csv(_new()))
    assert rows[0]['RS_pv_mean'] == '101' and rows[2]['RS_pv_mean'] == '' and rows[2]['RS_phase_absent'] == '10'
    assert 'RS_min' not in _rows(idata.export_depth_profiles_csv(_full()))[0]
    hist = _rows(idata.export_saturation_distributions_csv(_new()))
    assert len(hist) == 2 * 3 * (4 + 3)
    soil = [r for r in hist if r['eqlnum'] == '1' and r['quantity'] == 'SOIL']
    assert [r['cells'] for r in soil] == ['10', '0', '0', '18', '2', '0', '0']
    assert soil[4]['group'] == 'below_0' and soil[4]['from'] == '' and soil[3]['to'] == '1'
    with pytest.raises(ValueError, match='not_provided'):
        idata.export_saturation_distributions_csv(_full())


# --- the view ---

def test_the_view_draws_both_and_shares_the_region(view, tmp_path):
    view.set_dataset(_parse(_new()))
    titles = [view.plot_tabs.tabText(i) for i in range(view.plot_tabs.count())]
    assert {'Rs and Rv by Depth', 'Saturation Histograms'} <= set(titles)
    assert len(view.ratio_canvas._subplots) == 2 and len(view.saturation_canvas._subplots) == 3
    assert all(view.saturation_canvas._bar_rects(t) for t in view.saturation_canvas._figure['data'])     # bars
    view.saturation_region_combo.setCurrentIndex(1)
    assert [c.currentData() for c in view._region_combos] == [2] * len(view._region_combos)
    assert view.depth_canvas._figure['data'][0]['meta']['eqlnum'] == 2
    view.depth_region_combo.setCurrentIndex(0)
    assert view.saturation_canvas._figure['data'][0]['meta']['eqlnum'] == 1
    view.saturation_weight_combo.setCurrentIndex(1)
    assert view.saturation_canvas._figure['data'][0]['meta']['weight'] == 'pore_volume'
    assert view.export_saturations_btn.isEnabled()
    assert view.export_saturation_distributions_csv(tmp_path / 'h.csv').read_text().startswith('eqlnum,quantity')
    t = view.depth_bins_table
    headers = [t.headerItem().text(c) for c in range(t.columnCount())]
    assert t.topLevelItem(0).text(headers.index('RS pv_mean')) == '101'


def test_an_older_core_and_an_older_view_say_so_and_the_rest_still_draws(view):
    view.set_dataset(_parse(_full()))                                   # an older Core
    assert idata.NOT_PROVIDED in view.ratio_note.text() and idata.NOT_PROVIDED in view.saturation_note.text()
    assert view.ratio_canvas._figure is None and view.depth_canvas._figure is not None
    assert not view.export_saturations_btn.isEnabled()
    old = copy.deepcopy(_full())                                        # this Core, a view made before #743
    why = 'the initialization view was made before Rs and Rv by depth (#743); make it again'
    old['depth_profiles'].update(ratio_quantities=[], ratios_not_available={'RS': why, 'RV': why})
    old['saturation_distributions'] = {'status': 'not_available', 'reason': 'make it again'}
    view.set_dataset(_parse(old))
    assert 'make it again' in view.ratio_note.text() and 'make it again' in view.saturation_note.text()
    assert view.saturation_region_combo.count() == 0 and view.pv_depth_canvas._figure is not None


def test_a_new_dataset_replaces_the_last_one(view):
    view.set_dataset(_parse(_new()))
    view.set_dataset(_parse(_full()))
    assert view.saturation_canvas._figure is None and view.saturation_region_combo.count() == 0
