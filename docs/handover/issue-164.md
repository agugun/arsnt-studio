# Handover — Issue #164 (M0E.4: Well trajectory X–Y plan view, BHP/THP pressures, and field X–Y map)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#164 (parent epic #101; builds on #158 / PR #160 and #163 / PR #161)
- **Branch:** `feature/164-well-qc-views`
- **Base `main` commit:** `d39d05f` (`Merge pull request #161 from agugun/feature/101-well-qc-wiring`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/well_data.py`: added presentation-only figure builders:
  - `trajectory_plan_figure(dataset, well_name)`: stored X–Y trajectory path with equal aspect (`scaleanchor: 'x'`, `scaleratio: 1`), surface and TD markers, returning `None` when X/Y stations are absent.
  - `pressure_figure(dataset, well_name)`: stored BHP and THP vs ISO `event_date` (`type: "date"` axis, `bara`/`psia` unit label from revision `unit_system`), returning `None` when no pressures are recorded.
  - `field_map_figure(dataset)`: field-wide X–Y well-head & trajectory map colored by well type (`PRODUCER` / `INJECTOR`) with surface well-name annotations and equal aspect, returning `None` when no X/Y stations exist.
- `arsnt_studio/well_view.py`: added `Trajectory Plan (X–Y)`, `Pressures (BHP / THP)`, and `Field Map (X–Y)` `NativePlotCanvas` tabs to `NativeWellQCView` and kept `set_theme`, `clear`, `set_dataset`, and `_update_well_plots` synchronized across all 6 canvases.
- `tests/test_well_qc.py`: added 4 unit and offscreen Qt tests covering populated, partial-pressure, and IJK-only/absent-coordinate cases, well switching, theme propagation, and clear.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#164)`.
- Ownership boundary respected: no edits to `workbench.py`, `backend.py`, geo files, or Core.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py` -> **27 passed** in 0.96s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py tests/test_plot_canvas_*.py tests/test_workbench.py` -> **73 passed** in 2.73s

## What was not verified
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).
- Live ARSNT Core study invocation (synthetic payloads matching Core's `arsnt.well_qc_dataset` v1 contract were used).

## Blockers / Next step
- No blockers. Ready for maintainer review and merge.
