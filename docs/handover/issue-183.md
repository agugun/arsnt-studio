# Handover — Issue #183 (M5.1 / #108: Cross-repo v1 QC dataset contract compatibility matrix and docs)

- **Client:** Antigravity CLI
- **Issue:** agugun/arsnt-studio#183 (parent epic #108)
- **Branch:** `feature/183-cross-repo-contract`
- **Base `main` commit:** `4de9557` (`Merge pull request #182 from agugun/feature/181-init-qc-csv`)
- **Environment:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of changes
- `tests/test_cross_repo_contract.py`: 65 parametrized cross-repo compatibility tests covering all five declared v1 QC dataset readers (`fluid_data`, `rock_data`, `well_data`, `sim_data`, `init_data`) and their `StudyReader.read_*_qc_data` entry points:
  - canonical Core `arsnt contract --json` acceptance and additive-field forward compatibility;
  - graceful, isolated refusal when an older Core omits any individual command;
  - strict rejection of unsupported schema versions (`2`, `0`, `'1'`, `True`, `None`) and missing required fields;
  - strict positive-integer ID validation prior to subprocess execution.
- `docs/COMPATIBILITY.md`: documented `well qc-data` (`arsnt.well_qc_dataset` v1), `results qc-data` (`arsnt.sim_qc_dataset` v1), and `deck qc-data` (`arsnt.init_qc_dataset` v1), their first Core merges, Studio views, and older-Core degradation behavior.
- `CHANGELOG.md`: one `## Unreleased` entry ending with `(#183)`.
- Zero conflict with geo work: no edits to `workbench.py`, `plot_canvas.py`, or Core.

## Verification commands and observed counts
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_cross_repo_contract.py` -> **65 passed** in 0.31s
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_cross_repo_contract.py tests/test_well_qc.py tests/test_sim_qc.py tests/test_init_qc.py` -> **134 passed** in 1.79s

## What was not verified
- Live end-to-end subprocess invocation against a packaged `arsnt` wheel (canonical Core contract snapshot verified against `agugun/arsnt` `main` `6b00984`).

## Blockers / Next step
- No blockers. Ready for CI, maintainer review, and merge.
