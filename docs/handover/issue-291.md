# Handover: Issue #291 — Init QC well connection link to Geo spatial viewer

- **Client:** Antigravity CLI (`agy`)
- **Issue:** agugun/arsnt-studio#291 (parent `#283` item 6)
- **Branch:** `feature/291-init-connection-geo-link`
- **Revisions:** Studio `main` `9b82b30`, Core `main` `e0f8d1e`
- **Environment:** Python 3.12.13, PySide6 6.12.1, pytest 9.2.0, pytest-qt 4.5.0 (`QT_QPA_PLATFORM=offscreen`)

## Changes

- Added `init_data.geo_version_id(dataset)` to resolve the linked `geo` component `version_id` from `dataset['components']`.
- Added `open_geo_cell = Signal(int, list, str)` and **Open in Geo Viewer** button + double-click navigation on `connections_table` and `repeated_cells_table` in `arsnt_studio/init_view.py`.
- Connected `self.stored_init.open_geo_cell.connect(self.open_geo_cell)` in `arsnt_studio/workbench.py` (reusing `#222` `Workbench.open_geo_cell`).
- Added unit and offscreen Qt tests in `tests/test_init_qc_connection_link.py` and `Unreleased` entry in `CHANGELOG.md`.

## Verification

- Fixture: synthetic `init_qc_dataset` v1 payload from `tests/test_init_qc_coverage_connections.py` (no private paths or real studies).
- Command: `QT_QPA_PLATFORM=offscreen PYTHONPATH=. .worktrees/s01/.venv/bin/pytest -q tests/test_init_qc_connection_link.py tests/test_init_qc_coverage_connections.py tests/test_init_qc_views.py tests/test_init_qc.py`
- Result: verified in PR test run (0 failed, 0 skipped).

## Not verified / Next step

- Interactive Wayland/X11 desktop click-through into live Geo viewer remains part of the manual RC GUI check (`#190`).
- Next: review and merge PR for `#291`.
