# Handover — M0E.3: Wire native stored well QA/QC into backend, workbench, and app (#101)

- **Client:** Antigravity CLI
- **Parent issue:** agugun/arsnt-studio#101 (builds on #158 / PR #160 and Core agugun/arsnt#512 / PR #513)
- **Branch:** `feature/101-well-qc-wiring`
- **Base `main` commit:** `bd1ea88` (`Merge pull request #159 from agugun/feature/157-geo-filters`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/backend.py`: added `StudyReader.read_well_qc_data(version_id: int)` mirroring `read_rock_qc_data` (positive-int check, verified CLI, contract declaration check via `well_data.check_declaration`, workspace `Connection.load` consistency check before/after subprocess, strict `well_data.parse_dataset` validation).
- `arsnt_studio/well_view.py`: added `ReadWell(QRunnable)` background loader and stored-view lifecycle (`changed` signal, `target`, `loading`, `set_theme`, `reset_zoom`, `invalidate`, `load`, `refresh`, `_finished` with generation guard and error display) matching `RockStoredView` and `FluidStoredView`.
- `arsnt_studio/workbench.py`: wired `NativeWellQCView` into `session_stack`, `stored_well_requested` signal, `Load well QA/QC` toolbar button (visible/enabled only for `well` revisions), `open_stored_well`, `_show_context`, `_on_model_selected` invalidation/leave handling, `set_theme`, and `_update_buttons`.
- `arsnt_studio/app.py`: connected `workbench_page.stored_well_requested` to `MainWindow.launch_stored_well`.
- `tests/test_well_qc.py`: added 3 wiring tests covering `read_well_qc_data`, `NativeQCWorkbench` button/view/selection/theme lifecycle, and `NativeWellQCView._finished` stale-generation & error handling.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#101)`.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py` -> **23 passed** in 0.36s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py tests/test_workbench.py tests/test_rock_qc.py tests/test_geo_filters.py tests/test_plot_canvas_*.py` -> **93 passed, 1 skipped** in 9.40s

## What was not verified
- Live subprocess invocation against an installed ARSNT Core binary on a real study (CLI call was mocked with contract-conforming payloads in `test_read_well_qc_data_validates_and_runs_cli`).
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers / Next step
- No blockers. Ready for maintainer review and merge.
- Next optional step (M0E.4): enhance `well_data.py` / `well_view.py` with trajectory X–Y plan view and BHP/THP pressure-vs-date plot.
