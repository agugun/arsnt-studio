# Handover — Issue #173 (M3.2 / #99: Native initialization & FIP QA/QC reader and view)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#173 (parent epic #99; consumes Core agugun/arsnt#522 / PR #523 `arsnt deck qc-data <deck_id> --json`)
- **Branch:** `feature/173-init-qc-view`
- **Base `main` commit:** `fa89a60` (`Merge pull request #170 from agugun/feature/169-sim-qc-wiring`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/init_data.py`: strict contract declaration checker (`check_declaration`), strict `arsnt.init_qc_dataset` v1 JSON parser (`parse_dataset`, rejecting non-zero exit, NaN/Infinity, deck ID mismatches, and missing required fields), and presentation-only figure builders (`fip_bar_figure`, `region_fip_figure`).
- `arsnt_studio/init_view.py`: read-only `NativeInitQCView` Qt widget displaying deck & linked component revisions (`fluid`, `geo`, `well`, `res` approval & unit-system consistency), field & regional FIP plots and tables, initialization checks, and hash-bound acceptance gate (`accepted_current`, `stale_acceptance`, `rejected`, `pending`) + `scope_gaps`.
- `tests/test_init_qc.py`: 16 unit and offscreen Qt tests covering contract checks, strict parsing errors, FIP figure builders, `accepted_current` vs `stale_acceptance` banners, missing `init_view.json`, theme, and clear.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#173)`.
- Ownership boundary respected: no edits to `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core (zero conflict with `#171`).

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_init_qc.py` -> **16 passed** in 0.36s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_init_qc.py tests/test_sim_qc.py tests/test_well_qc.py` -> **62 passed** in 0.92s

## What was not verified
- Wiring `NativeInitQCView` and `StudyReader.read_init_qc_data` into `backend.py`, `workbench.py`, and `app.py` is deferred to M3.3 after `#171` merges to avoid `workbench.py` conflicts.
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
- Next step (M3.3, after `#171` merges): wire `read_init_qc_data` and `NativeInitQCView` into `backend.py`, `workbench.py`, and `app.py`.
