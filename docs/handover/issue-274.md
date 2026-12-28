# Handover — Issue #274 (M4.17 & M5.20: Run Lifecycle / ResInsight Handoff & Contract Sync)

Refs: `agugun/arsnt-studio#102`, `agugun/arsnt-studio#107`, `agugun/arsnt-studio#108`, `agugun/arsnt-studio#190`, `agugun/arsnt#442`, `agugun/arsnt#445`.

## Summary
- **M4.17 (`NativeSimQCView`):**
  - Added explicit run-lifecycle summary bar (`lifecycle_label`: execution state, started/finished timestamps, output file count, log errors) clearly separated from QC approval.
  - Added `Open Run in ResInsight` button (`resinsight_run_requested = Signal(int)`), enabled only when a loaded run has available output files, wired through `NativeQCWorkbench` to `StudioWindow.open_in_resinsight(run_id=...)`.
- **M5.20:**
  - Refreshed `tests/fixtures/contract-1-schema-27.json` from live Core `8cdefd5` (35 declared commands, including `region_references` on `deck qc-data` from `agugun/arsnt#618`).
  - Asserted `region_references` in `tests/test_cross_repo_contract.py` and updated `docs/COMPATIBILITY.md` pins to `Studio 0a7ccc6` / `Core 8cdefd5`.
