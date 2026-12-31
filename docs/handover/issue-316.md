# Handover: Issue #316 — M5: a run that stopped before its end, and the run pair on the merged Core

- **Client:** Claude Code
- **Issue:** #316 (child of #108 and #190); extends #314, relates to agugun/arsnt#442 and agugun/arsnt#801
- **Branch:** `feature/316-run-end-warning`

## What changed

- **Run QC view:** when Core's `scope_gaps` has `simulation_did_not_reach_its_end`, the notice starts with "SIMULATION STOPPED BEFORE ITS END", with the report step when the log gives it. Studio adds no rule: a running run, a complete one, or an older Core's run gets no warning. The log table shows `pct`.
- **`tools/verify-spe-run-pair.py`:** two more SPE1 runs (killed and settled by a new session; stopped with `arsnt runs stop`), `simulation_ended` checked on every run, and the oil, water and gas balance must be tested on complete runs. The check doesn't require a balance verdict.
- **`SPE1 SPE9 Flow pair` job:** Core pin moves from `f434385` to `9c3d29a`.

## Evidence (local, 2026-12-31, OPM Flow 2026.04)

Core `9c3d29a39bfda557789b4832069e1406501b9e99`; both paired checks exit 0. No file was changed by Studio's reads.

| Run | Status | Return code | Report steps | Vectors | Values equal to Flow's |
|---|---|---|---|---|---|
| SPE1 complete | stored | 0 | 120 | 54 | 6,642 |
| SPE9 complete | stored | 0 | 90 | 201 | 18,693 |
| SPE1 killed partway | failed | -9 | stopped at 3 of 120 | none | - |
| SPE1 killed, settled by a new session | failed | not known | stopped at 4 of 120 | none | - |
| SPE1 stopped with `arsnt runs stop` | failed | not known | stopped at 14 of 120 | none | - |
| SPE1 refused by Flow | failed | 1 | none | none | - |

- **Material balance:** oil, water and gas pass for SPE1 and SPE9. Water and gas were `not_tested` in #314.
- **Studio full suite**, offscreen, in six parallel parts: 1358 passed, 27 skipped, 0 failed.

## Not verified

- The warning on a native desktop: tested offscreen only, with a synthetic dataset for the stored-but-incomplete run. Core no longer stores such runs; they come from earlier versions.
- ResInsight handoff, signed packages, engineer UAT and productivity measurements.
- The workspaces use stand-in QC reports and test-only approvals: no engineering acceptance is claimed.

## Reproduce

```sh
python tools/verify-spe-run-pair.py --core <clean Core checkout> --core-sha <its commit>
```
