# Handover — Issue #175 (M4.4 / #102: Multi-vector overlay comparison and CSV export in NativeSimQCView)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#175 (parent epic #102; builds on #167 / PR #168 and #169 / PR #170)
- **Branch:** `feature/175-sim-qc-overlay-csv`
- **Base `main` commit:** `9ba5a32` (`Merge pull request #174 from agugun/feature/173-init-qc-view`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/sim_data.py`: added `export_vectors_csv(dataset, vectors)` producing deterministic CSV (`time_days,<vec1>,<vec2>,...`) over the sorted union of stored `time_days`, writing blank cells where a vector has no recorded point (no interpolation or fabrication).
- `arsnt_studio/sim_view.py`: added multi-vector overlay controls (`+ Overlay`, `Clear overlays`, `overlay_label`, `active_vectors()`) and CSV export (`Export CSV…`, `export_active_csv(path)`) to `NativeSimQCView`, plotting primary + pinned overlay curves together on `vector_canvas`.
- `tests/test_sim_qc.py`: added 2 tests covering timestamp-aligned non-interpolated CSV export, overlay pinning/deduplication/clearing, multi-trace rendering, and button enable/disable states.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#175)`.
- Ownership boundary respected: no edits to `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core (zero conflict with PR #172).

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py` -> **21 passed** in 1.08s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py tests/test_init_qc.py tests/test_well_qc.py` -> **64 passed** in 1.12s

## What was not verified
- Interactive `QFileDialog` save flow on a live display (file writing verified via `export_active_csv(tmp_path / 'overlay.csv')` offscreen).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
- Next step once PR #172 merges: M3.3 wiring `StudyReader.read_init_qc_data` and `NativeInitQCView` into `backend.py`, `workbench.py`, and `app.py`.
