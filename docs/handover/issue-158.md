# Handover — Issue #158 (M0E.2: Native stored well QA/QC reader and view)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#158 (Core dataset contract merged in agugun/arsnt#512 / PR #513)
- **Branch:** `feature/158-well-qc-view`
- **Base `main` commit:** `c0f88b6` (`Merge pull request #132 from agugun/feature/131-rock-table-origin`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/well_data.py`: strict contract declaration checker (`check_declaration`), strict `arsnt.well_qc_dataset` v1 parser (`parse_dataset`, rejecting non-zero exits, NaN/Infinity, version mismatches, and missing required fields/tables), and presentation-only figure builders (`trajectory_figure`, `events_figure`, `schedule_figure`).
- `arsnt_studio/well_view.py`: read-only `NativeWellQCView` Qt widget displaying revision/linked-geo header, counts, fingerprint and scope-gap notices, well switcher, `NativePlotCanvas` tabs (Trajectory TVD vs MD with MD completion bands, Well Events on ISO date axis, Field Schedule), and stored source/QC findings tables (explicitly surfacing `not_available` QC summaries rather than treating them as passed).
- `tests/test_well_qc.py`: 20 unit and offscreen Qt tests covering contract checks, strict parsing errors, populated and IJK-only figure projection, well switching, clear/reset, and unavailable QC / scope-gap display.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#158)`.
- Ownership boundary respected: no edits to `arsnt_studio/workbench.py`, `arsnt_studio/backend.py`, rock/geo files, or Core.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py` -> **20 passed** in 0.22s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py tests/test_plot_canvas_*.py tests/test_workbench.py` -> **66 passed** in 3.70s

## What was not verified
- Wiring `NativeWellQCView` into `arsnt_studio/workbench.py` and `arsnt_studio/backend.py` is intentionally out of scope for `#158` to avoid conflicting with Claude Code's parallel `#157` (`feature/157-geo-filters`) work in `workbench.py`.
- Full end-to-end live subprocess invocation against an ARSNT Core binary was not run in this PR (synthetic payloads matching Core's `arsnt.well_qc_dataset` v1 contract from agugun/arsnt#512 were used).
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers / Next step
- No blockers. Ready for maintainer review and merge.
- Follow-up task (after `#157` merges): wire `NativeWellQCView` and `arsnt well qc-data` backend loader into `workbench.py` and `backend.py`.
