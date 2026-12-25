# Handover — Issue #177 (M3.3 / #99: Wire native initialization & FIP QA/QC into backend, workbench, and app)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#177 (parent epic #99; builds on #173 / PR #174 and Core agugun/arsnt#522 / PR #523)
- **Branch:** `feature/177-init-qc-wiring`
- **Base `main` commit:** `ff96de8` (`Merge pull request #176 from agugun/feature/175-sim-qc-overlay-csv`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/backend.py`: added `StudyReader.read_init_qc_data(deck_id)` mirroring `read_sim_qc_data` (positive-int guard, verified CLI, `init_data.check_declaration`, pre/post `Connection.load` workspace check, strict `init_data.parse_dataset` validation).
- `arsnt_studio/init_view.py`: added `ReadInit(QRunnable)` worker and stored-view lifecycle (`changed`, `target`, `loading`, `invalidate`, `load`, `refresh`, `_finished` with generation guard and clean error display) to `NativeInitQCView`.
- `arsnt_studio/workbench.py`: wired `self.stored_init = NativeInitQCView(self)` into `session_stack`, `set_theme`, `_show_context` (`Stored initialization & FIP QA/QC`), `_on_model_selected` (preserving `stored_init` across unrelated model-combo changes), and `open_stored_init`.
- `arsnt_studio/app.py`: added `MainWindow.launch_stored_init(deck_id)` and `Inspect Init & FIP QA/QC` action on `deck` task cards when a `deck_id` is recorded on the study board.
- `tests/test_init_qc.py`: added 3 wiring tests covering `read_init_qc_data`, `NativeQCWorkbench.open_stored_init` lifecycle, and `NativeInitQCView._finished` stale-generation & error handling.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#177)`.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_init_qc.py` -> **19 passed** in 0.93s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_init_qc.py tests/test_sim_qc.py tests/test_well_qc.py tests/test_workbench.py tests/test_geo_map_filters.py` -> **92 passed, 1 skipped** in 9.42s

## What was not verified
- Live subprocess invocation against an installed ARSNT Core binary on a real study (CLI call mocked with contract-conforming payloads in `test_read_init_qc_data_validates_and_runs_cli`).
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
