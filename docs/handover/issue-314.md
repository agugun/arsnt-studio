# Handover: Issue #314 — M5: real SPE1 and SPE9 simulation runs through Core and Studio

- **Client:** Claude Code
- **Issue:** #314 (child of #108 and #190); extends #312, relates to agugun/arsnt#442
- **Branch:** `feature/314-flow-run-pair`

## What it checks

`tools/verify-spe-run-pair.py` makes disposable workspaces from Core's public SPE1 and SPE9 test templates, runs them in OPM Flow through Core, and reads each run with Studio's own parsers:

- **SPE1 and SPE9 to their end:** stored, return code 0; every stored value equals Flow's summary file and no vector is missing; material balance, numerical, controls and restart reads; CSV exports.
- **SPE1 killed at report step 3, and SPE1 with an option Flow refuses:** failed, no results, and Studio still reads the run.
- **Read-only:** the database and every stored file are byte-identical after Studio's reads (#312's snapshot).

It runs in the `SPE1 SPE9 Flow pair` job after #312's check. That job's Core pin moves from `a77aa7a` to `f434385`.

## Evidence (local, 2026-12-31, OPM Flow 2026.04)

Core `f4343851553bbacfca1e182bf75de3e5556c3855`, both checks exit 0. #312's initialization check passed for SPE1 and SPE9 on the same pin.

| Run | Status | Return code | Report steps | Vectors | Values equal to Flow's |
|---|---|---|---|---|---|
| SPE1 complete | stored | 0 | 120 | 52 | 6,396 |
| SPE9 complete | stored | 0 | 90 | 199 | 18,507 |
| SPE1 killed partway | failed | -9 | stopped at 3 of 120 | none | - |
| SPE1 refused by Flow | failed | 1 | none | none | - |

Oil material balance passes for both. Water and gas are `not_tested`: the decks do not ask Flow for FGIP and FWIP (agugun/arsnt#802).

- **Studio full suite**, offscreen, in six parallel parts: 1356 passed, 27 skipped, 0 failed.
- The run check also passed on the four agugun/arsnt#442 fixes combined (agugun/arsnt#803 to #806).

## Not verified

- A run settled after a restart: on this pin Core records it as done (agugun/arsnt#798). Core's own tests cover the fix; this check can add the case when its pin includes it.
- Native desktop session, ResInsight handoff, signed packages, engineer UAT and productivity measurements.
- The workspaces use stand-in QC reports and test-only approvals: no engineering acceptance is claimed.

## Reproduce

```sh
python tools/verify-spe-run-pair.py --core <clean Core checkout> --core-sha <its commit>
```
