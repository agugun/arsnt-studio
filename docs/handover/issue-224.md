# Handover: Issue #224 (M5.5)

- **Client:** Antigravity CLI
- **Branch:** `feature/224-refresh-contract-results-state`
- **Base `main` commit:** `8cc30e1`
- **Core `main` commit:** `c1684e2` (includes `agugun/arsnt#546`, `#553`, `#557`)
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`tests/fixtures/contract-1-schema-27.json`](../../tests/fixtures/contract-1-schema-27.json):
   - Refreshed from live Core `c1684e2` (`arsnt.contract.describe()`, preserving sanitized `{workspace}` paths), adding the declared `results state` command (`#546`/`#553`).

2. [`tests/test_cross_repo_contract.py`](../../tests/test_cross_repo_contract.py):
   - Added `test_results_state_contract_declared_and_optional_for_older_core` verifying `sim_state_data.check_state_declaration` accepts the refreshed contract and raises `NotDeclared` on older Cores without affecting any of the five v1 QC dataset readers.

3. [`docs/COMPATIBILITY.md`](../../docs/COMPATIBILITY.md) & [`CHANGELOG.md`](../../CHANGELOG.md):
   - Updated the refreshed fixture note to Core `c1684e2` (`results state`).
   - Added one `CHANGELOG.md` entry under `## Unreleased` ending with `(#224)`.

## Verification

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_cross_repo_contract.py tests/test_sim_state.py tests/test_init_qc.py tests/test_sim_qc.py tests/test_well_qc.py tests/test_backend.py
```

- **Observed:** `217 passed, 1 skipped` in 15.87s (the 1 skipped test is the `real_core` live-run case in `test_sim_state.py`).

## Next Step

- Review and merge PR into `main` (closes `#224`, refs `#108`).
