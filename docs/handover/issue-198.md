# Handover: Issue #198 (M0E.7)

- **Client:** Antigravity CLI
- **Branch:** `feature/198-well-checks-view`
- **Base `main` commit:** `0a10c8b`
- **Core `main` commit:** `b68d174` (includes Core PR #536 / `#534` additive `well_checks`)
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`arsnt_studio/well_data.py`](../../arsnt_studio/well_data.py):
   - Added `export_well_checks_csv(dataset)` returning deterministic CSV (`area,check,well_name,status,detail`) for Core's additive `well_checks`, raising `ValueError` when absent, not `available`, or empty.

2. [`arsnt_studio/well_view.py`](../../arsnt_studio/well_view.py):
   - Added `self.checks_table` (`Area`, `Check`, `Well`, `Status`, `Detail`) in a new **`Consistency Checks`** tab on `NativeWellQCView`, cleared in `clear()`, degrading gracefully when omitted by older Core versions (`not provided by this Core version`) or `not_available`.
   - Prepended `'WELL CONSISTENCY CHECK FAILURES · '` to `self.notice_label` when `well_checks` has `status == 'available'` and `counts.fail > 0`.
   - Added `Export Checks CSV…` button (`self.export_checks_btn`) and `export_well_checks_csv(path)` method, enabled only when `well_checks` is `available` with check rows.

3. Tests & Changelog:
   - [`tests/test_well_qc.py`](../../tests/test_well_qc.py): Added `test_native_well_qc_view_checks_tab_banner_and_csv_export`.
   - [`CHANGELOG.md`](../../CHANGELOG.md): Added one entry under `## Unreleased` ending with `(#198)`.

## Verification

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_well_qc.py tests/test_sim_qc.py tests/test_init_qc.py tests/test_cross_repo_contract.py
```

- **Observed:** `143 passed` in 2.07s.

## Not Verified / Scope Boundaries

- Did not touch `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core.
- Native OS file-save dialog interaction was not manually clicked (file write path verified via `export_well_checks_csv(path)` under offscreen Qt).

## Next Step

- Review and merge PR into `main` (closes `#198`, refs `#101`).
