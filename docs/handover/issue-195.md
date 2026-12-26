# Handover: Issue #195 (M3.7 / M4.7)

- **Client:** Antigravity CLI
- **Branch:** `feature/195-diagnostics-csv-export`
- **Base `main` commit:** `7f32a6b`
- **Core `main` commit:** `3b98c24`
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`arsnt_studio/sim_data.py`](../../arsnt_studio/sim_data.py) & [`arsnt_studio/sim_view.py`](../../arsnt_studio/sim_view.py) (M4.7):
   - Added `export_numerical_csv(dataset)` returning deterministic CSV (`metric,value`) for Core's additive `numerical_diagnostics` (status, reason, time steps, nonlinear/linear iterations, failed time steps, timestep cuts, solver time, and `warning_1..N`), raising `ValueError` when absent or `not_available`.
   - Added `Export Numerical CSV…` button (`self.export_numerical_btn`), `export_numerical_csv(path)`, and `_export_numerical_dialog()` to `NativeSimQCView`, enabled only when `numerical_diagnostics` is present and not `not_available`.

2. [`arsnt_studio/init_data.py`](../../arsnt_studio/init_data.py) & [`arsnt_studio/init_view.py`](../../arsnt_studio/init_view.py) (M3.7):
   - Added `export_fip_closure_csv(dataset)` returning deterministic CSV (`phase,field_key,region_key,region_count,field_value,region_sum,abs_delta,rel_delta,unit,closed`) for Core's additive `fip_reconciliation`, raising `ValueError` when absent, not `available`, or empty.
   - Added `Export FIP Closure CSV…` button (`self.export_fip_closure_btn`), `export_fip_closure_csv(path)`, and `_export_fip_closure_dialog()` to `NativeInitQCView`, enabled only when `fip_reconciliation` is `available` with non-empty `phases`.

3. Tests & Changelog:
   - [`tests/test_sim_qc.py`](../../tests/test_sim_qc.py): Added `test_export_numerical_csv_and_view_button`.
   - [`tests/test_init_qc.py`](../../tests/test_init_qc.py): Added `test_export_fip_closure_csv_and_view_button`.
   - [`CHANGELOG.md`](../../CHANGELOG.md): Added one entry under `## Unreleased` ending with `(#195)`.

## Verification

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py tests/test_init_qc.py tests/test_well_qc.py tests/test_cross_repo_contract.py
```

- **Observed:** `142 passed` in 1.93s.

## Not Verified / Scope Boundaries

- Did not touch `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core.
- Native OS file-save dialog interaction was not manually clicked (file write paths verified via `export_numerical_csv(path)` and `export_fip_closure_csv(path)` under offscreen Qt).

## Next Step

- Review and merge PR into `main` (closes `#195`, refs `#99` and `#102`).
