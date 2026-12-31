"""#304: the initialization view's By Zone / Layer tab, on Core's `deck init-zones` (agugun/arsnt#757).

`fixtures/init-zones.json.gz` holds Core's declaration and its answers for SPE1 and SPE9, initialized by OPM Flow
2026.04. `SPE9_zoned` is Core's answer for the same SPE9 view given three made-up zones, as an imported grid has none.
"""
import copy
import csv
import gzip
import io
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThreadPool

from arsnt_studio import init_zones_data as zdata
from arsnt_studio.backend import Connection, StudyReader
from arsnt_studio.init_state_view import REPLACED
from arsnt_studio.init_view import NativeInitQCView
from arsnt_studio.sim_state_data import NotDeclared
from tests.test_init_qc_views import _full

REC = json.loads(gzip.decompress((Path(__file__).parent / 'fixtures' / 'init-zones.json.gz').read_bytes()))
DECK = 1


def _answer(name='SPE9_zoned', change=None) -> dict:
    d = copy.deepcopy(REC['answers'][name])
    if change:
        change(d)
    return d


def _parse(name='SPE9_zoned', change=None) -> dict:
    return zdata.parse_zones(json.dumps(_answer(name, change)), 0, DECK)


def _dataset(sha):
    ds = _full()
    ds['init_view']['view_sha256'] = sha
    return ds


@pytest.fixture
def core(monkeypatch, tmp_path):
    conn = Connection(config=tmp_path / 'arsnt.toml', database=tmp_path / 'opm.db', file_store=tmp_path / 'files',
                      working_dir=tmp_path)
    state = SimpleNamespace(conn=conn, asked=0, answer=_answer(), error='', contract=REC['contract'], hold=False,
                            release=threading.Event())

    def fake_init(self, connection):
        self.connection, self.contract = connection, state.contract

    def fake_run(cmd, cancel=None, **_):
        assert cmd[3:] == ['deck', 'init-zones', str(DECK), '--json']
        state.asked += 1
        answer = json.dumps(state.answer)
        if state.hold:
            assert state.release.wait(20)
        return SimpleNamespace(returncode=1 if state.error else 0, stdout='' if state.error else answer,
                               stderr=state.error)
    monkeypatch.setattr(StudyReader, '__init__', fake_init)
    monkeypatch.setattr(StudyReader, '_verified_cli', lambda self: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))
    monkeypatch.setattr('arsnt_studio.backend.run_core', fake_run)
    yield state
    state.release.set()
    QThreadPool.globalInstance().waitForDone(5000)


@pytest.fixture
def page(qtbot, core):
    p = NativeInitQCView()
    qtbot.addWidget(p)
    p.resize(1500, 950)
    p.show()
    return p


def _open(qtbot, page, core, sha=None):
    page.target = (core.conn, DECK)
    page.set_dataset(_dataset(sha or core.answer['view_sha256']))
    page.plot_tabs.setCurrentWidget(page.init_zones)
    qtbot.waitUntil(lambda: not page.init_zones.busy, timeout=10000)
    return page.init_zones


# --- Core's answer ---

def test_core_s_declaration_is_accepted_and_an_older_core_s_is_told():
    zdata.check_zones_declaration(REC['contract'])
    with pytest.raises(NotDeclared, match='Update Core'):
        zdata.check_zones_declaration({'commands': {}})
    with pytest.raises(ValueError, match='command declaration'):
        zdata.check_zones_declaration({'commands': {'deck init-zones': {'args': '<x>', 'json': []}}})


@pytest.mark.parametrize('change, says', [
    (lambda d: d['deck'].update(id=9), 'deck id mismatch'),
    (lambda d: d.pop('layers'), 'missing top-level fields: layers'),
    (lambda d: d.update(view_sha256=''), 'view_sha256'),
    (lambda d: d['layers']['rows'][0].update(last=99), 'within the grid'),
    (lambda d: d['layers']['rows'][0]['fluids'].pop('water'), 'each component'),
    (lambda d: d['layers']['rows'][0]['regions'].pop('SATNUM'), 'each region array'),
    (lambda d: d['zones']['rows'][0].pop('zone'), 'its name'),
])
def test_an_answer_of_the_wrong_shape_is_refused(change, says):
    with pytest.raises(ValueError, match=says):
        _parse(change=change)


@pytest.mark.parametrize('name, layers', [('SPE1', 3), ('SPE9', 15)])
def test_an_imported_grid_is_shown_by_layer(name, layers):
    d = _parse(name)
    fig = zdata.group_figure(d, 'layers', 'oil_total')
    assert fig['data'][0]['y'] == [r['fluids']['oil_total'] for r in d['layers']['rows']]
    assert fig['data'][0]['meta']['labels'] == [str(k) for k in range(1, layers + 1)]
    assert 'STB' in fig['layout']['title']['text'] and zdata.group_figure(d, 'zones', 'oil_total') is None
    assert 'no zones: geo version 1 stores no zones' in zdata.note(d, 'layers')
    assert 'oil_vaporized not evaluated: not written: RV' in zdata.note(d, 'layers')
    assert 'oil_vaporized' not in dict(zdata.quantities(d))


def test_many_layers_get_fewer_labels():
    def many(d):
        d['grid']['dims'][2] = 100
        d['layers']['rows'] = [{**d['layers']['rows'][0], 'first': k, 'last': k} for k in range(1, 101)]
    ticks = zdata.group_figure(_parse(change=many), 'layers', 'pore_volume')['layout']['xaxis']['ticktext']
    assert len(ticks) <= zdata.MAX_LABELS and ticks[:2] == ['1', '6']


def test_the_csv_has_zones_and_layers():
    d = _parse()
    rows = list(csv.reader(io.StringIO(zdata.export_csv(d, zdata.fluid_table))))
    assert rows[0][:6] == ['Grouped By', 'Name', 'First Layer', 'Last Layer', 'Cells', 'Pore Volume']
    assert [r[:4] for r in rows[1:5]] == [['zones', 'Upper', '1', '5'], ['zones', 'Middle', '6', '9'],
                                          ['zones', 'Lower', '10', '15'], ['zones', 'Sum', '', '']]
    assert [r[0] for r in rows[5:]] == ['layers'] * 16 and rows[4][4] == rows[-1][4] == '9000'
    regions = list(csv.reader(io.StringIO(zdata.export_csv(d, zdata.region_table))))
    assert regions[1][:5] == ['zones', 'Upper', 'PVTNUM', '1', '3000']


# --- the tab ---

def test_it_reads_when_opened_and_starts_on_zones(qtbot, page, core, tmp_path):
    page.target = (core.conn, DECK)
    page.set_dataset(_dataset(core.answer['view_sha256']))
    assert core.asked == 0
    v = _open(qtbot, page, core)
    assert core.asked == 1 and v.by_combo.currentData() == 'zones' and v.by_combo.count() == 2
    assert v.canvas._figure['data'][0]['meta']['labels'] == ['Upper', 'Middle', 'Lower']
    assert v.fluid_tree.topLevelItemCount() == 4 and v.fluid_tree.topLevelItem(3).text(0) == 'Sum'
    v.quantity_combo.setCurrentIndex(v.quantity_combo.findData('water'))
    assert v.canvas._figure['data'][0]['meta']['quantity'] == 'water'
    v.by_combo.setCurrentIndex(1)
    assert v.fluid_tree.topLevelItemCount() == 16 and v.canvas._figure['data'][0]['meta']['quantity'] == 'water'
    assert v.region_tree.topLevelItemCount() == len(zdata.region_table(v.data, 'layers')[1])
    assert v.export_csv(tmp_path / 'f.csv', zdata.fluid_table).read_text().startswith('Grouped By,Name')
    page.plot_tabs.setCurrentIndex(0)
    page.plot_tabs.setCurrentWidget(v)
    assert core.asked == 1                                                  # the same view: not read again


def test_without_zones_it_starts_on_layers(qtbot, page, core):
    core.answer = _answer('SPE1')
    v = _open(qtbot, page, core)
    assert [v.by_combo.itemData(i) for i in range(v.by_combo.count())] == ['layers']
    assert 'an imported grid has none' in v.note_label.text()


def test_a_view_made_again_is_never_drawn(qtbot, page, core):
    v = _open(qtbot, page, core, sha='b' * 64)
    assert v.note_label.text() == REPLACED and v.data is None and v.canvas._figure is None
    assert not v.export_fluids_btn.isEnabled()


def test_a_view_no_longer_the_deck_s_says_so(qtbot, page, core):
    core.answer.update(view_current=False, view_not_current_reason='its deck file changed')
    v = _open(qtbot, page, core)
    assert v.data is not None and 'its deck file changed' in v.note_label.text()
    assert 'arsnt deck init 1' in v.note_label.text()


def test_a_refusal_and_an_older_core(qtbot, page, core):
    core.error = 'the initialization view has no RPORV; make it again'
    v = _open(qtbot, page, core)
    assert 'Core refused the zones and layers' in v.note_label.text() and 'no RPORV' in v.note_label.text()
    core.contract, asked = {'commands': {}}, core.asked
    page.invalidate()
    v = _open(qtbot, page, core)
    assert v.note_label.text() == zdata.NOT_DECLARED and core.asked == asked


def test_leaving_the_page_drops_a_pending_answer(qtbot, page, core):
    core.hold = True
    page.target = (core.conn, DECK)
    page.set_dataset(_dataset(core.answer['view_sha256']))
    page.plot_tabs.setCurrentWidget(page.init_zones)
    qtbot.waitUntil(lambda: core.asked == 1, timeout=10000)
    page.invalidate()
    core.release.set()
    QThreadPool.globalInstance().waitForDone(5000)
    qtbot.wait(50)
    assert page.init_zones.data is None and page.init_zones.target is None


def test_the_tab_doesn_t_make_the_page_taller(qtbot, page, core):
    _open(qtbot, page, core)
    tabs = page.plot_tabs
    with_it = tabs.sizeHint().height(), tabs.minimumSizeHint().height()
    tabs.removeTab(tabs.indexOf(page.init_zones))
    assert with_it == (tabs.sizeHint().height(), tabs.minimumSizeHint().height())
