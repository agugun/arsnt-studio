"""#306: the initialization view's Mobile Water tab, on Core's `deck init-mobile-water` (agugun/arsnt#766).

`fixtures/init-mobile-water.json.gz` holds Core's declaration and its answers for SPE1 and SPE9, initialized by OPM
Flow 2026.04. SPE1 has no mobile water above its OWC; SPE9 has its transition zone.
"""
import copy
import csv
import gzip
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThreadPool

from arsnt_studio import mobile_water_data as mdata
from arsnt_studio.backend import Connection, StudyReader
from arsnt_studio.init_state_view import REPLACED
from arsnt_studio.init_view import NativeInitQCView
from arsnt_studio.sim_state_data import NotDeclared
from tests.test_init_qc_views import _full

REC = json.loads(gzip.decompress((Path(__file__).parent / 'fixtures' / 'init-mobile-water.json.gz').read_bytes()))
DECK = 1


def _second_region(d):
    d['regions'].append({'eqlnum': 2, 'owc_depth': None, 'cells': 5, 'status': 'not_evaluated',
                         'reason': 'the res model stores no OWC for this region'})


def _answer(name='SPE9', change=None) -> dict:
    d = copy.deepcopy(REC['answers'][name])
    if change:
        change(d)
    return d


def _parse(name='SPE9', change=None) -> dict:
    return mdata.parse_mobile_water(json.dumps(_answer(name, change)), 0, DECK)


@pytest.fixture
def core(monkeypatch, tmp_path):
    conn = Connection(config=tmp_path / 'arsnt.toml', database=tmp_path / 'opm.db', file_store=tmp_path / 'files',
                      working_dir=tmp_path)
    state = SimpleNamespace(conn=conn, asked=0, answer=_answer(), contract=REC['contract'], error='')

    def fake_init(self, connection):
        self.connection, self.contract = connection, state.contract

    def fake_run(cmd, cancel=None, **_):
        assert cmd[3:] == ['deck', 'init-mobile-water', str(DECK), '--json']
        state.asked += 1
        return SimpleNamespace(returncode=1 if state.error else 0, stderr=state.error,
                               stdout='' if state.error else json.dumps(state.answer))
    monkeypatch.setattr(StudyReader, '__init__', fake_init)
    monkeypatch.setattr(StudyReader, '_verified_cli', lambda self: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))
    monkeypatch.setattr('arsnt_studio.backend.run_core', fake_run)
    yield state
    QThreadPool.globalInstance().waitForDone(5000)


@pytest.fixture
def page(qtbot, core):
    p = NativeInitQCView()
    qtbot.addWidget(p)
    p.resize(1500, 950)
    p.show()
    return p


def _open(qtbot, page, core, sha=None):
    ds = _full()
    ds['init_view']['view_sha256'] = sha or core.answer['view_sha256']
    page.target = (core.conn, DECK)
    page.set_dataset(ds)
    assert page.mobile_water.data is None
    page.plot_tabs.setCurrentWidget(page.mobile_water)
    qtbot.waitUntil(lambda: not page.mobile_water.busy, timeout=10000)
    return page.mobile_water


# --- Core's answer ---

def test_core_s_declaration_is_accepted_and_an_older_core_s_is_told():
    mdata.check_mobile_water_declaration(REC['contract'])
    with pytest.raises(NotDeclared, match='Update Core'):
        mdata.check_mobile_water_declaration({'commands': {}})
    with pytest.raises(ValueError, match='command declaration'):
        mdata.check_mobile_water_declaration({'commands': {'deck init-mobile-water': {'args': '', 'json': []}}})


@pytest.mark.parametrize('change, says', [
    (lambda d: d['deck'].update(id=9), 'deck id mismatch'),
    (lambda d: d.pop('regions'), 'missing top-level fields: regions'),
    (lambda d: d.update(view_sha256=''), 'view_sha256'),
    (lambda d: d['regions'][0].pop('mobile'), 'above, mobile'),
    (lambda d: d['regions'][0].update(max_excess='big'), 'max_excess'),
    (lambda d: d['regions'][0]['bins'][0].pop('above'), 'bins need'),
    (lambda d: d['regions'][0].update(status='not_evaluated', reason=None), 'its reason'),
])
def test_an_answer_of_the_wrong_shape_is_refused(change, says):
    with pytest.raises(ValueError, match=says):
        _parse(change=change)


def test_the_plot_is_core_s_bins():
    d = _parse()
    fig, r = mdata.depth_figure(d, 1), d['regions'][0]
    above, mobile = fig['data']
    assert above['x'] == [b['above']['pore_volume'] for b in r['bins']]
    assert mobile['x'] == [b['mobile']['pore_volume'] for b in r['bins']]
    top, bottom = fig['layout']['yaxis']['range']
    assert top > r['owc_depth'] > bottom and 'Depth (ft)' == fig['layout']['yaxis']['title']['text']
    assert 'not judged' in fig['layout']['title']['text'] and fig['layout']['annotations'][0]['text'] == 'OWC 9950'


def test_the_notes():
    assert 'transition zone' in mdata.note(_parse(), 1) and 'stored saturation tables' in mdata.note(_parse(), 1)
    scaled = _parse(change=lambda d: d.update(swcr_source='init', endpoint_scaling=True))
    assert "Flow's own per cell" in mdata.note(scaled, 1)
    two = _parse(change=_second_region)
    assert mdata.note(two, 2) == 'not evaluated: the res model stores no OWC for this region'
    assert mdata.depth_figure(two, 2) is None


def test_the_csv_has_the_regions_and_their_bins():
    d = _parse(change=_second_region)
    rows = list(csv.DictReader(io.StringIO(mdata.export_csv(d))))
    regions, bins = ([r for r in rows if r['Row'] == k] for k in ('region', 'depth bin'))
    assert [(r['EQLNUM'], r['Cells Above OWC'], r['Cells With Mobile Water']) for r in regions] == [
        ('1', '6025', '4325'), ('2', '', '')]
    assert 'no OWC' in regions[1]['Reason'] and len(bins) == len(d['regions'][0]['bins'])
    assert sum(int(b['Cells With Mobile Water']) for b in bins) == 4325


# --- the tab ---

def test_it_reads_when_opened_and_draws(qtbot, page, core, tmp_path):
    _second_region(core.answer)
    v = _open(qtbot, page, core)
    assert core.asked == 1 and v.tree.topLevelItemCount() == 2 and v.canvas._figure is not None
    v.region_combo.setCurrentIndex(1)
    assert v.canvas._figure is None and 'no OWC' in v.note_label.text()
    assert v.export_csv(tmp_path / 'm.csv').read_text().startswith('Row,Bin Top')
    page.plot_tabs.setCurrentIndex(0)
    page.plot_tabs.setCurrentWidget(v)
    assert core.asked == 1                                                  # the same view: not read again
    page.invalidate()
    assert v.data is None and v.target is None and not v.export_btn.isEnabled()


def test_no_mobile_water_is_drawn_as_none(qtbot, page, core):
    core.answer = _answer('SPE1')
    v = _open(qtbot, page, core)
    assert set(v.canvas._figure['data'][1]['x']) == {0.0}


def test_a_view_made_again_or_no_longer_the_deck_s(qtbot, page, core):
    v = _open(qtbot, page, core, sha='b' * 64)
    assert v.note_label.text() == REPLACED and v.data is None and v.canvas._figure is None
    page.invalidate()
    core.answer.update(view_current=False, view_not_current_reason='its deck file changed')
    v = _open(qtbot, page, core)
    assert v.data is not None and 'its deck file changed' in v.note_label.text()


def test_a_refusal_and_an_older_core(qtbot, page, core):
    core.error = 'no initialization view'
    v = _open(qtbot, page, core)
    assert 'Could not read the mobile water' in v.note_label.text() and 'no initialization view' in v.note_label.text()
    core.contract, asked = {'commands': {}}, core.asked
    page.invalidate()
    v = _open(qtbot, page, core)
    assert v.note_label.text() == mdata.NOT_DECLARED and core.asked == asked


def test_the_tab_doesn_t_make_the_page_taller(qtbot, page, core):
    _open(qtbot, page, core)
    tabs = page.plot_tabs
    with_it = tabs.sizeHint().height(), tabs.minimumSizeHint().height()
    tabs.removeTab(tabs.indexOf(page.mobile_water))
    assert with_it == (tabs.sizeHint().height(), tabs.minimumSizeHint().height())
