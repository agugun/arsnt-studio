# Handover — Issue #269 (M4.14: Operational Controls & History Alignment Tabs)

Refs: `agugun/arsnt-studio#102`, `agugun/arsnt#442`, `agugun/arsnt#612`.

## Summary
- Added `export_operational_controls_csv()` and `export_history_alignment_csv()` to `arsnt_studio/sim_data.py`.
- Extended `NativeSimQCView` (`arsnt_studio/sim_view.py`) with:
  - **Operational Controls** tab (`controls_table`) showing scheduled targets vs achieved peak/last values, shortfall %, BHP limits, and informational shortfall statuses (`met`, `shortfall_info`, `bhp_limit_reached`, `not_tested`) plus `Export Controls CSV…`.
  - **History Alignment** tab (`history_table`) showing matched `*H` vs simulated summary pairs, role (`imposed_control_or_rate` vs `independent_observation`), coverage %, RMSE, MAE, bias, `Export History CSV…`, and double-click overlay onto `Selected Vector`.
- Degrades gracefully when an older Core omits `operational_controls` or `history_alignment`.
- Untouched: Claude's `Restart state` tab, ChatGPT's M0A acceptance workflow, and PR #267's `ActivityTimelinePanel`.
