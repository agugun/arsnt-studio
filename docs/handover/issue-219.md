# Studio #219: restart state slices of a stored simulation run (M2/M4)

**Owner:** Claude Code.
**Decisions:** D1–D6 as approved on the issue, with a per-slice colour range only (maintainer's answer).
**Branch:** `feature/219-sim-restart-state`, from Studio `main` 2674bb4.
**Core:** agugun/arsnt#546, PR agugun/arsnt#547 (branch `feat/546-results-state-slices`, 733c55c, open). The fixture is recorded from that branch.

**Environment:** Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

- **`arsnt_studio/sim_state_data.py` (new):**
  - **`check_state_declaration`:** Core's `results state` entry, as #546 declares it. An older Core raises `NotDeclared`, which the tab shows as a notice.
  - **`parse_listing` and `parse_slice`:** strict checks that:
    - the run matches;
    - the files have a path, size and modification time;
    - the grid is well formed;
    - the step, keyword and slice are the ones asked for;
    - the shape follows the grid and the axis;
    - each value is a number or null;
    - the stats agree with the values (`count`, `inactive` + `non_finite` = nulls, `min` and `max`);
    - a missing unit has a reason.
    - Core's refusal (exit 1) is passed on verbatim.
  - **`figure`:** the slice as a heatmap on cell-index axes, with J or K downward.
    - **Colour range:** Core's `min` and `max` for the slice.
    - **Null cells:** drawn under it in grey (`#A0A0A0`) and named on hover; "inactive cell or value not finite" when the slice has non-finite values, since the answer doesn't say per cell which is which.
- **`arsnt_studio/sim_state_view.py` (new):** `NativeSimStateView`.
  - **Controls:** step (`step n · date · days`), keyword (those at that step, PRESSURE first), Layer K, Row J or Column I, and an index bounded by the grid.
  - **Reads:** on a `QRunnable` with a generation counter. A newer read or another run drops the older answer. While waiting, the status line reads "Asking ARSNT Core… (what)", and the canvas uses #214's veil where this Studio has it.
  - **Panel:** run, step, keyword, unit (or the reason none is given), slice, min, max, counts, grid, and the UNRST and EGRID paths, sizes and modification times. All of it is Core's.
  - **Hover:** `I i  J j  K k   KW value unit`, or the inactive-cell text.
- **`arsnt_studio/backend.py`:** `StudyReader.read_sim_state`, next to `read_sim_qc_data`, which is unchanged.
- **`arsnt_studio/workbench.py`:** a "Restart state" tab added to the stored simulation view's plot tabs, following `stored_sim.changed`. It loads the run the view shows, and is cleared with it.
  - **Untouched:** `sim_view.py`, `sim_data.py` and their tests (Antigravity's M4 line).
  - **Change of plan:** this wiring point is smaller than the one posted on #102. It's a tab in the existing plot tabs, not a two-tab page around the view, so the view's identity in `session_stack`, which `tests/test_sim_qc.py` checks, is unchanged.

## Tests and tools

- **`tools/record_sim_state_fixture.py`:** runs Core's CLI in-process on Core's own synthetic run (`tests/test_results_state.py` `write_run`, registered as Core's sim QC tests do). Workspace paths become `<workspace>`.
- **`tests/fixtures/sim-state.json.gz`:** 9 answers, including the SOIL refusal.
- **`tests/test_sim_state.py`:** 19 tests plus 1 `real_core` test, which re-records live and compares with the recording.

## Commands and observed counts

- **`QT_QPA_PLATFORM=offscreen python -m pytest tests/test_sim_state.py`:** 19 passed, 1 skipped (three runs). With Core on `PYTHONPATH`: 20 passed.
- **`tests/test_sim_qc.py`, `tests/test_workbench.py`:** 42 passed.
- **Full regression:** see the PR.

## Not verified

- **Real runs:** only the synthetic one. Core reads real UNRST files with the same `ERst` reader.
- **Pending state on `main`:** until #214 merges, the picture isn't greyed while a slice is read; the status line says it.

## Next step

Core PR agugun/arsnt#547 merges first. ChatGPT reviews at the end of the release.
