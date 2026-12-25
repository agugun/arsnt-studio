# Handover — Issue #169 (M4.3 / #102: Wire native simulation run QA/QC into backend, workbench, and app)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#169 (parent epic #102; builds on #167 / PR #168 and Core agugun/arsnt#518 / PR #519)
- **Branch:** `feature/169-sim-qc-wiring`
- **Base `main` commit:** `d0dde01` (`Merge pull request #168 from agugun/feature/167-sim-qc-view`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `arsnt_studio/backend.py`: added `StudyReader.read_sim_qc_data(run_id)` mirroring `read_well_qc_data` (positive-int guard, verified CLI, `sim_data.check_declaration`, pre/post `Connection.load` workspace check, strict `sim_data.parse_dataset` validation).
- `arsnt_studio/sim_view.py`: added `ReadSim(QRunnable)` worker and stored-view lifecycle (`changed`, `target`, `loading`, `invalidate`, `load`, `refresh`, `_finished` with generation guard and clean error display) to `NativeSimQCView`.
- `arsnt_studio/workbench.py`: wired `self.stored_sim = NativeSimQCView(self)` into `session_stack`, `set_theme`, `_show_context`, `_on_model_selected` (preserving `stored_sim` across unrelated model-combo changes), and `open_stored_sim`.
- `arsnt_studio/app.py`: added `MainWindow.launch_stored_sim(run_id)` and `Inspect Run QA/QC` actions on `run` and `view` task cards when a `run_id` is recorded on the study board.
- `tests/test_sim_qc.py`: added 3 wiring tests covering `read_sim_qc_data`, `NativeQCWorkbench.open_stored_sim` lifecycle, and `NativeSimQCView._finished` stale-generation & error handling.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#169)`.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py` -> **19 passed** in 0.84s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py tests/test_well_qc.py tests/test_workbench.py tests/test_geo_tables.py tests/test_plot_canvas_*.py` -> **103 passed, 1 skipped** in 10.49s

## What was not verified
- Live subprocess invocation against an installed ARSNT Core binary on a real study (CLI call mocked with contract-conforming payloads in `test_read_sim_qc_data_validates_and_runs_cli`).
- Visual inspection on a live display (tested offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
