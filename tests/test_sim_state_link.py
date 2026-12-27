"""A restart state cell opened in its geo model (#222), from Core's comparison of the grids (agugun/arsnt#550).

tests/fixtures/sim-state.json.gz (tools/record_sim_state_fixture.py): Core's `arsnt results state` listing carries
`geo`, Core's comparison of the run's 3 x 2 x 2 grid with its deck's geo version, for three runs:
  the main run: geo version G1 v1 with no ACTNUM registered (every cell active), so cell (2, 2, 1), inactive in the
    run, is listed as active in the geo model only;
  `same`: the run's own ACTNUM registered on its geo version;
  `dims`: a 2 x 2 x 2 geo version, so the dimensions differ and ACTNUM is not compared.

The workbench end opens the geo version from Core's recorded review session of the synthetic 2 x 2 x 2 model
(tests/fixtures/geo-comments-2x2x2.json.gz), standing in for the run's geo version: the workbench's own part, the
load, the layer map at the cell's layer and the pin, is what is tested; the offer itself rests on Core's comparison.
"""
import copy
import json

import pytest
from PySide6.QtCore import QPointF, Qt

import test_sim_state as tss
from test_sim_state import REC, RUN, _idle, _view, core  # noqa: F401  (core is a fixture)
from arsnt_studio import sim_state_data as ssd
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_comment_navigation import FIXTURE as GEO_FIXTURE
from test_geo_sections import Replay


def _listing_answer(name: str):
    return REC['calls'][0] if name == 'main' else REC['geo_runs'][name]['listing']


def _listing(name='main', mutate=None):
    a = _listing_answer(name)
    out = a['stdout']
    if mutate is not None:
        d = json.loads(out)
        mutate(d)
        out = json.dumps(d)
    return ssd.parse_listing(out, a['code'], RUN, a['stderr'])


def _serve(monkeypatch, name='main', mutate=None):
    """Core's CLI answers the listing as recorded for `name`, mutated if asked; the slices as recorded."""
    answer = tss._answer

    def listing_for(ask):
        if ask:
            return answer(ask)
        a = answer([])
        a.stdout = _listing_answer(name)['stdout']
        if mutate is not None:
            d = json.loads(a.stdout)
            mutate(d)
            a.stdout = json.dumps(d)
        return a
    monkeypatch.setattr(tss, '_answer', listing_for)


def _click(qtbot, v, c, r):
    """A real click at the centre of the slice's cell in column c, row r."""
    v.canvas.grab()
    sp = v.canvas._subplots[0]
    pt = v.canvas._data_to_px(sp, c, r)
    qtbot.mouseClick(v.canvas, Qt.LeftButton, pos=pt.toPoint())


def _pin_marker(v):
    return [t for t in v.canvas._figure['data'] if (t.get('marker') or {}).get('symbol') == 'diamond']


# ---- Core's comparison, checked and said

def test_the_comparison_is_said_as_core_gives_it():
    assert ssd.geo_text(_listing()) == (
        'G1 v1 (deck #1) · same dimensions · ACTNUM differs: 11 active in both, 1 active in the geo model only, '
        '0 inactive in both · ACTNUM from none registered: every cell active · geometry not compared')
    assert ssd.geo_text(_listing('same')) == (
        'G1 v1 (deck #1) · same dimensions · same ACTNUM: 11 active in both, 1 inactive in both · ACTNUM from '
        'registered ACTNUM · geometry not compared')
    assert ssd.geo_text(_listing('dims')) == (
        'G1 v1 (deck #1) · dimensions differ: run 3 x 2 x 2, geo model 2 x 2 x 2 · the dimensions differ: ACTNUM '
        'not compared')
    older = _listing(mutate=lambda d: d.pop('geo'))
    assert older['geo_link'] is None and ssd.geo_text(older) == ssd.NO_GEO_FIELD
    gone = _listing(mutate=lambda d: d.update(geo={'deck_id': 4, 'geo': None,
                                                   'reason': 'deck 4 is not in the workspace'}))
    assert ssd.geo_text(gone) == 'Deck #4: no geo model to compare (deck 4 is not in the workspace)'


def _drop_listed(d):
    d['geo']['geo']['actnum']['cells']['active_in_geo_only'] = []


@pytest.mark.parametrize('mutate, says', [
    (lambda d: d['geo'].update(geo=None), 'a null geo needs a reason'),
    (lambda d: d['geo']['geo'].pop('run_dims'), 'geo must name'),
    (lambda d: d['geo']['geo']['actnum']['counts'].update(active_in_both=-1), 'whole counts'),
    (_drop_listed, 'whole counts'),
    (lambda d: d['geo']['geo'].update(same_dims=False), 'whole counts'),
    (lambda d: d['geo'].pop('deck_id'), 'geo must be'),
])
def test_a_comparison_that_doesnt_hold_together_is_refused(mutate, says):
    with pytest.raises(ValueError, match=says):
        _listing(mutate=mutate)


def test_the_link_is_offered_only_where_core_s_comparison_allows_it():
    main = _listing()
    assert ssd.cell_link(main, [1, 1, 1]) == (True, '')
    assert ssd.cell_link(main, [2, 2, 1]) == (True, 'Core: this cell is active in the geo model only.')
    run_only = _listing(mutate=lambda d: d['geo']['geo']['actnum'].update(
        counts={'active_in_both': 11, 'active_in_geo_only': 0, 'active_in_run_only': 1, 'inactive_in_both': 0},
        cells={'active_in_geo_only': [], 'active_in_run_only': [[3, 1, 2]]}))
    assert ssd.cell_link(run_only, [3, 1, 2]) == (True, 'Core: this cell is active in the run only.')
    assert ssd.cell_link(_listing('same'), [2, 2, 1]) == (True, '')
    assert ssd.cell_link(_listing('dims'), [1, 1, 1]) == (False, 'Not offered: the dimensions differ: ACTNUM not '
                                                                 'compared.')
    changed = _listing(mutate=lambda d: d['geo']['geo'].update(
        actnum=None, reason='the ACTNUM file changed since it was registered (or is missing): not compared'))
    assert ssd.cell_link(changed, [1, 1, 1]) == (False, 'Not offered: the ACTNUM file changed since it was '
                                                        'registered (or is missing): not compared.')
    assert ssd.cell_link(_listing(mutate=lambda d: d.pop('geo')), [1, 1, 1]) == (False, ssd.NO_GEO_FIELD)


def test_a_cell_beyond_core_s_list_is_not_said_to_match():
    capped = _listing(mutate=lambda d: d['geo']['geo']['actnum'].update(
        counts={'active_in_both': 9, 'active_in_geo_only': 3, 'active_in_run_only': 0, 'inactive_in_both': 0},
        cells={'active_in_geo_only': [[2, 2, 1]], 'active_in_run_only': []}, listed_up_to=1))
    assert ssd.cell_link(capped, [2, 2, 1]) == (True, 'Core: this cell is active in the geo model only.')
    assert ssd.cell_link(capped, [1, 1, 1]) == (
        True, 'Core listed 1 of the 3 cells active in the geo model only; this cell is not among them, so whether its '
              'ACTNUM matches the geo model is not known.')


# ---- the view: a click pins the cell and offers the link

def test_a_click_pins_the_cell_and_offers_the_link(qtbot, core, monkeypatch):
    _serve(monkeypatch)
    v = _view(qtbot, core)
    assert v.fields['Geo model'].text().startswith('G1 v1 (deck #1) · same dimensions · ACTNUM differs')
    assert v.pin_label.text() == 'Click a cell to pin it.' and not v.open_geo_btn.isVisible()
    _click(qtbot, v, 1, 2)                                  # step 0, layer 1: row J 2, column I 1
    assert v.pinned['ijk'] == [1, 2, 1]
    assert v.pin_label.text() == 'I 1  J 2  K 1   PRESSURE 3 barsa   warn · geometry: thin cells'
    marker, = _pin_marker(v)
    assert (marker['x'], marker['y']) == ([1], [2]) and marker['meta']['role'] == 'skip'
    assert v.open_geo_btn.isVisible() and v.link_notice.text() == ''
    asked = []
    v.open_geo_cell.connect(lambda *a: asked.append(a))
    v.open_geo_btn.click()
    assert asked == [(1, [1, 2, 1], 'from run #1, step 0 · 2025-01-01 · 0 days')]


def test_an_inactive_cell_active_in_the_geo_model_is_offered_with_core_s_words(qtbot, core, monkeypatch):
    _serve(monkeypatch)
    v = _view(qtbot, core)
    _click(qtbot, v, 2, 2)
    assert v.pinned['ijk'] == [2, 2, 1]
    assert v.pin_label.text() == 'I 2  J 2  K 1   inactive cell   warn · geometry: thin cells'
    assert v.open_geo_btn.isVisible()
    assert v.link_notice.text() == 'Core: this cell is active in the geo model only.'


def test_where_the_dimensions_differ_the_link_is_not_offered(qtbot, core, monkeypatch):
    _serve(monkeypatch, 'dims')
    v = _view(qtbot, core)
    _click(qtbot, v, 1, 1)
    assert v.pinned['ijk'] == [1, 1, 1] and not v.open_geo_btn.isVisible()
    assert v.link_notice.text() == 'Not offered: the dimensions differ: ACTNUM not compared.'


def test_the_pin_belongs_to_its_slice_and_keeps_the_zoom(qtbot, core, monkeypatch):
    _serve(monkeypatch)
    v = _view(qtbot, core)
    v.canvas.grab()
    lo, hi, bottom, top = v.canvas.view_ranges()[0]
    v.canvas.restore_ranges([(lo, (lo + hi) / 2, bottom, top)])     # zoomed in on I 1 to 2
    zoomed = v.canvas.view_ranges()
    _click(qtbot, v, 1, 1)
    assert v.pinned is not None and v.canvas.view_ranges() == zoomed
    v.step_combo.setCurrentIndex(1)                        # another step: the pin is not carried to it
    assert v.pinned is None and not _pin_marker(v) and not v.open_geo_btn.isVisible()
    _idle(qtbot, v)
    assert v.pin_label.text() == 'Click a cell to pin it.'


# ---- the workbench: the geo version opened at the cell

@pytest.fixture
def geo():
    r = Replay(GEO_FIXTURE)
    yield r
    r.close()


def _pin(v, c, r):
    """The cell pinned as a click pins it: here the tab sits on a hidden page of the workbench."""
    v.pin(v.canvas.cell_at(c, r))
    assert v.offered


def _workbench(qtbot, core, geo, versions=({'kind': 'geo', 'model_name': 'G1', 'version': 1, 'status': 'draft',
                                             'version_id': 1},)):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1200, 760)
    w.show()
    w.set_active(True)
    w.set_model_versions(list(versions))
    opened = []

    def load(kind, version_id, label):              # the real path restarts Core for that revision
        opened.append((kind, version_id, label))
        w._reset_session_view()
        w.attach_client(geo.client, version_id)
    w.open_requested.connect(load)
    v = w.sim_state
    v.load(core.conn, RUN)
    qtbot.waitUntil(lambda: v.slice is not None and not v.busy, timeout=10000)
    return w, v, opened


def test_open_in_geo_model_shows_the_layer_map_at_the_cell_pinned(qtbot, core, geo, monkeypatch):
    _serve(monkeypatch)
    w, v, opened = _workbench(qtbot, core, geo)
    _pin(v, 2, 1)
    v.open_geo_btn.click()
    assert opened == [('geo', 1, 'geo G1 v1')]
    assert w.view_combo.currentText() == 'layer_map'
    assert geo.views()[-1] == {'fig': 'layer_map', 'version_id': 1, 'kw': 'PERMX', 'layer': 1, 'log': False}
    label = 'cell 2,1,1 from run #1, step 0 · 2025-01-01 · 0 days'
    assert w._active_anchor == {'cell': [2, 1, 1]} and w.anchor_label.text() == f'Pinned: {label}'
    assert w.cell_info_label.text() == 'Core cell (I 2, J 1, K 1)'     # IJK only: the run's values aren't the geo's
    assert w.pinned_evidence()['source'] == ('ARSNT simulation run restart state, from run #1, step 0 · 2025-01-01 '
                                             '· 0 days (Core)')
    assert w._pending_cell is None


def test_a_cell_outside_the_opened_revision_s_grid_is_not_pinned(qtbot, core, geo, monkeypatch):
    _serve(monkeypatch)
    w, v, _ = _workbench(qtbot, core, geo)
    _pin(v, 3, 1)                                  # I 3: the stand-in revision is 2 x 2 x 2
    v.open_geo_btn.click()
    assert w._active_anchor is None
    assert w.selection_notice.text() == ('Cell (3, 1, 1) from run #1, step 0 · 2025-01-01 · 0 days is outside the '
                                         'grid of this revision (2 x 2 x 2); not pinned.')


def test_a_geo_version_not_in_studio_s_list_is_said(qtbot, core, geo, monkeypatch):
    _serve(monkeypatch)
    w, v, opened = _workbench(qtbot, core, geo, versions=())
    _pin(v, 1, 1)
    v.open_geo_btn.click()
    assert opened == [] and w._pending_cell is None
    assert v.link_notice.text() == "Geo version #1 is not in Studio's model list; refresh the study first."


def test_a_cell_asked_from_another_run_is_dropped(qtbot, core, geo, monkeypatch):
    _serve(monkeypatch)
    w, v, opened = _workbench(qtbot, core, geo)
    w.open_requested.disconnect()                           # the geo version is asked for, and not yet loaded
    _pin(v, 1, 1)
    v.open_geo_btn.click()
    assert w._pending_cell == ('geo', 1, [1, 1, 1], 'from run #1, step 0 · 2025-01-01 · 0 days')
    w.stored_sim.target = (core.conn, 2)                    # the stored simulation view moves to another run
    w._follow_sim_run()
    assert w._pending_cell is None
    _idle(qtbot, v)
    w.attach_client(geo.client, 1)                          # the geo version loads after all: nothing is pinned
    assert w._active_anchor is None and w.view_combo.currentText() != '' and opened == []
