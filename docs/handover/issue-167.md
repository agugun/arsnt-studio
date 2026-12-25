# Handover — Issue #167 (M4.2 / #102: Native simulation run QA/QC reader and view)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#167 (parent epic #102; consumes Core agugun/arsnt#518 / PR #519 `arsnt results qc-data <run_id> --json`)
- **Branch:** `feature/167-sim-qc-view`
- **Base `main` commit:** `3f4d3d1` (`Merge pull request #165 from agugun/feature/164-well-qc-views`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/sim_data.py`: strict contract declaration checker (`check_declaration`), strict `arsnt.sim_qc_dataset` v1 JSON parser (`parse_dataset`, rejecting non-zero exit, NaN/Infinity, run ID mismatches, and unequal series lengths), scope-filtered vector listing (`vector_names`), and presentation-only figure builders (`summary_figure`, `field_overview_figure`).
- `arsnt_studio/sim_view.py`: read-only `NativeSimQCView` Qt widget displaying run/deck/model-version header, vector/log/output summary strip, explicit `execution_vs_qc` & `scope_gaps` banner, scope/vector selectors, `Selected Vector` and `Field Overview` `NativePlotCanvas` tabs, and `Summary Vectors`, `Log Diagnostics`, and `Output Artifacts` tables (explicitly surfacing `not_available` states).
- `tests/test_sim_qc.py`: 16 unit and offscreen Qt tests covering contract checks, strict parsing errors, figure builders, populated `done` run, failed/empty/missing-log run, scope filtering, theme, and clear.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#167)`.
- Ownership boundary respected: no edits to `workbench.py`, `backend.py`, `app.py`, geo/rock/well files, or Core (zero conflict with PR #166).

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py` -> **16 passed** in 0.33s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py tests/test_well_qc.py tests/test_plot_canvas_*.py` -> **72 passed** in 0.86s

## What was not verified
- Wiring `NativeSimQCView` and `StudyReader.read_sim_qc_data` into `backend.py`, `workbench.py`, and `app.py` is deferred to M4.3 after PR #166 merges to avoid `workbench.py` conflicts.
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
- Next step (M4.3, after PR #166 merges): wire `read_sim_qc_data` and `NativeSimQCView` into `backend.py`, `workbench.py`, and `app.py`.
