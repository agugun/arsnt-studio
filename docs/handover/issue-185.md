# Handover — Issue #185 (M0E.5 / #101: Export stored well summaries, completions, and events as CSV in NativeWellQCView)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#185 (parent epic #101; builds on #158 / PR #160, #163 / PR #161, and #164 / PR #165)
- **Branch:** `feature/185-well-qc-csv`
- **Base `main` commit:** `58de79e` (`Merge pull request #184 from agugun/feature/183-cross-repo-contract`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/well_data.py`: added deterministic CSV exporters `export_wells_csv(dataset)`, `export_completions_csv(dataset, well_name=None)`, and `export_events_csv(dataset, well_name=None)` (preserving blank cells for missing fields without interpolation, raising `ValueError` when no rows exist).
- `arsnt_studio/well_view.py`: added `Export Wells CSV…`, `Export Completions CSV…`, and `Export Events CSV…` toolbar buttons, `export_*_csv(path)` helpers, and enable/disable state management to `NativeWellQCView`.
- `tests/test_well_qc.py`: added 2 tests covering all 3 exporters, optional per-well filtering, empty/IJK-only handling, and button enable/disable states.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#185)`.
- Ownership boundary respected: no edits to `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py` -> **29 passed** in 1.20s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py tests/test_sim_qc.py tests/test_init_qc.py tests/test_cross_repo_contract.py` -> **136 passed** in 1.42s

## What was not verified
- Interactive `QFileDialog` save flow on a live display (file writing verified via `export_wells_csv(path)` / `export_completions_csv(path)` / `export_events_csv(path)` offscreen).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
