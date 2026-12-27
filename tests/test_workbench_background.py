"""The workbench reads Core off the GUI thread and drops late answers (#214).

Core's recorded answers (tests/fixtures/geo-map-layer.json.gz, Core's synthetic imported grid) through a client that
can hold an answer back until the test lets it go, so what the workbench shows while it waits, and which answer wins,
can be seen. These tests are marked core_async: nothing waits for Core but the test itself.
"""
import threading

import pytest

from arsnt_studio.review_client import ReviewClientError
from arsnt_studio.workbench import NativeQCWorkbench
from test_geo_map_layer import MAP, _replay, _trace, _centre

pytestmark = pytest.mark.core_async
LAYER3 = {**MAP, 'layer': 3}


class Gated:
    """Core's answers, with chosen views held back (hold) or refused (fail) until released."""

    def __init__(self, inner):
        self.inner = inner
        self.release = threading.Event()
        self.hold = lambda spec: False
        self.fail = lambda spec: False
        self.views: list[dict] = []

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def view(self, spec):
        self.views.append(dict(spec))
        if self.hold(spec):
            assert self.release.wait(20), 'the test never let the answer go'
        if self.fail(spec):
            raise ReviewClientError('refused by the test')
        return self.inner.view(spec)

    def locate(self, spec, role, point):
        self.views.append({'locate': role})
        return self.inner.locate(spec, role, point)


@pytest.fixture
def core():
    r = _replay('imported')
    g = Gated(r.client)
    yield g
    g.release.set()
    r.close()


def _workbench(qtbot, core):
    w = NativeQCWorkbench()
    qtbot.addWidget(w)
    w.resize(1100, 760)
    w.show()
    w.set_active(True)
    w.attach_client(core, 1)
    assert w.wait_for_core()
    return w


def _ask(w, spec):
    """The controls as an engineer sets them, then Core asked (not waited for)."""
    w._building_controls = True
    w.view_combo.setCurrentText(spec['fig'])
    w._building_controls = False
    w._rebuild_view_controls()
    w._restore_controls(w._checked_selection(spec, w._meta or {}, False))
    w._fetch_and_render_view()


def _layer(spec):
    return (spec or {}).get('layer')


def test_the_window_stays_live_while_core_answers(qtbot, core):
    w = _workbench(qtbot, core)
    _ask(w, MAP)
    assert w.wait_for_core() and _layer(w._current_spec) == 1
    messages = []
    w.status_message.connect(messages.append)
    core.hold = lambda spec: spec.get('layer') == 3
    _ask(w, LAYER3)
    assert w.core_busy() and w.canvas.busy_text == 'Asking ARSNT Core…'
    assert messages[-1] == 'Asking ARSNT Core for view layer_map…'
    shown = w.canvas._figure
    for _ in range(5):                                    # the GUI thread is free: it paints and answers events
        qtbot.wait(20)
        w.canvas.grab()
    assert w.canvas._figure is shown and _layer(w._current_spec) == 1     # the last picture, kept
    w._arg_widgets['log'].setChecked(False)               # controls still usable
    core.release.set()
    assert w.wait_for_core()
    assert _layer(w._current_spec) == 3 and w.canvas.busy_text == '' and not w.core_busy()


def test_a_newer_view_wins_and_the_older_answer_is_never_shown(qtbot, core, monkeypatch):
    w = _workbench(qtbot, core)
    _ask(w, MAP)
    assert w.wait_for_core()
    answered = []
    original = NativeQCWorkbench._view_answered
    monkeypatch.setattr(NativeQCWorkbench, '_view_answered',
                        lambda self, spec, res, exc: answered.append(_layer(spec)) or original(self, spec, res, exc))
    core.hold = lambda spec: spec.get('layer') == 3
    _ask(w, LAYER3)                                       # slow
    _ask(w, MAP)                                          # then the engineer goes back to layer 1
    core.release.set()
    assert w.wait_for_core()
    assert [v.get('layer') for v in core.views[-2:]] == [3, 1]    # both asked, one at a time, in order
    assert answered == [1] and _layer(w._current_spec) == 1        # layer 3's answer came first, and was dropped


def test_an_error_for_an_older_view_is_never_shown(qtbot, core):
    w = _workbench(qtbot, core)
    _ask(w, MAP)
    assert w.wait_for_core()
    core.hold = core.fail = lambda spec: spec.get('layer') == 3
    _ask(w, LAYER3)
    _ask(w, MAP)
    core.release.set()
    assert w.wait_for_core()
    assert 'Core could not render' not in w.canvas._empty_text and w.canvas._subplots
    assert _layer(w._current_spec) == 1
    core.hold = lambda spec: False                        # the newest one refused: said, as before
    _ask(w, LAYER3)
    assert w.wait_for_core()
    assert w.canvas._empty_text.startswith('Core could not render view "layer_map"')


def test_a_click_while_a_view_is_coming_is_ignored(qtbot, core):
    w = _workbench(qtbot, core)
    _ask(w, MAP)
    assert w.wait_for_core()
    x, y = _centre(_trace(w._core_figure, 'layer'), 1 * 6 + 3)
    core.hold = lambda spec: spec.get('layer') == 3
    _ask(w, LAYER3)
    w._on_canvas_clicked('layer', {'x': round(x), 'y': round(y)})   # on the picture about to be replaced
    assert 'locate' not in w._core_pending
    core.release.set()
    assert w.wait_for_core()
    assert {'locate': 'layer'} not in core.views and w._active_anchor is None
    w._on_canvas_clicked('layer', {'x': round(x), 'y': round(y)})   # on layer 3 now: Core has no recorded answer
    assert w.wait_for_core() and {'locate': 'layer'} in core.views


def test_a_revision_change_drops_the_view_asked_of_the_old_one(qtbot, core, monkeypatch):
    w = _workbench(qtbot, core)
    _ask(w, MAP)
    assert w.wait_for_core()
    answered = []
    original = NativeQCWorkbench._view_answered
    monkeypatch.setattr(NativeQCWorkbench, '_view_answered',
                        lambda self, spec, res, exc: answered.append(_layer(spec)) or original(self, spec, res, exc))
    core.hold = lambda spec: spec.get('layer') == 3
    _ask(w, LAYER3)
    w.reload_session()                                     # the revision read again while layer 3 is coming
    assert 'view' not in w._core_pending and 'session' in w._core_pending
    core.release.set()
    assert w.wait_for_core()
    assert [v.get('layer') for v in core.views if 'layer' in v].count(3) == 2    # asked before and after the reload
    assert answered == [3]                                 # only the reloaded revision's answer is shown
    assert _layer(w._current_spec) == 3                    # the controls kept, asked again


def test_another_session_drops_everything_pending(qtbot, core):
    w = _workbench(qtbot, core)
    _ask(w, MAP)
    assert w.wait_for_core()
    core.hold = lambda spec: spec.get('layer') == 3
    _ask(w, LAYER3)
    w._reset_session_view()                                # the session closed while Core works
    assert not w.core_busy() and w.canvas.busy_text == ''
    core.release.set()
    assert w.wait_for_core()
    w._core_pool.waitForDone(5000)
    qtbot.wait(50)
    assert w._current_spec is None and w.canvas._empty_text == 'No QC visualization session active.'
