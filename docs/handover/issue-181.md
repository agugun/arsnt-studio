# Handover — Issue #181 (M3.4 / #99: Export stored Fluids-in-Place and component revisions as CSV in NativeInitQCView)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#181 (parent epic #99; builds on #173 / PR #174 and #177 / PR #178)
- **Branch:** `feature/181-init-qc-csv`
- **Base `main` commit:** `01ff18b` (`Merge pull request #178 from agugun/feature/177-init-qc-wiring`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/init_data.py`: added `export_fip_csv(dataset)` (`scope,quantity,value,unit` over stored field & regional FIP from `init_view`, raising when `init_view` is unavailable) and `export_components_csv(dataset)` (`deck_id,deck_name,kind,model_name,version,version_id,status,unit_system`).
- `arsnt_studio/init_view.py`: added `Export FIP CSV…` and `Export Components CSV…` toolbar buttons, `export_fip_csv(path)` / `export_components_csv(path)` helpers, and button enable/disable state management to `NativeInitQCView`.
- `tests/test_init_qc.py`: added 2 tests covering both CSV exporters, unavailable `init_view` handling, and button enable/disable states.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#181)`.
- Ownership boundary respected: no edits to `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core (zero conflict with PR #180).

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_init_qc.py` -> **21 passed** in 1.11s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_init_qc.py tests/test_sim_qc.py tests/test_well_qc.py` -> **69 passed** in 1.17s

## What was not verified
- Interactive `QFileDialog` save flow on a live display (file writing verified via `export_fip_csv(path)` / `export_components_csv(path)` offscreen).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
