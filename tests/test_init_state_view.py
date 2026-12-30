"""#298: the initialization view's Initial State tab, on Core's `deck init-state` (agugun/arsnt#747).

Core's answers are its recorded restart state answers (tests/fixtures/sim-state.json.gz) at step 0, put in the shape
`deck init-state` gives them in: `deck` and `view_sha256` for `run`, one step, no connections.
"""
import json
import threading
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThreadPool

from arsnt_studio import sim_state_data as ssd
from arsnt_studio.backend import Connection, StudyReader
from arsnt_studio.init_state_view import REPLACED, NativeInitStateView
from arsnt_studio.init_view import NativeInitQCView
from tests.test_init_qc_views import _full
from tests.test_sim_state import REC

DECK = 1
SHA = 'a' * 64
DECLARED = {'args': ssd.INIT_ARGS, 'json': ['deck', 'view_sha256', 'files', 'grid', 'unit_system'], 'exit': {}}


def _payload(ask, sha=SHA, **listing):
    """Core's answer to `ask` (--kw … as Studio sends it), from the recording's step 0."""
    want = ['--step', '0', *ask] if ask else []
    c = next((c for c in REC['calls'] if c['args'] == want), None)
    if c is None or c['code']:
        return SimpleNamespace(returncode=1, stdout='', stderr='slice outside the grid')
    d = json.loads(c['stdout'])
    del d['run']
    d.update(deck={'id': DECK, 'name': 'SYNTH', 'status': 'validated'}, view_sha256=sha)
    d.pop('connections', None)
    if not ask:
        d['steps'] = d['steps'][:1]
        d.update({'view_current': True, 'view_not_current_reason': None, **listing})
    return SimpleNamespace(returncode=0, stdout=json.dumps(d), stderr='')


@pytest.fixture
def core(monkeypatch, tmp_path):
    conn = Connection(config=tmp_path / 'arsnt.toml', database=tmp_path / 'opm.db', file_store=tmp_path / 'files',
                      working_dir=tmp_path)
    state = SimpleNamespace(conn=conn, asked=[], sha=SHA, listing={}, hold=lambda ask: False,
                            release=threading.Event(), contract={'commands': {'deck init-state': DECLARED}})

    def fake_init(self, connection):
        self.connection, self.contract = connection, state.contract

    def fake_run(cmd, cancel=None, **_):
        assert cmd[3:6] == ['deck', 'init-state', str(DECK)] and cmd[6] == '--json'
        ask = cmd[7:]
        state.asked.append(ask)
        answer = _payload(ask, state.sha, **({} if ask else state.listing))
        if state.hold(ask):
            assert state.release.wait(20)
        return answer
    monkeypatch.setattr(StudyReader, '__init__', fake_init)
    monkeypatch.setattr(StudyReader, '_verified_cli', lambda self: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))
    monkeypatch.setattr('arsnt_studio.backend.run_core', fake_run)
    yield state
    state.release.set()
    QThreadPool.globalInstance().waitForDone(5000)


def _idle(qtbot, v):
    qtbot.waitUntil(lambda: not v.busy, timeout=10000)


@pytest.fixture
def view(qtbot, core):
    v = NativeInitStateView()
    qtbot.addWidget(v)
    v.resize(1000, 640)
    v.show()
    v.load(core.conn, DECK, view_sha256=SHA)
    _idle(qtbot, v)
    return v


@pytest.fixture
def page(qtbot, core):
    p = NativeInitQCView()
    qtbot.addWidget(p)
    p.resize(1200, 900)
    p.show()
    return p


def _dataset(sha=SHA):
    ds = _full()
    ds['init_view']['view_sha256'] = sha
    return ds


def _show(p, core, ds):
    p.target = (core.conn, DECK)
    p.set_dataset(ds)


# ---- reading

@pytest.mark.parametrize('mutate, says', [
    (lambda d: d['deck'].update(id=9), 'deck id mismatch'),
    (lambda d: d.update(view_sha256=''), 'view_sha256'),
    (lambda d: d.pop('view_sha256'), 'missing top-level fields: view_sha256'),
    (lambda d: d.update(view_current='yes'), 'view_current'),
])
def test_an_answer_of_the_wrong_shape_is_refused(mutate, says):
    d = json.loads(_payload([]).stdout)
    mutate(d)
    with pytest.raises(ValueError, match=says):
        ssd.parse_listing(json.dumps(d), 0, DECK, owner='deck')


def test_the_reader_never_sends_a_step(core):
    r = StudyReader(core.conn)
    r.read_init_state(DECK, 0, 'PRESSURE', 'layer', 1, region=('FIPNUM', 2))
    assert core.asked == [['--kw', 'PRESSURE', '--layer', '1', '--region', 'FIPNUM=2']]
    with pytest.raises(ValueError, match='report step 0'):
        r.read_init_state(DECK, 1, 'PRESSURE', 'layer', 1)


# ---- the tab's view

def test_it_draws_core_s_slice_without_steps_or_wells(view, core):
    assert view.slice['values'] == [[0.0, 1.0, 2.0], [3.0, None, 5.0]]
    assert core.asked == [[], ['--kw', 'PRESSURE', '--layer', '1']]
    assert view.step_combo.isHidden() and view.step_label.isHidden() and view.wells_check.isHidden()
    assert not view.form.isRowVisible(view.fields['Wells in slice'])
    assert view.form.labelForField(view.fields['Run']).text() == 'Deck' and view.fields['Run'].text() == '#1 · SYNTH'
    assert view.currency_label.isHidden()


def test_a_row_and_a_region(qtbot, view):
    view.axis_combo.setCurrentIndex(1)
    _idle(qtbot, view)
    assert view.slice['slice']['axis'] == 'row'
    view.region_combo.setCurrentIndex(view.region_combo.findData('FIPNUM=2'))
    _idle(qtbot, view)
    assert view.slice['region']['value'] == 2 and view.slice['outside']


def test_a_pinned_cell_opens_in_the_geo_model(qtbot, view):
    view.pin(view.canvas.cell_at(2, 1))
    assert view.offered
    with qtbot.waitSignal(view.open_geo_cell) as got:
        view.open_geo_btn.click()
    assert got.args == [1, [2, 1, 1], "from deck #1's initial state"]


def test_a_view_no_longer_the_deck_s_is_drawn_with_a_notice(qtbot, core):
    core.listing = {'view_current': False, 'view_not_current_reason': 'its deck file changed'}
    v = NativeInitStateView()
    qtbot.addWidget(v)
    v.load(core.conn, DECK, view_sha256=SHA)
    _idle(qtbot, v)
    assert v.slice is not None and not v.currency_label.isHidden()
    assert 'its deck file changed' in v.currency_label.text() and 'arsnt deck init 1' in v.currency_label.text()
    v.invalidate()
    assert v.currency_label.isHidden()


@pytest.mark.parametrize('when', ['listing', 'slice'])
def test_a_view_made_again_is_never_drawn(qtbot, core, when):
    v = NativeInitStateView()
    qtbot.addWidget(v)
    if when == 'listing':
        core.sha = 'b' * 64
    v.load(core.conn, DECK, view_sha256=SHA)
    _idle(qtbot, v)
    if when == 'slice':
        assert v.slice is not None
        core.sha = 'b' * 64
        v.index_spin.setValue(2)
        _idle(qtbot, v)
    assert v.status_label.text() == REPLACED and v.slice is None and not v.kw_combo.isEnabled()


def test_core_s_refusal_and_an_older_core(qtbot, core, view):
    view._ask((0, 'SOIL', 'layer', 1, None))
    _idle(qtbot, view)
    assert 'Core refused the initial state' in view.status_label.text() and view.slice is None
    core.contract = {'commands': {}}
    core.asked.clear()
    view.load(core.conn, DECK)
    _idle(qtbot, view)
    assert view.status_label.text() == ssd.INIT_NOT_DECLARED and core.asked == []


# ---- on the initialization page

def test_the_tab_doesn_t_make_the_page_taller(page):
    """The workbench scrolls its pages at the tallest one's height: a taller page stretches every other view."""
    tabs = page.plot_tabs
    with_it = tabs.sizeHint().height(), tabs.minimumSizeHint().height()
    tabs.removeTab(tabs.indexOf(page.initial_state))
    assert with_it == (tabs.sizeHint().height(), tabs.minimumSizeHint().height())


def test_the_tab_reads_only_when_opened_and_again_for_new_data(qtbot, page, core):
    _show(page, core, _dataset())
    assert page.initial_state.target is None and core.asked == []
    page.plot_tabs.setCurrentWidget(page.initial_state)
    qtbot.waitUntil(lambda: page.initial_state.slice is not None, timeout=10000)
    asked = len(core.asked)
    page.plot_tabs.setCurrentIndex(0)
    page.plot_tabs.setCurrentWidget(page.initial_state)
    assert len(core.asked) == asked                                         # the same view: not read again
    core.sha = 'b' * 64                                                     # made again, and the page refreshed
    _show(page, core, _dataset('b' * 64))
    qtbot.waitUntil(lambda: page.initial_state.slice is not None, timeout=10000)
    assert page.initial_state.view_sha256 == 'b' * 64
    page.invalidate()
    assert page.initial_state.target is None and page.initial_state.slice is None


def test_a_page_without_a_view_says_so_and_asks_nothing(page, core):
    ds = _dataset()
    ds['init_view'].update(status='not_available', reason='init_view.json not found')
    page.plot_tabs.setCurrentWidget(page.initial_state)
    _show(page, core, ds)
    assert 'init_view.json not found' in page.initial_state.status_label.text() and core.asked == []


def test_leaving_the_page_drops_a_pending_answer(qtbot, page, core):
    core.hold = lambda ask: not ask
    page.plot_tabs.setCurrentWidget(page.initial_state)
    _show(page, core, _dataset())
    qtbot.waitUntil(lambda: core.asked == [[]], timeout=10000)
    page.invalidate()
    core.release.set()
    QThreadPool.globalInstance().waitForDone(5000)
    qtbot.wait(50)
    assert page.initial_state.listing is None and core.asked == [[]]


def test_the_cell_goes_on_through_the_page(qtbot, page, core):
    page.plot_tabs.setCurrentWidget(page.initial_state)
    _show(page, core, _dataset())
    qtbot.waitUntil(lambda: page.initial_state.slice is not None, timeout=10000)
    page.initial_state.pin(page.initial_state.canvas.cell_at(1, 1))
    with qtbot.waitSignal(page.open_geo_cell) as got:
        page.initial_state.open_geo_btn.click()
    assert got.args[2] == "from deck #1's initial state"


def test_an_array_core_adds_is_listed_and_drawn_with_its_unit(qtbot, core, monkeypatch):
    """#300: a remade view also has densities and the bubble point; the tab needs no change for them."""
    real = _payload

    def with_density(ask, sha=SHA, **listing):
        if not ask:
            answer = real(ask, sha, **listing)
            d = json.loads(answer.stdout)
            d['steps'][0]['keywords'] = ['OIL_DEN', *d['steps'][0]['keywords']]
        else:
            answer = real(['--kw', 'PRESSURE', *ask[2:]], sha)
            d = json.loads(answer.stdout)
            d.update(keyword=ask[1], unit='kg/m3')
        return SimpleNamespace(returncode=0, stdout=json.dumps(d), stderr='')
    monkeypatch.setitem(globals(), '_payload', with_density)
    v = NativeInitStateView()
    qtbot.addWidget(v)
    v.load(core.conn, DECK, view_sha256=SHA)
    _idle(qtbot, v)
    v.kw_combo.setCurrentIndex(v.kw_combo.findText('OIL_DEN'))
    _idle(qtbot, v)
    assert v.slice['keyword'] == 'OIL_DEN' and 'kg/m3' in v.status_label.text()
