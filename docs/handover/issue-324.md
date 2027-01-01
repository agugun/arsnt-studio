# Handover: Issue #324 — M0A/M5 pair refresh

- Client: ChatGPT; issue #324, parent #108, companion agugun/arsnt#446 and #110.
- Studio base: `a0df13b8c3390f8fbc0311abd07360f4c7bd07a9`; branch `feature/324-m0a-pair-refresh`.
- Core pin: `81cc7c33e4bc507bbb196a6de263f2807131d9d2` (merged #831); supersedes the earlier qualification pin for this new run only.

## Scope and review

The comparison from Core `541eb81597b0d8082c1c3d5c53f15b8181656db6` to the new pin contains ten changed files: changelog, warning review, fluid QC notebook/library, simulation runner and simulation QC data plus four related test files. No contract declaration or schema source changed; no fixture or app code changed. No acceptance rule, test tolerance or read-only check changed here.

## New execution (pending at PR creation)

The existing `SPE1 SPE9 Flow pair` job checks out the exact Core SHA and installs the paired packages on Ubuntu 24.04 with OPM Flow; the runtime and installed package versions must be taken from that run. It executes:

- In Core: `python -m pytest -n 0 -vv -rs tests/test_spe1_spe9_fluid_verification.py`.
- `python studio/tools/verify-spe-flow-pair.py --core core --core-sha "$CORE_SHA"`.
- `python studio/tools/verify-spe-run-pair.py --core core --core-sha "$CORE_SHA"`.

Use the existing disposable SPE1 and SPE9 fixtures; no private study data. New run results, installed versions and counts are pending, not copied from #322. Core main tests also running separately at [run 53075408642](https://github.com/agugun/arsnt/actions/runs/53075408642); post the actual results after completion. No local Flow/Qt suite was run for this pin refresh.

## Not qualified

Stand-in QC and test-only decisions are not a human engineer's acceptance. No native desktop/ResInsight/packaging/UAT/productivity claim; missing mandatory checks #820 and signed approval remain deferred by owner. Keep #108, #110 and Core #446 open until their applicable closure criteria are satisfied. Historical evidence remains at #322. Docs: Test Cases and Developer Guide planned pending results; no Google master edits.
