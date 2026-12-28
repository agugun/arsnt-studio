# Studio #240: windows outlive their tests, so the suite takes 40–57 minutes

**Owner:** Claude Code.
**Decision:** the full suite on Python 3.12, plus a short 3.11 check (maintainer's answer).
**Branch:** `feature/240-test-window-leak` from `main`.

**Environment:** Linux container, CPython 3.13.18 and 3.11.18, PySide6 6.12.1, pytest 9.2.0, tmux 3.4, `QT_QPA_PLATFORM=offscreen`.

## Cause (measured)

- **Windows outlive their tests:** `qtbot` closes each test's `Studio` window but doesn't delete it. Lambdas connected to its widgets' signals hold the window, and Qt holds the lambdas, so the window stays alive.
- **What builds up:** after each test that builds one, about 52 more top-level widgets and about 2,100 widgets in all.
- **The effect:** every later window takes longer to build. In `tests/test_review_decision.py`, setup went 0.3 s → 2.8 s → 5.5 s → 7.8 s, while each test's call took about 0.1 s.
- **The slowest files, file by file:**

  | File | Time |
  | --- | --- |
  | `test_review_decision` | 1,391 s |
  | `test_remaster_projects` | 426 s |
  | `test_overview` | 383 s |
  | `test_workflow_graph` | 295 s |
  | `test_gui` | 261 s |
  | `test_evidence` | 155 s |
  | All files | 3,076 s |

- **On GitHub:** #239's last run took 57 min (3.11), 40 min (3.12) and 39 min (source archive).
- **Tests only:** the app opens one window.

## What changed

- **`tests/conftest.py`:** `no_window_outlives_its_test`, an autouse fixture defined first, so it is torn down last, after qtbot. It closes and `deleteLater`s every top-level widget left, then delivers the deferred deletes.
- **`tests/test_tmux_send.py`, the bug:** the stand-in client calls `tty.setraw`, which flushes pending input (TCSAFLUSH). `wait_for` returned once tmux showed the `claude` process, which could be before that, so a paste sent then was lost and only the Enter arrived. This happened once, in the first fast one-process run.
- **`tests/test_tmux_send.py`, the fix:** the stand-in writes `<out>.ready` once raw, and `wait_for` also waits for it for a stand-in started by `session`. Nothing is drawn on the screen, which the trust-dialog tests read.
- **`.github/workflows/tests.yml`:** `backend-tests` keeps its matrix and the check names the "Main Branch Protection" ruleset requires (`backend-tests (3.11)`, `backend-tests (3.12)`).
  - **3.12:** runs the full suite.
  - **3.11:** installs, compiles and imports every `arsnt_studio` module.
- **`docs/COMPATIBILITY.md`:** the automated suite row says so.

## Commands and observed counts

- **`tests/test_review_decision.py`:** 66 passed in 36 s, from 1,391 s.
- **The whole suite in one process (`pytest -q`):** 991 passed, 25 skipped, in 191 s and 195 s on Python 3.13. Before this change, the first fast run had the tmux failure.
- **Python 3.11.18 in a fresh venv:**
  - the short check: 44 modules imported;
  - the whole suite: 991 passed, 25 skipped, in 197 s.
- **`tests/test_tmux_send.py`:**
  - 19 passed, three runs, and five more with every CPU busy;
  - **a simulated one-second slow start before `setraw`:** `main`'s test fails (`b''` received), and this one passes.

## Not verified

- **On GitHub:** the CI timings, until this PR's checks run.

## Next step

Maintainer review and merge; ChatGPT reviews at the end of the release.
