"""Restart state reads (#252): a read a newer ask replaces is stopped, and Core's recent slice answers are kept.

The stopped reads run a real stand-in process, a Python that sleeps (or ignores SIGTERM), through Studio's own
`run_core`; the cache is checked against Core's recorded answers (tests/fixtures/sim-state.json.gz).
"""
import subprocess
import sys
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEvent

from arsnt_studio import backend
from arsnt_studio import sim_state_view as SV
from arsnt_studio.backend import Connection, CoreCancel, CoreCancelled
from test_sim_state import RUN, _ask_args, _idle, _view, core  # noqa: F401  (core is a fixture)
from test_sim_state_regions import FIP2, _choose, _region_args

REAL_RUN_CORE = backend.run_core                     # before any fixture replaces it
SLEEP = [sys.executable, '-c', 'import time; time.sleep(60)']
STUBBORN = [sys.executable, '-c', 'import signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); '
                                  'print("ready", flush=True); time.sleep(60)']


def _later(seconds, fn):
    t = threading.Timer(seconds, fn)
    t.start()
    return t


# ---- D1: Studio's Core runner

def test_without_a_cancel_core_runs_as_before():
    r = backend.run_core([sys.executable, '-c', 'print("ok")'], cwd=None, timeout=30)
    assert r.returncode == 0 and r.stdout.strip() == 'ok'
    c = CoreCancel()
    r = backend.run_core([sys.executable, '-c', 'import sys; print("no", file=sys.stderr); sys.exit(3)'], c,
                         cwd=None, timeout=30)
    assert (r.returncode, r.stdout, r.stderr.strip()) == (3, '', 'no')


def test_a_cancelled_read_ends_core_s_process(monkeypatch):
    procs = []
    real = subprocess.Popen
    monkeypatch.setattr(backend.subprocess, 'Popen', lambda *a, **k: procs.append(real(*a, **k)) or procs[-1])
    c = CoreCancel()
    t0 = time.monotonic()
    _later(0.3, c.cancel)
    with pytest.raises(CoreCancelled):
        backend.run_core(SLEEP, c, cwd=None, timeout=30)
    assert time.monotonic() - t0 < 10 and procs[0].poll() is not None


def test_a_process_that_ignores_terminate_is_killed(monkeypatch):
    monkeypatch.setattr(CoreCancel, 'STOP_GRACE', 0.3)
    procs = []
    real = subprocess.Popen
    monkeypatch.setattr(backend.subprocess, 'Popen', lambda *a, **k: procs.append(real(*a, **k)) or procs[-1])
    c = CoreCancel()

    def cancel_when_ready():
        while not procs:
            time.sleep(0.02)
        time.sleep(0.5)                                 # past the stand-in's SIGTERM handler being set
        c.cancel()
    _later(0, cancel_when_ready)
    with pytest.raises(CoreCancelled):
        backend.run_core(STUBBORN, c, cwd=None, timeout=30)
    assert procs[0].returncode == -9


def test_a_read_asked_after_cancel_starts_no_core(monkeypatch):
    monkeypatch.setattr(backend.subprocess, 'Popen', lambda *a, **k: pytest.fail('Core started'))
    c = CoreCancel()
    c.cancel()
    with pytest.raises(CoreCancelled):
        backend.run_core(SLEEP, c, cwd=None, timeout=30)


# ---- D1: the view stops what a newer ask replaces

@pytest.fixture
def slow(core, monkeypatch):
    """The asks `slow.held` names run a real sleeping process through the real run_core; the rest are Core's
    recorded answers. `slow.stopped` lists the asks whose read was cancelled, `slow.procs` their processes."""
    state = core
    state.held, state.stopped, state.procs = set(), [], []
    recorded, real_popen = backend.run_core, subprocess.Popen            # the core fixture's recorded answers

    def run(cmd, cancel=None, **kw):
        args = cmd[cmd.index('--json') + 1:]
        if tuple(args) not in state.held:
            return recorded(cmd, cancel, **kw)
        state.asked.append(args)
        try:
            return REAL_RUN_CORE(SLEEP, cancel, cwd=None, timeout=30)
        except CoreCancelled:
            state.stopped.append(args)
            raise
    monkeypatch.setattr(backend.subprocess, 'Popen', lambda *a, **k: state.procs.append(real_popen(*a, **k))
                        or state.procs[-1])
    monkeypatch.setattr('arsnt_studio.backend.run_core', run)
    yield state


def test_a_newer_ask_stops_the_pending_read_and_is_shown(qtbot, slow):
    v = _view(qtbot, slow)
    slow.held.add(tuple(_ask_args(0, 'PRESSURE', 'layer', 2)))
    v.index_spin.setValue(2)
    qtbot.waitUntil(lambda: bool(slow.procs), timeout=10000)
    v.axis_combo.setCurrentIndex(v.axis_combo.findData('row'))             # row 1: answered by Core
    _idle(qtbot, v)
    qtbot.waitUntil(lambda: slow.stopped == [_ask_args(0, 'PRESSURE', 'layer', 2)], timeout=10000)
    qtbot.waitUntil(lambda: slow.procs[0].poll() is not None, timeout=10000)
    assert (v.slice['slice']['axis'], v.slice['slice']['index']) == ('row', v.index_spin.value())
    assert SV.BUSY_TEXT not in v.status_label.text() and 'Core\'s values' in v.status_label.text()


def test_no_read_outlives_the_view(qtbot, slow):
    v = _view(qtbot, slow)
    slow.held.add(tuple(_ask_args(0, 'PRESSURE', 'layer', 2)))
    v.index_spin.setValue(2)
    qtbot.waitUntil(lambda: bool(slow.procs), timeout=10000)
    v.close()
    v.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    qtbot.waitUntil(lambda: slow.procs[0].poll() is not None and bool(slow.stopped), timeout=10000)


def test_a_new_run_stops_the_pending_read(qtbot, slow):
    v = _view(qtbot, slow)
    slow.held.add(tuple(_ask_args(0, 'PRESSURE', 'layer', 2)))
    v.index_spin.setValue(2)
    qtbot.waitUntil(lambda: bool(slow.procs), timeout=10000)
    v.invalidate()
    qtbot.waitUntil(lambda: slow.procs[0].poll() is not None and bool(slow.stopped), timeout=10000)
    assert not v.busy and not v._cancels


# ---- D2-D4: the cache

def test_a_slice_asked_again_comes_from_the_cache(qtbot, core):
    v = _view(qtbot, core)
    first, fig = v.slice, v.canvas._figure
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    core.asked.clear()
    v.index_spin.setValue(1)
    _idle(qtbot, v)
    assert core.asked == []
    assert v.slice == first and v.canvas._figure == fig
    assert v.status_label.text().endswith(" · from this session's cache: Refresh to read again")
    v.slice['values'][0][0] = -1                                             # a copy: the kept answer is Core's
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    v.index_spin.setValue(1)
    _idle(qtbot, v)
    assert v.slice == first and core.asked == []


def test_a_fresh_read_has_no_cache_note(qtbot, core):
    v = _view(qtbot, core)
    assert 'cache' not in v.status_label.text()


def test_the_oldest_used_answer_goes_past_32(qtbot, core):
    v = _view(qtbot, core)
    v._cache.clear()
    for i in range(SV.CACHE_SIZE):
        v._keep((0, 'K', 'layer', i, None), {'i': i})
    v._cached((0, 'K', 'layer', 0, None))                                    # used: now the newest
    v._keep((0, 'K', 'layer', 99, None), {'i': 99})
    assert len(v._cache) == SV.CACHE_SIZE == 32
    assert (0, 'K', 'layer', 1, None) not in v._cache and (0, 'K', 'layer', 0, None) in v._cache


@pytest.mark.parametrize('how', ['refresh', 'new run', 'new listing'])
def test_the_cache_goes_with_refresh_a_new_run_or_listing(qtbot, core, how):
    v = _view(qtbot, core)
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    assert len(v._cache) == 2
    core.asked.clear()
    if how == 'refresh':
        v.refresh()
    elif how == 'new run':
        v.load(core.conn, RUN)
    else:
        v._ask(())
    _idle(qtbot, v)
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    assert core.asked[0] == [] and _ask_args(0, 'PRESSURE', 'layer', 2) in core.asked   # read again, not kept
    assert "cache" not in v.status_label.text()


def test_changed_storage_paths_send_the_ask_to_core(qtbot, core, monkeypatch):
    v = _view(qtbot, core)
    v.index_spin.setValue(2)
    _idle(qtbot, v)
    core.asked.clear()
    other = Connection(config=core.conn.config, database=core.conn.database.with_name('other.db'),
                       file_store=core.conn.file_store, working_dir=core.conn.working_dir)
    monkeypatch.setattr(Connection, 'load', classmethod(lambda cls, p: other))
    v.index_spin.setValue(1)
    _idle(qtbot, v)
    assert not v._cache and core.asked == []                # Studio's own check refuses before Core starts
    assert 'Workspace storage paths changed' in v.status_label.text()


def test_a_refusal_is_not_kept(qtbot, core):
    v = _view(qtbot, core)
    v._ask((1, 'SOIL', 'layer', 1))
    _idle(qtbot, v)
    assert (1, 'SOIL', 'layer', 1, None) not in v._cache
    core.asked.clear()
    v._ask((1, 'SOIL', 'layer', 1))
    _idle(qtbot, v)
    assert core.asked == [_ask_args(1, 'SOIL', 'layer', 1)]


def test_a_region_slice_takes_its_whole_slice_from_the_cache(qtbot, core):
    v = _view(qtbot, core)
    core.asked.clear()
    _choose(qtbot, v, FIP2)
    _idle(qtbot, v)
    assert core.asked == [_region_args(0, 'PRESSURE', 'layer', 1, FIP2)]    # the whole layer 1 was just shown
    assert v.slice['outside'] == [[True, True, False], [True, False, False]]
    core.asked.clear()
    _choose(qtbot, v, None)
    _idle(qtbot, v)
    _choose(qtbot, v, FIP2)
    _idle(qtbot, v)
    assert core.asked == [] and v.slice['outside'] == [[True, True, False], [True, False, False]]
    assert "from this session's cache" in v.status_label.text()
