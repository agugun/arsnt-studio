# Studio #214 — the workbench reads Core off the GUI thread, dropping late answers (M2 #106)

Claude Code owns this issue. D1–D5 are as approved on the issue. Branch `feature/214-workbench-background-calls` from
Studio `main` 8e5bab1. Core reference: agugun/arsnt `main` 79b1dc5 (#544 merged). No Core change.

Environment: Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

`arsnt_studio/workbench.py`:
- **D1, reads off the GUI thread:** `reload_session` (meta and comments), `_fetch_and_render_view` and
  `_on_canvas_clicked` (locate) send their call to Core as a `_CoreCall` (`QRunnable`), and render its answer on the GUI
  thread through a queued signal (`_session_answered`, `_view_answered`, `_located`), with the same rendering code.
  - **One thread:** the workbench has its own `QThreadPool` of one thread, so reads reach Core one at a time and in order,
    as Core's own single-threaded server answers them (Core's connection asks its callers to serialise access).
  - **Writes unchanged:** comments, replies, approve and reject, and the decision's re-read of the version
    (`_why_not_now`), stay on the GUI thread.
- **D2, late answers dropped:** every read has a generation number and a key (`session`, `view`, `locate`). An answer is
  shown only if it's the newest of its key and the client is still the one it was asked of.
  - A reload drops pending views and clicks; a new view drops a pending click; a reset or another client drops everything.
  - Nothing is cancelled in Core.
- **D3, while waiting:**
  - **The picture:** the last picture stays, greyed, under "Asking ARSNT Core…" (`NativePlotCanvas.set_busy`).
  - **The status bar:** "Asking ARSNT Core for view layer_map…".
  - **Controls:** they stay usable.
  - **Clicks:** a click while a view or the session is pending is ignored.
- **Follow-ups:** what used to run right after a view (the zoom kept on reload, a comment's or finding's pin, cell actions
  after "open layer map") runs as the view's `after` callback, once its answer or error is shown, and not when it was
  dropped. Buttons update when the metadata arrives.
- `core_busy()` and `wait_for_core()` are public, for scripts and recorders.

Tests and tools:
- `tests/conftest.py`: an autouse fixture (`workbench_waits_for_core`) waits, after each workbench read a test starts
  (directly or through a widget), until the workbench is idle, through the real background path.
  - This is a change of plan from the issue's per-file helper. One existing test needed a change:
    `test_review_decision.py::test_back_to_the_task_the_review_was_opened_from` took the Workflow Graph's centre
    before the view had laid out. The wait lets events run afterwards, which moved it 4.5 px (against a 2 px
    tolerance), and `main` does the same once events run. The test now lets the view lay out before taking the
    centre. The back navigation itself is unchanged.
  - Tests marked `core_async` wait themselves.
- `tools/record_geo_filters_fixture.py`: `follow_core_reads()`, called by `recording_client`, does the same for the eight
  recorders that drive the workbench. The map-layer recorder re-recorded the same 14 calls in the same order.
- `tests/test_workbench_background.py`: 6 `core_async` tests with a client that holds answers back:
  - the window stays live while Core answers;
  - a newer view wins and the older answer is never shown;
  - an older view's error is never shown;
  - a click during a fetch is ignored;
  - a reload drops the old revision's view;
  - a reset drops everything.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_workbench_background.py`: 6 passed (three runs).
- **Geo workbench tests** (sections, map layer, depth sections, comment navigation, finding cells): 49 passed, 5 skipped.
- **Regression and live Core:** see the PR.

## Not verified

- **Real latency:** responsiveness against a real 1M-cell Core wasn't measured by hand. The tests use a held-back answer.
- **Other views:** the other five native views already load in the background and weren't changed.

## Next step

ChatGPT reviews independently at the end of the release.
