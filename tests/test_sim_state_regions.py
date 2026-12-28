"""Restart state slices within one region (#228), from Core's own recorded answers (agugun/arsnt#573).

tests/fixtures/sim-state.json.gz (tools/record_sim_state_fixture.py): the main run has Core's own test INIT file,
FIPNUM 1 in columns I 1-2 and 2 in column I 3 (7 and 4 active cells), SATNUM 1 everywhere; cell (2, 2, 1) is
inactive. Each region slice is recorded beside the whole slice of the same plane. The other runs have no INIT file.
"""
import copy
import json

import pytest

import test_sim_state as tss
from test_sim_state import REC, RUN, _ask_args, _idle, _view, core  # noqa: F401  (core is a fixture)
from arsnt_studio import sim_state_data as ssd


def _region_args(step, kw, axis, index, region):
    return _ask_args(step, kw, axis, index) + ['--region', f'{region[0]}={region[1]}']


def _slice(step, kw, axis, index, region=None, mutate=None):
    a = tss._answer(_region_args(step, kw, axis, index, region) if region else _ask_args(step, kw, axis, index))
    out = a.stdout
    if mutate is not None:
        d = json.loads(out)
        mutate(d)
        out = json.dumps(d)
    return ssd.parse_slice(out, a.returncode, RUN, step, kw, axis, index, a.stderr, region=region)


def _listing(mutate=None):
    out = tss._answer([]).stdout
    if mutate is not None:
        d = json.loads(out)
        mutate(d)
        out = json.dumps(d)
    return ssd.parse_listing(out, 0, RUN)


FIP2 = ('FIPNUM', 2)


# ---- Core's regions and region slices, checked

def test_the_choices_are_core_s_regions_one_per_value():
    lst = _listing()
    assert ssd.region_choices(lst) == [('Whole slice', None), ('FIPNUM 1 (7 cells)', ('FIPNUM', 1)),
                                       ('FIPNUM 2 (4 cells)', ('FIPNUM', 2)), ('SATNUM 1 (11 cells)', ('SATNUM', 1))]
    assert ssd.regions_off(lst) == '' and lst['files']['INIT']['path'] == '<workspace>/main/run1/CASE.INIT'


def test_without_regions_the_selector_says_why():
    g = REC['geo_runs']['same']
    no_init = ssd.parse_listing(g['listing']['stdout'], 0, g['run_id'])
    assert ssd.regions_off(no_init).startswith('No regions: no CASE.INIT in <workspace>/same/run1')
    assert ssd.region_choices(no_init) == [('Whole slice', None)]
    older = _listing(lambda d: d.pop('regions'))
    assert not older['regions_given'] and ssd.regions_off(older) == ssd.NO_REGIONS_FIELD
    assert ssd.regions_off(_listing(lambda d: d.update(regions=[]))) == (
        "No regions: the run's INIT file has no NUM keyword")


def _sum(d):
    d['regions'][0]['values'][0]['cells'] = 6


def _name(d):
    d['regions'][0]['keyword'] = 'FIPS'


def _null(d):
    d['regions'] = None


@pytest.mark.parametrize('mutate', [_sum, _name, _null])
def test_regions_that_don_t_hold_together_are_refused(mutate):
    with pytest.raises(ValueError, match='regions'):
        _listing(mutate)


def test_a_region_slice_is_checked_against_what_was_asked():
    sl = _slice(0, 'PRESSURE', 'layer', 1, FIP2)
    assert sl['region'] == {'keyword': 'FIPNUM', 'value': 2, 'cells_in_slice': 2}
    with pytest.raises(ValueError, match='region mismatch'):
        _slice(0, 'PRESSURE', 'layer', 1, FIP2, mutate=lambda d: d['region'].update(value=1))
    with pytest.raises(ValueError, match="stats must count the region's cells"):
        _slice(0, 'PRESSURE', 'layer', 1, FIP2, mutate=lambda d: d['region'].update(cells_in_slice=3))
    with pytest.raises(ValueError, match='stats must match the values'):
        _slice(0, 'PRESSURE', 'layer', 1, FIP2, mutate=lambda d: d['stats'].update(outside_region=4))
    whole = tss._answer(_ask_args(0, 'PRESSURE', 'layer', 1))
    with pytest.raises(ValueError, match='a region in the answer that was not asked for'):
        ssd.parse_slice(tss._answer(_region_args(0, 'PRESSURE', 'layer', 1, FIP2)).stdout, 0, RUN, 0, 'PRESSURE',
                        'layer', 1)
    ssd.parse_slice(whole.stdout, 0, RUN, 0, 'PRESSURE', 'layer', 1)


def test_the_cells_outside_are_those_with_a_value_in_core_s_whole_slice():
    sl = ssd.mark_outside(_slice(0, 'PRESSURE', 'layer', 1, FIP2), _slice(0, 'PRESSURE', 'layer', 1))
    assert sl['outside'] == [[True, True, False], [True, False, False]]       # (2, 2, 1) is inactive, not outside
    none = ssd.mark_outside(_slice(0, 'PRESSURE', 'column', 2, FIP2), _slice(0, 'PRESSURE', 'column', 2))
    assert none['outside'] == [[True, False], [True, True]]
    with pytest.raises(ValueError, match='the same step, keyword and plane'):
        ssd.mark_outside(_slice(0, 'PRESSURE', 'layer', 1, FIP2), _slice(0, 'PRESSURE', 'layer', 2))
    with pytest.raises(ValueError, match='disagree on a value'):
        ssd.mark_outside(_slice(0, 'PRESSURE', 'layer', 1, FIP2),
                         _slice(0, 'PRESSURE', 'layer', 1, mutate=lambda d: d['values'][0].__setitem__(2, 9.0)))


def test_the_slice_row_says_core_s_counts():
    assert ssd.region_text(_slice(0, 'PRESSURE', 'layer', 1, FIP2)) == (
        'within FIPNUM 2: 2 cells in this slice, 3 active outside')
    assert ssd.region_text(_slice(0, 'PRESSURE', 'column', 2, FIP2)) == (
        'within FIPNUM 2: no cell of it in this slice, 3 active outside')
    assert ssd.region_text(_slice(0, 'PRESSURE', 'layer', 1)) == ''


def test_outside_is_neutral_inactive_grey_and_the_range_is_the_region_s():
    sl = ssd.mark_outside(_slice(0, 'PRESSURE', 'layer', 1, FIP2), _slice(0, 'PRESSURE', 'layer', 1))
    fig = ssd.figure(sl)
    by = {t['meta']['role']: t for t in fig['data'] if t['meta']['role'] != 'skip'}
    assert by['inactive']['z'] == [[None, None, None], [None, 0, None]]
    assert by['outside']['z'] == [[0, 0, None], [0, None, None]]
    assert by['outside']['colorscale'][0][1] == ssd.OUTSIDE_COLOUR != ssd.INACTIVE_GREY
    assert (by['state']['zmin'], by['state']['zmax']) == (2.0, 5.0)
    legend = [(t['name'], t['marker']['color']) for t in fig['data'] if t.get('name')]
    assert legend == [('Outside FIPNUM 2', ssd.OUTSIDE_COLOUR), ('Inactive cell', ssd.INACTIVE_GREY)]
    assert fig['layout']['title']['text'].endswith('· within FIPNUM 2')
    whole = ssd.figure(_slice(0, 'PRESSURE', 'layer', 1))
    assert not any(t.get('name') for t in whole['data']) and 'within' not in whole['layout']['title']['text']


# ---- the view

def _choose(qtbot, v, region):
    i = v.region_combo.findData(f'{region[0]}={region[1]}' if region else '')
    assert i >= 0
    v.region_combo.setCurrentIndex(i)
    _idle(qtbot, v)


def test_choosing_a_region_asks_core_for_it_and_for_the_whole_slice(qtbot, core):
    v = _view(qtbot, core)
    assert [v.region_combo.itemText(i) for i in range(v.region_combo.count())] == [
        'Whole slice', 'FIPNUM 1 (7 cells)', 'FIPNUM 2 (4 cells)', 'SATNUM 1 (11 cells)']
    assert v.region_combo.isEnabled() and v.fields['Regions'].text() == 'FIPNUM (2 values), SATNUM (1 value)'
    core.asked.clear()
    v._cache.clear()                                    # the whole slice not kept (#252 D4): Core reads both
    _choose(qtbot, v, FIP2)
    assert core.asked == [_region_args(0, 'PRESSURE', 'layer', 1, FIP2), _ask_args(0, 'PRESSURE', 'layer', 1)]
    assert v.slice['outside'] == [[True, True, False], [True, False, False]]
    assert v.fields['Slice'].text().endswith('\nwithin FIPNUM 2: 2 cells in this slice, 3 active outside')
    assert v.fields['Min'].text() == '2' and v.fields['Cells with a value'].text() == '2'
    assert "colour range: FIPNUM 2's min and max in this slice" in v.status_label.text()
    assert v.fields['INIT'].text().startswith('<workspace>/main/run1/CASE.INIT')
    roles = [t['meta']['role'] for t in v.canvas._figure['data']]
    assert 'outside' in roles and 'inactive' in roles


def test_the_region_stays_over_slice_changes_and_goes_with_a_new_run(qtbot, core):
    v = _view(qtbot, core)
    _choose(qtbot, v, FIP2)
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    assert v.slice['region']['value'] == 2 and v.slice['slice']['index'] == 2
    v.index_spin.setValue(1)
    _idle(qtbot, v)
    v.step_combo.setCurrentIndex(v.step_combo.findData(1))
    _idle(qtbot, v)
    assert (v.slice['step']['index'], v.slice['region']) == (1, {'keyword': 'FIPNUM', 'value': 2,
                                                                  'cells_in_slice': 2})
    v.load(core.conn, RUN)
    qtbot.waitUntil(lambda: v.slice is not None and not v.busy, timeout=10000)
    assert v.region() is None and 'region' not in v.slice


def test_the_pin_stays_inside_the_region_and_goes_with_a_note_outside(qtbot, core):
    v = _view(qtbot, core)
    v.pin(v.canvas.cell_at(3, 1))                                    # I 3 J 1: FIPNUM 2
    _choose(qtbot, v, FIP2)
    assert v.pinned is not None and v.pinned['ijk'] == [3, 1, 1] and v.pin_label.text().startswith('I 3  J 1  K 1')
    _choose(qtbot, v, None)
    v.pin(v.canvas.cell_at(1, 1))                                    # I 1 J 1: FIPNUM 1
    _choose(qtbot, v, FIP2)
    assert v.pinned is None
    assert v.pin_label.text() == 'The pinned cell (I 1  J 1  K 1) is outside FIPNUM 2: unpinned.'
    v.pin(v.canvas.cell_at(3, 2))
    v.index_spin.setValue(2)                                         # another plane: unpinned, as before (#222)
    _idle(qtbot, v)
    assert v.pinned is None


def test_hover_says_outside_with_no_value(qtbot, core):
    v = _view(qtbot, core)
    _choose(qtbot, v, FIP2)
    assert v.canvas.cell_text(v.canvas.cell_at(1, 1)) == (
        'I 1  J 1  K 1   outside FIPNUM 2   fail · geometry: nonpositive bulk volume   warn · geometry: thin cells'
        '   PROD connection · open (ICON status 1)')   # the well stays (D2)
    assert v.canvas.cell_text(v.canvas.cell_at(2, 2)) == 'I 2  J 2  K 1   inactive cell   warn · geometry: thin cells'
    assert v.canvas.cell_text(v.canvas.cell_at(3, 1)).startswith('I 3  J 1  K 1   PRESSURE 2 barsa')


def test_a_region_with_no_cell_in_the_slice_says_so(qtbot, core):
    v = _view(qtbot, core)
    _choose(qtbot, v, FIP2)
    v.axis_combo.setCurrentIndex(v.axis_combo.findData('column'))
    _idle(qtbot, v)
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    assert v.slice['region']['cells_in_slice'] == 0
    assert v.canvas._empty_text == 'No cell of FIPNUM 2 in this slice (3 active cells outside it).'
    assert v.fields['Slice'].text().endswith('within FIPNUM 2: no cell of it in this slice, 3 active outside')


def test_core_s_refusal_and_the_off_cases(qtbot, core, monkeypatch):
    v = _view(qtbot, core)
    v._ask((0, 'PRESSURE', 'layer', 1, ('FIPNUM', 7)))
    _idle(qtbot, v)
    assert 'FIPNUM in CASE.INIT holds no cell with value 7; it holds 1, 2' in v.status_label.text()
    answer = tss._answer

    def no_init(ask):
        a = copy.copy(answer(ask))
        if not ask:
            d = json.loads(a.stdout)
            d.update(regions=None, regions_reason='no CASE.INIT in <workspace>/main/run1')
            d['files'].pop('INIT')
            a.stdout = json.dumps(d)
        return a
    monkeypatch.setattr(tss, '_answer', no_init)
    v.refresh()
    qtbot.waitUntil(lambda: v.slice is not None and not v.busy, timeout=10000)
    assert not v.region_combo.isEnabled() and v.region_combo.count() == 1
    assert v.region_combo.toolTip() == v.fields['Regions'].text() == 'No regions: no CASE.INIT in <workspace>/main/run1'
    assert v.fields['INIT'].text() == '—'
