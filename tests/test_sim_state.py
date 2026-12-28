"""Restart state slices of a stored simulation run (#219), against Core's own recorded answers.

tests/fixtures/sim-state.json.gz: Core's `arsnt results state` (agugun/arsnt#546, with #550's `geo`) on Core's
synthetic run, a 3 x 2 x 2 grid with cell (2, 2, 1) inactive. Each PRESSURE value is 100 * step + the cell's global
index, so a value says which cell it is drawn in. Recorded by tools/record_sim_state_fixture.py.
"""
import copy
import gzip
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPointF, QThreadPool

from arsnt_studio import sim_state_data as ssd
from arsnt_studio.backend import Connection, StudyReader
from arsnt_studio.sim_state_view import BUSY_TEXT, NativeSimStateView

FIXTURE = Path(__file__).parent / 'fixtures' / 'sim-state.json.gz'
REC = json.loads(gzip.open(FIXTURE, 'rt', encoding='utf-8').read())
RUN = REC['run_id']
CONTRACT = {'commands': REC['contract']}


def _answer(ask: list[str]):
    c = next(c for c in REC['calls'] if c['args'] == ask)
    return SimpleNamespace(returncode=c['code'], stdout=c['stdout'], stderr=c['stderr'])


def _ask_args(step, kw, axis, index):
    return ['--step', str(step), '--kw', kw, f'--{axis}', str(index)]


def _parsed(ask=()):
    a = _answer(_ask_args(*ask) if ask else [])
    if not ask:
        return ssd.parse_listing(a.stdout, a.returncode, RUN, a.stderr)
    return ssd.parse_slice(a.stdout, a.returncode, RUN, *ask, a.stderr)


@pytest.fixture
def core(monkeypatch, tmp_path):
    """Studio's real reader and view, with Core's CLI answered from the recording; `hold` keeps an answer back."""
    conn = Connection(config=tmp_path / 'arsnt.toml', database=tmp_path / 'opm.db', file_store=tmp_path / 'files',
                      working_dir=tmp_path)
    state = SimpleNamespace(conn=conn, asked=[], hold=lambda args: False, release=threading.Event(),
                            contract=CONTRACT)

    def fake_init(self, connection):
        self.connection = connection
        self.contract = state.contract

    def fake_run(cmd, **kwargs):
        args = cmd[cmd.index('--json') + 1:]
        state.asked.append(args)
        if state.hold(args):
            assert state.release.wait(20)
        return _answer(args)
    monkeypatch.setattr(StudyReader, '__init__', fake_init)
    monkeypatch.setattr(StudyReader, '_verified_cli', lambda self: '/usr/bin/arsnt')
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: conn))
    monkeypatch.setattr('arsnt_studio.backend.subprocess.run', fake_run)
    monkeypatch.setattr('arsnt_studio.backend.run_core', lambda cmd, cancel=None, **kw: fake_run(cmd, **kw))
    yield state
    state.release.set()
    QThreadPool.globalInstance().waitForDone(5000)


def _view(qtbot, core):
    v = NativeSimStateView()
    qtbot.addWidget(v)
    v.resize(1000, 640)
    v.show()
    v.load(core.conn, RUN)
    qtbot.waitUntil(lambda: v.slice is not None and not v.busy, timeout=10000)
    return v


def _idle(qtbot, v):
    qtbot.waitUntil(lambda: not v.busy, timeout=10000)


# ---- the contract and Core's answers

def test_the_declaration_is_checked_and_an_older_core_gets_a_notice():
    ssd.check_state_declaration(CONTRACT)
    with pytest.raises(ssd.NotDeclared, match='does not declare restart state slices'):
        ssd.check_state_declaration({'commands': {}})
    bad = copy.deepcopy(CONTRACT)
    bad['commands']['results state']['json'] = ['run']
    with pytest.raises(ValueError, match='command declaration'):
        ssd.check_state_declaration(bad)


def test_the_listing_and_slices_from_core_are_valid():
    listing = _parsed()
    assert [(s['index'], s['keywords']) for s in listing['steps']] == [(0, ['PRESSURE']), (1, ['PRESSURE', 'SWAT'])]
    sl = _parsed((1, 'PRESSURE', 'layer', 1))
    assert sl['values'] == [[100.0, 101.0, 102.0], [103.0, None, 105.0]] and sl['unit'] == 'barsa'
    assert sl['files']['UNRST']['path'] == '<workspace>/main/run1/CASE.UNRST'


@pytest.mark.parametrize('mutate, says', [
    (lambda d: d['values'][0].pop(), 'rows x columns'),
    (lambda d: d['stats'].update(count=9), 'stats must match'),
    (lambda d: d['stats'].update(inactive=0), 'stats must match'),
    (lambda d: d['slice'].update(index=2), 'slice mismatch'),
    (lambda d: d['run'].update(id=99), 'run id mismatch'),
    (lambda d: d.update(unit=None), 'a missing unit needs a reason'),
    (lambda d: d['files'].pop('EGRID'), 'files must name'),
])
def test_a_slice_that_doesnt_hold_together_is_refused(mutate, says):
    a = _answer(_ask_args(1, 'PRESSURE', 'layer', 1))
    d = json.loads(a.stdout)
    mutate(d)
    with pytest.raises(ValueError, match=says):
        ssd.parse_slice(json.dumps(d), 0, RUN, 1, 'PRESSURE', 'layer', 1)


def test_core_s_refusal_is_passed_on_verbatim():
    a = _answer(_ask_args(1, 'SOIL', 'layer', 1))
    with pytest.raises(ValueError, match='has no cell keyword SOIL; it has PRESSURE, SWAT'):
        ssd.parse_slice(a.stdout, a.returncode, RUN, 1, 'SOIL', 'layer', 1, a.stderr)


def test_the_reader_asks_core_exactly(core):
    reader = StudyReader(core.conn)
    reader.read_sim_state(RUN)
    reader.read_sim_state(RUN, 0, 'PRESSURE', 'row', 2)
    assert core.asked == [[], ['--step', '0', '--kw', 'PRESSURE', '--row', '2']]
    with pytest.raises(ValueError, match='needs a step, a keyword'):
        reader.read_sim_state(RUN, 0, 'PRESSURE', 'diagonal', 2)


def test_the_figure_is_core_s_values_on_index_axes_with_the_slice_s_own_range():
    fig = ssd.figure(_parsed((0, 'PRESSURE', 'row', 2)))
    grey, values = fig['data']
    assert grey['meta']['role'] == 'inactive' and grey['z'] == [[None, 0, None], [None, None, None]]
    assert values['z'] == [[3.0, None, 5.0], [9.0, 10.0, 11.0]]
    assert (values['zmin'], values['zmax']) == (3.0, 11.0)                    # Core's min and max of this slice
    assert fig['layout']['xaxis']['title']['text'] == 'I' and fig['layout']['yaxis']['title']['text'] == 'K'
    assert fig['layout']['yaxis']['autorange'] == 'reversed'


# ---- the view

def test_the_view_follows_the_listing_and_draws_the_first_slice(qtbot, core):
    v = _view(qtbot, core)
    assert [v.step_combo.itemText(i) for i in range(v.step_combo.count())] == \
        ['step 0 · 2025-01-01 · 0 days', 'step 1 · 2025-02-01 · 31 days']
    assert v.kw_combo.currentText() == 'PRESSURE' and v.axis_combo.currentData() == 'layer'
    assert v.index_spin.maximum() == 2
    assert core.asked == [[], ['--step', '0', '--kw', 'PRESSURE', '--layer', '1']]
    assert v.fields['Unit'].text() == 'barsa (Eclipse METRIC)'
    assert v.fields['Inactive cells'].text() == '1' and v.fields['Cells with a value'].text() == '5'
    assert v.fields['UNRST'].text().startswith('<workspace>/main/run1/CASE.UNRST\n10,980 bytes')
    v.step_combo.setCurrentIndex(1)
    _idle(qtbot, v)
    assert [v.kw_combo.itemText(i) for i in range(v.kw_combo.count())] == ['PRESSURE', 'SWAT']
    v.axis_combo.setCurrentIndex(2)                                        # Column I: I runs 1 to 3
    _idle(qtbot, v)
    assert v.index_spin.maximum() == 3


def _px(v, i_col, j_row):
    v.canvas.grab()
    sp = v.canvas._subplots[0]
    return v.canvas._data_to_px(sp, i_col, j_row)


def test_values_are_drawn_in_their_cells_and_the_inactive_cell_is_grey(qtbot, core):
    v = _view(qtbot, core)
    img = v.canvas.grab().toImage()
    ratio = img.width() / v.canvas.width()
    grey = img.pixelColor(*(int(c * ratio) for c in (_px(v, 2, 2).x(), _px(v, 2, 2).y())))
    assert grey.name().upper() == ssd.INACTIVE_GREY
    low = img.pixelColor(*(int(c * ratio) for c in (_px(v, 1, 1).x(), _px(v, 1, 1).y())))
    high = img.pixelColor(*(int(c * ratio) for c in (_px(v, 3, 2).x(), _px(v, 3, 2).y())))
    assert low != high and low.name().upper() != ssd.INACTIVE_GREY       # the slice's min and max ends


def test_the_hover_names_the_cell_value_and_unit(qtbot, core):
    v = _view(qtbot, core)
    assert v.canvas.cell_text_at(_px(v, 3, 1)) == 'I 3  J 1  K 1   PRESSURE 2 barsa   warn · geometry: thin cells'
    assert v.canvas.cell_text_at(_px(v, 2, 2)) == 'I 2  J 2  K 1   inactive cell   warn · geometry: thin cells'
    v.axis_combo.setCurrentIndex(1)                                        # Row J 1: K down, I across
    _idle(qtbot, v)
    assert v.canvas.cell_text_at(_px(v, 2, 2)) == ('I 2  J 1  K 2   PRESSURE 7 barsa'
                                                   '   warn · petrophysics: porosity range')


def test_core_s_refusal_is_shown_and_the_controls_stay(qtbot, core, monkeypatch):
    v = _view(qtbot, core)
    v._ask((1, 'SOIL', 'layer', 1))
    _idle(qtbot, v)
    assert 'has no cell keyword SOIL; it has PRESSURE, SWAT' in v.status_label.text()
    assert v.canvas.slice_data is None and v.step_combo.isEnabled()


def test_an_older_core_gets_a_notice_not_an_error(qtbot, core):
    core.contract = {'commands': {}}
    v = NativeSimStateView()
    qtbot.addWidget(v)
    v.load(core.conn, RUN)
    _idle(qtbot, v)
    assert v.status_label.text() == ssd.NOT_DECLARED and core.asked == [] and not v.step_combo.isEnabled()


def test_a_newer_slice_wins_and_the_older_answer_is_never_shown(qtbot, core):
    v = _view(qtbot, core)
    core.hold = lambda args: args == _ask_args(0, 'PRESSURE', 'layer', 2)
    v.index_spin.setValue(2)                                               # slow
    assert v.busy and v.status_label.text().startswith(BUSY_TEXT)
    assert v.canvas.busy_text == BUSY_TEXT and v.canvas.slice_data      # #214: the last picture stays, greyed
    v.axis_combo.setCurrentIndex(1)                                        # then Row J
    v.index_spin.setValue(2)
    core.release.set()
    _idle(qtbot, v)
    QThreadPool.globalInstance().waitForDone(5000)
    qtbot.wait(50)
    assert v.canvas.busy_text == ''
    assert v.slice['slice'] == {'axis': 'row', 'index': 2, 'rows': 'K', 'columns': 'I', 'shape': [2, 3]}


def test_the_workbench_reads_the_stored_run_s_restart_state_and_clears_it(qtbot, core, monkeypatch):
    from arsnt_studio.workbench import NativeQCWorkbench
    wb = NativeQCWorkbench()
    qtbot.addWidget(wb)
    wb.set_active(True)
    monkeypatch.setattr(wb.stored_sim, 'load', lambda c, rid: (setattr(wb.stored_sim, 'target', (c, rid)),
                                                               wb.stored_sim.changed.emit()))
    wb.open_stored_sim(core.conn, RUN)
    tabs = wb.stored_sim.plot_tabs
    assert tabs.tabText(tabs.indexOf(wb.sim_state)) == 'Restart state'
    qtbot.waitUntil(lambda: wb.sim_state.slice is not None, timeout=10000)
    assert wb.sim_state.target == (core.conn, RUN)
    wb.stored_sim.invalidate()
    assert wb.sim_state.target is None and wb.sim_state.slice is None


# ---------------------------------------------------------------- live Core
@pytest.mark.real_core
def test_live_core_answers_as_recorded(tmp_path):
    """Core's own CLI, in-process, on its synthetic run: the same answers as the recording (bar modification times),
    each one accepted by Studio's checks."""
    pytest.importorskip('arsnt')
    from arsnt import contract
    from arsnt.sim import state
    if 'results state' not in contract.COMMANDS or not hasattr(state, 'geo_qc'):
        pytest.skip('this Core is older than agugun/arsnt#578 (the recording carries its grid comparison, #222, its '
                    'well connections, #226, its regions, #228, and its geo QC findings, #231)')
    import importlib.util
    spec = importlib.util.spec_from_file_location('rec', Path(__file__).parent.parent / 'tools' /
                                                  'record_sim_state_fixture.py')
    rec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rec)
    rec.record(tmp_path / 'live.json.gz')
    live = json.loads(gzip.open(tmp_path / 'live.json.gz', 'rt', encoding='utf-8').read())
    ssd.check_state_declaration({'commands': live['contract']})

    def same(stdout):
        d = json.loads(stdout) if stdout else None
        for f in (d or {}).get('files', {}).values():
            f.pop('modified')
        qc = (((d or {}).get('geo') or {}).get('geo') or {}).get('qc')
        if qc:
            qc['file'].pop('modified')                                       # #231: the summary's time too
        return d
    assert [c['args'] for c in live['calls']] == [c['args'] for c in REC['calls']]
    for got, want in zip(live['calls'], REC['calls']):
        assert (got['code'], got['stderr'], same(got['stdout'])) == (want['code'], want['stderr'], same(want['stdout']))
        if got['code'] == 0:
            args = got['args']
            if not args:
                ssd.parse_listing(got['stdout'], 0, live['run_id'])
            else:
                region = None
                if '--region' in args:                                         # #228
                    kw, value = args[args.index('--region') + 1].split('=')
                    region = (kw, int(value))
                ssd.parse_slice(got['stdout'], 0, live['run_id'], int(args[1]), args[3], args[4][2:], int(args[5]),
                                region=region)
    assert sorted(live['geo_runs']) == sorted(REC['geo_runs'])           # #222: Core's comparison of the grids
    for name, got in live['geo_runs'].items():
        want = REC['geo_runs'][name]
        assert same(got['listing']['stdout']) == same(want['listing']['stdout'])
        assert ssd.parse_listing(got['listing']['stdout'], 0, got['run_id'])['geo_link']['geo'] is not None
    for name, got in live['slices'].items():                              # #226: Core's reason for unread wells
        want = REC['slices'][name]
        assert same(got['slice']['stdout']) == same(want['slice']['stdout'])
