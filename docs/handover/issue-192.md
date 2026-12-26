# Handover: Issue #192 (M3.6 / M4.6)

- **Client:** Antigravity CLI
- **Branch:** `feature/192-sim-init-diagnostics`
- **Base `main` commit:** `c2f63cb`
- **Core `main` commit:** `800bec7` (includes Core PR #530 / `#528` `numerical_diagnostics` and Core PR #532 / `#531` `fip_reconciliation`)
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`arsnt_studio/sim_view.py`](../../arsnt_studio/sim_view.py):
   - Added `self.numerical_table` (`Metric`, `Value`) in a new **`Numerical Convergence`** tab on `NativeSimQCView`.
   - Cleared `self.numerical_table` in `clear()`.
   - Populated `self.numerical_table` from optional `dataset.get('numerical_diagnostics')`, displaying `Total time steps`, `Nonlinear iterations`, `Linear iterations`, `Failed time steps`, `Timestep cuts`, `Solver time (s)`, and `convergence_warnings` (or `none recorded`).
   - Degrades gracefully when `numerical_diagnostics` is omitted by older Core versions (`not provided by this Core version`), `not_available`, or `partial`.

2. [`arsnt_studio/init_view.py`](../../arsnt_studio/init_view.py):
   - Added `self.fip_closure_table` (`Phase`, `Field Key`, `Field Total`, `Region Sum`, `Abs Delta`, `Rel Delta`, `Unit`, `Closed`) in a new **`FIP Closure`** tab on `NativeInitQCView`.
   - Cleared `self.fip_closure_table` in `clear()`.
   - Prepended `'REGIONAL FIP CLOSURE MISMATCH · '` to `self.notice_label` in `set_dataset()` when optional `fip_reconciliation` has `status == 'available'` and `all_closed is False`.
   - Populated `self.fip_closure_table` from optional `dataset.get('fip_reconciliation')`, degrading gracefully when omitted by older Core versions (`not provided by this Core version`) or when `not_available` / empty.

3. Tests & Changelog:
   - [`tests/test_sim_qc.py`](../../tests/test_sim_qc.py): Added offscreen Qt tests for `available` diagnostics + warnings, `partial`, `not_available`, and omitted `numerical_diagnostics` (older Core).
   - [`tests/test_init_qc.py`](../../tests/test_init_qc.py): Added offscreen Qt tests for closed FIP, mismatched FIP (`REGIONAL FIP CLOSURE MISMATCH` banner + `NO` row), `not_available`, and omitted `fip_reconciliation` (older Core).
   - [`CHANGELOG.md`](../../CHANGELOG.md): Added one entry under `## Unreleased` ending with `(#192)`.

## Verification

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_sim_qc.py tests/test_init_qc.py tests/test_well_qc.py tests/test_cross_repo_contract.py
```

- **Observed:** `140 passed` in 1.44s (4 new offscreen Qt tests added: 2 in `tests/test_sim_qc.py`, 2 in `tests/test_init_qc.py`).

## Not Verified / Scope Boundaries

- Did not touch `workbench.py`, `plot_canvas.py`, `backend.py`, `app.py`, or Core.
- Live desktop GUI rendering was not manually inspected (verified via offscreen Qt / `pytest-qt`).

## Next Step

- Review and merge PR into `main` (closes `#192`, refs `#99` and `#102`).
