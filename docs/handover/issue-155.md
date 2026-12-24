# Studio #155 — M0E.1 canvas: proportional ISO date axes for well history, cumulative and schedule plots

Antigravity CLI owns this slice, canvas preparation for M0E (Well Modeling QA/QC, #101) and M4 (Simulation Results
QA/QC, #102) under roadmap #109. Branch `feature/155-canvas-date-axes` from Studio `main` `16d3761`. Core reference:
agugun/arsnt `main` `c6c2335` (`arsnt/well/review_views.py` `history`, `cumulative`, `schedule` views). No Core change
in this PR; no files outside #155's ownership were touched.

Environment: Linux VM (Ubuntu 24.04), Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Constructed figures used.

## What changed

- `arsnt_studio/plot_canvas.py`:
  - Added `_parse_iso_date`, `_axis_val`, `_format_date_day`, and `_date_ticks` to parse ISO 8601 date/datetime
    strings (`YYYY-MM-DD`, with optional time/timezone suffix) into continuous floating-point days since `0001-01-01`
    and generate calendar-aligned ticks (year/month/day steps).
  - Added `x_date` / `y_date` to `_Subplot` and auto-detection in `_build_subplots` (when `type == 'date'`, or when
    all non-numeric strings on a non-category axis parse as valid ISO dates).
  - Updated `_compute_bounds`, `_parse_explicit_ticks`, `_axis_ticks`, `_draw_trace`, `_draw_shapes`, and
    `_draw_annotations` to accept ISO date coordinates on date axes.
  - Updated `mouseMoveEvent` hover readouts and `_emit_click_anchor` payloads to format date-axis coordinates as ISO
    date strings (matching Core's `well/review_views.locate`).
- `tests/test_plot_canvas_dates.py`: 4 offscreen acceptance tests covering proportional spacing of irregular ISO dates,
  multi-trace alignment + ISO date `range`/`tickvals`/`shapes`/`annotations`, schedule-style date-x / categorical-y
  click and hover payloads, and fallback to categorical strings for non-date or invalid date strings.
- `CHANGELOG.md`: one entry under `## Unreleased` ending with `(#155)`.

## Commands and observed counts

- Canvas tests (`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_plot_canvas_dates.py tests/test_plot_canvas_scales.py tests/test_plot_canvas_rects_annotations.py`):
  **29 passed, 0 failed** (0.39s; 4 new tests in `tests/test_plot_canvas_dates.py`).
- Affected workbench, fluid, rock, and geo suites (`tests/test_workbench.py`, `tests/test_fluid_*.py`,
  `tests/test_rock_*.py`, `tests/test_geo_*.py`): **278 passed, 6 skipped (`real_core`), 0 failed** (combined with the
  29 canvas tests: **307 passed, 6 skipped, 0 failed**).
- Full Studio regression suite runs in CI (`backend-tests`).

## Not verified

- End-to-end rendering of live Core well `history`/`cumulative`/`schedule` figures (no live Core well fixture yet).
- Interactive desktop rendering on a physical display (verified offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers and next step

- No blockers.
- Next step: CI `backend-tests`, maintainer approval/merge, and release-end independent review by ChatGPT.
