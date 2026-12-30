"""#300: phase densities, bubble point and the hydrostatic profile by depth, as Core gives them (agugun/arsnt#751).

`fixtures/init-hydrostatic.json.gz` holds the `depth_profiles` Core's `deck qc-data` gave for SPE1 and SPE9,
initialized by OPM Flow 2026.04.
"""
import copy
import csv
import gzip
import io
import json
from pathlib import Path

import pytest

from arsnt_studio import init_data as idata
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc_views import _full, _parse

REAL = json.loads(gzip.decompress((Path(__file__).parent / 'fixtures' / 'init-hydrostatic.json.gz').read_bytes()))


def _real(name='SPE9', change=None) -> dict:
    ds = _full()
    ds['depth_profiles'] = copy.deepcopy(REAL[name])
    if change:
        change(ds['depth_profiles'])
    return ds


def _no_profile(block):
    """A region Core computed no profile for: no HYDROSTATIC or PRESSURE_DIFFERENCE in its bins."""
    for r in block['regions']:
        r['hydrostatic'] = {'status': 'not_available', 'reason': 'no cell of the region has oil', 'columns': []}
        for b in r['bins']:
            del b['HYDROSTATIC'], b['PRESSURE_DIFFERENCE']


def _older(block):
    """As Core gave it before #751."""
    _no_profile(block)
    for k in ('density_quantities', 'densities_not_available', 'saturation_pressures',
              'saturation_pressures_not_available', 'hydrostatic_basis'):
        del block[k]
    for r in block['regions']:
        del r['hydrostatic']
        for b in r['bins']:
            for q in ('OIL_DEN', 'GAS_DEN', 'WAT_DEN', 'PBUB'):
                b.pop(q, None)


def _means(fig, q):
    return next(t for t in fig['data'] if t['meta']['quantity'] == q and t['meta']['stat'] == 'pv_mean')


@pytest.fixture
def view(qtbot):
    v = NativeInitQCView()
    qtbot.addWidget(v)
    v.resize(1500, 950)
    v.show()
    return v


# --- the figures ---

@pytest.mark.parametrize('name', ['SPE1', 'SPE9'])
def test_the_figures_draw_core_s_values(name):
    ds = _parse(_real(name))
    bins = ds['depth_profiles']['regions'][0]['bins']
    fig = idata.depth_profile_figure(ds, 1)
    assert _means(fig, 'HYDROSTATIC')['x'] == [b['HYDROSTATIC']['pv_mean'] for b in bins]
    assert _means(fig, 'HYDROSTATIC')['xaxis'] == _means(fig, 'PRESSURE')['xaxis'] == 'x'
    assert _means(fig, 'PBUB')['name'] == 'Bubble point'
    assert 'hydrostatic profile from the stored datum' in fig['layout']['title']['text']
    dens = idata.density_depth_figure(ds, 1)
    assert {t['meta']['quantity'] for t in dens['data']} == {'OIL_DEN', 'WAT_DEN'}      # no cell has free gas
    assert dens['layout']['xaxis']['title']['text'] == 'Density (lb/ft3)'
    diff = idata.pressure_difference_figure(ds, 1)
    assert _means(diff, 'PRESSURE_DIFFERENCE')['x'] == [b['PRESSURE_DIFFERENCE']['pv_mean'] for b in bins]
    assert 'not judged' in diff['layout']['title']['text']
    assert [a['text'].split()[0] for a in diff['layout']['annotations']] == ['Datum', 'OWC', 'GOC']


def test_the_notes_are_core_s_reasons():
    ds = _parse(_real())
    assert 'capillary pressure' in idata.hydrostatic_note(ds, 1)
    assert 'GAS_DEN: 9000 cells without the phase left out' in idata.density_note(ds, 1)
    assert 'PDEW not available: Flow wrote no RV' in idata.pressure_profile_note(ds, 1)

    def beyond(block):
        block['regions'][0]['hydrostatic']['columns'][0]['extrapolated'] = True
    assert 'extrapolated beyond the cells with it in the column of: oil' in idata.hydrostatic_note(
        _parse(_real(change=beyond)), 1)


def test_without_a_profile_the_reason_is_shown_and_the_rest_is_drawn():
    ds = _parse(_real(change=_no_profile))
    assert idata.pressure_difference_figure(ds, 1) is None
    assert 'no cell of the region has oil' in idata.hydrostatic_note(ds, 1)
    assert 'no cell of the region has oil' in idata.pressure_profile_note(ds, 1)
    fig = idata.depth_profile_figure(ds, 1)
    assert 'hydrostatic profile not computed' in fig['layout']['title']['text']
    assert 'HYDROSTATIC' not in {t['meta']['quantity'] for t in fig['data']}
    assert idata.density_depth_figure(ds, 1) is not None


def test_an_older_view_gives_one_reason_for_all():
    def old(block):
        _older(block)
        why = 'made before; make it again'
        block.update(density_quantities=[], saturation_pressures=[],
                     densities_not_available=dict.fromkeys(('OIL_DEN', 'GAS_DEN', 'WAT_DEN'), why),
                     saturation_pressures_not_available=dict.fromkeys(('PBUB', 'PDEW'), why))
        for r in block['regions']:
            r['hydrostatic'] = {'status': 'not_available', 'reason': why, 'columns': []}
    ds = _parse(_real(change=old))
    assert idata.density_note(ds, 1).startswith('OIL_DEN, GAS_DEN, WAT_DEN not available: made before')
    assert idata.density_depth_figure(ds, 1) is None


def test_an_older_core_s_profiles_look_as_they_did():
    ds = _parse(_real(change=_older))
    fig = idata.depth_profile_figure(ds, 1)
    assert {t['meta']['quantity'] for t in fig['data']} == {'PRESSURE', 'SWAT', 'SGAS', 'SOIL'}
    assert idata.pressure_profile_note(ds, 1) == idata.depth_profile_note(ds, 1) == ''
    assert idata.NOT_PROVIDED in idata.density_note(ds, 1) and idata.NOT_PROVIDED in idata.hydrostatic_note(ds, 1)
    head = idata.export_depth_profiles_csv(ds).splitlines()[0]
    assert not any(q in head for q in ('DEN', 'PBUB', 'HYDROSTATIC', 'DIFFERENCE'))


def test_the_csv_has_the_new_values():
    ds = _parse(_real())
    rows = list(csv.DictReader(io.StringIO(idata.export_depth_profiles_csv(ds))))
    last = ds['depth_profiles']['regions'][0]['bins'][-1]
    assert float(rows[-1]['PRESSURE_DIFFERENCE_pv_mean']) == pytest.approx(last['PRESSURE_DIFFERENCE']['pv_mean'])
    assert float(rows[-1]['OIL_DEN_pv_mean']) == pytest.approx(last['OIL_DEN']['pv_mean'])
    assert rows[-1]['GAS_DEN_phase_absent'] == str(last['cells']) and rows[-1]['GAS_DEN_pv_mean'] == ''


@pytest.mark.parametrize('change, says', [
    (lambda b: b['regions'][0]['bins'][0].pop('HYDROSTATIC'), 'HYDROSTATIC'),
    (lambda b: b['regions'][0]['bins'][0].pop('OIL_DEN'), 'density_quantities'),
    (lambda b: b.update(saturation_pressures='PBUB'), 'saturation_pressures'),
    (lambda b: b.update(densities_not_available=[]), 'densities_not_available'),
    (lambda b: b['regions'][0].update(hydrostatic='yes'), 'hydrostatic'),
])
def test_a_block_of_the_wrong_shape_is_refused(change, says):
    with pytest.raises(ValueError, match=says):
        _parse(_real(change=change))


# --- the view ---

def test_the_tabs_draw_and_clear(view):
    view.set_dataset(_parse(_real()))
    titles = [view.plot_tabs.tabText(i) for i in range(view.plot_tabs.count())]
    assert {'Densities', 'Hydrostatic Difference'} <= set(titles)
    assert view.density_canvas._figure is not None and view.difference_canvas._figure is not None
    assert 'capillary pressure' in view.difference_note.text()
    view.set_dataset(_parse(_real(change=_no_profile)))
    assert view.difference_canvas._figure is None and 'has oil' in view.difference_note.text()


def test_the_new_tabs_don_t_make_the_page_taller(view):
    view.set_dataset(_parse(_real()))
    tabs = view.plot_tabs
    with_them = tabs.sizeHint().height(), tabs.minimumSizeHint().height()
    for canvas in (view.density_canvas, view.difference_canvas):
        tabs.removeTab(tabs.indexOf(canvas.parentWidget()))
    assert with_them == (tabs.sizeHint().height(), tabs.minimumSizeHint().height())
