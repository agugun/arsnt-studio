# Handover: Issue #292 — Init QC pore-volume and cell-count depth profile plot

- **Client:** Antigravity CLI (`agy`)
- **Issue:** agugun/arsnt-studio#292 (parent `#283` item 3, pure-Studio part)
- **Branch:** `feature/292-init-pore-volume-depth-plot`
- **Revisions:** Studio `main` `9b82b30`, Core `main` `e0f8d1e`
- **Environment:** Python 3.12.13, PySide6 6.12.1, pytest 9.2.0, pytest-qt 4.5.0 (`QT_QPA_PLATFORM=offscreen`)

## Changes

- Added `init_data.pore_volume_depth_figure(dataset, eqlnum)` to plot Core's `depth_profiles` bin `pore_volume` beside `cells` against depth (depth down) with stored `Datum`, `OWC`, and `GOC` contact lines.
- Added a **Pore Volume by Depth** plot tab in `NativeInitQCView` (`arsnt_studio/init_view.py`) with EQLNUM selector, explicit unavailable messaging, and canvas lifecycle registration (`_all_canvases`).
- Added unit and offscreen Qt tests in `tests/test_init_qc_pv_depth_plot.py` and `Unreleased` CHANGELOG entry.

## Verification

- Fixture: synthetic `init_qc_dataset` v1 payload from `tests/test_init_qc_views.py` (no private paths or real studies).
- Command: `QT_QPA_PLATFORM=offscreen PYTHONPATH=. .worktrees/s01/.venv/bin/pytest -q tests/test_init_qc_pv_depth_plot.py tests/test_init_qc_views.py tests/test_init_qc.py`
- Result: verified in PR test run (0 failed, 0 skipped).

## Not verified / Next step

- Interactive Wayland/X11 desktop visual inspection remains part of the manual RC GUI check (`#190`).
- Next: review and merge PR for `#292`.
