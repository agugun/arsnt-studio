# Handover — Issue #263 (M4.12: Material Balance Tab, CSV Export & Timestep-Size Plot)

Refs: `agugun/arsnt-studio#102`, `agugun/arsnt#442`, `agugun/arsnt#610`.

## Summary
- Added `timestep_size_figure()` and `export_material_balance_csv()` (plus optional `cnv_max`/`mb_max` rows in `export_numerical_csv()`) to `arsnt_studio/sim_data.py`.
- Extended `NativeSimQCView` (`arsnt_studio/sim_view.py`) with:
  - Upper plot tab **Timestep Sizes** (`convergence_canvas`) plotting report-step `dt_days` vs simulation day from Core's `numerical_diagnostics.step_series`.
  - Lower table tab **Material Balance** (`material_balance_table`) showing oil/water/gas reconciliation, `MATERIAL BALANCE FAILURES` banner when any phase fails, and deterministic `Export Material Balance CSV…`.
  - `Max CNV residual` and `Max MB residual` rows in `Numerical Convergence` when present.
- Preserves strict read-only behavior and degrades gracefully when an older Core omits `material_balance` or `step_series`.
- Untouched: Claude's `Restart state` tab (`sim_state_view.py`) and ChatGPT's M0A acceptance workflow.
