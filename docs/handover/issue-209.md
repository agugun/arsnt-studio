# Handover: Issue #209 (M3.9)

- **Client:** Antigravity CLI
- **Branch:** `feature/209-init-deck-checks-view`
- **Base `main` commit:** `8c5c055`
- **Core `main` commit:** `efd5450` (includes Core PR #543 / `#542` additive `deck_checks`)
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`arsnt_studio/init_data.py`](../../arsnt_studio/init_data.py):
   - Added `export_deck_checks_csv(dataset)` returning deterministic CSV (`area,check,status,detail`) for Core's additive `deck_checks`, raising `ValueError` when absent, not `available`, or empty.

2. [`arsnt_studio/init_view.py`](../../arsnt_studio/init_view.py):
   - Added `self.deck_checks_table` (`Area`, `Check`, `Status`, `Detail`) in a new **`Deck Checks`** tab on `NativeInitQCView`, cleared in `clear()`, degrading gracefully when omitted by older Cores (`not provided by this Core version`) or `not_available`.
   - Prepended `'DECK CONSISTENCY CHECK FAILURES · '` to `self.notice_label` when `deck_checks` has `status == 'available'` and `counts.fail > 0`.
   - Added `Export Checks CSV…` button (`self.export_deck_checks_btn`), `export_deck_checks_csv(path)`, and `_export_deck_checks_dialog()`, enabled only when `deck_checks` is `available` with check rows.

3. Contract, Docs, Tests & Changelog:
   - [`tests/test_init_qc.py`](../../tests/test_init_qc.py): Added `test_native_init_qc_view_deck_checks_tab_banner_and_csv_export`.
   - [`tests/test_cross_repo_contract.py`](../../tests/test_cross_repo_contract.py): Added `deck_checks` (`deck qc-data`) to `ADDITIVE_DIAGNOSTICS`.
   - [`docs/COMPATIBILITY.md`](../../docs/COMPATIBILITY.md): Added `deck_checks` row to the additive v1 diagnostic sections table.
   - [`CHANGELOG.md`](../../CHANGELOG.md): Added one entry under `## Unreleased` ending with `(#209)`.

## Verification

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_cross_repo_contract.py tests/test_init_qc.py tests/test_sim_qc.py tests/test_well_qc.py
```

- **Observed:** `151 passed` in 2.00s.

## Not Verified / Scope Boundaries

- Did not touch `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core.
- Native OS file-save dialog interaction was not manually clicked (file write path verified via `export_deck_checks_csv(path)` under offscreen Qt).

## Next Step

- Review and merge PR into `main` (closes `#209`, refs `#99` and `#108`).
