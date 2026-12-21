# Studio #117 — Stored pressure inventory and mapped keyword evidence

## Ownership and tested pair

ChatGPT, feature/117-fluid-readiness, Studio main
`188e391b700c23338299565c2773b6193dfd16ed` (merged #116; tree
`690a9441d679a00e3acf729541cae5cc8c4936fe`). Core merged #468
`144e71e6bed867c6484d24db6e46546e78a38022` (tree
`ddeae9514d64755de0319db65e1b3399cb681125`). Studio editable 1.2.0;
Core source reports 1.2.1, exact pinned tree, not a release install.
Python 3.12.16, SQLite 3.55.0, PySide6-Essentials / shiboken6 6.12.1,
pytest 9.2.0, pytest-qt 4.5.0, Linux Qt offscreen. Target v1.3.0.
No Core/Claude SCAL changes. #114 passed CI but was still open when this
branch started; do not duplicate its lab parsing.

## Engineer's workflow

Open the selected stored fluid QA/QC view and select **Readiness evidence**
alongside Source rows and Core diagnostics. Same selected-revision
background-loaded snapshot; this view fills available space, while
Source rows returns to the existing stored PVT plot. No new CLI, model
generation, report, SQLite writes or approval queue.

![Actual native pressure inventory of synthetic METRIC model](../screens/fluid-pressure-inventory-synthetic.png)

- Pressure inventory: marker-only finite stored pressure coordinates of
  PVTO fixed-Rs / PVTNUM branches, PVDO/PVDG by PVTNUM, PVTG stored pressure
  levels by PVTNUM (same coordinate can represent multiple Rv source
  observations), and separate amber PVTW reference-pressure diamonds.
  All coordinates in declared stored units; Rs branch basis shown in
  declared units. No combination of unrelated branch axes, pressure
  interval fill, or computed fit. The observed extrema are merely min/max
  display coordinates of the exact plotted points, not a claim of
  continuous coverage, extrapolation permission or engineering validity.
- Filter keyword / region; page ten inventory groups at a time with the
  full population accessible. Numeric inventory row labels link each
  track to the table with table identity, actual PVTNUM, branch/basis,
  row, plotted and omitted counts and extrema. Invalid region/branch
  identities or unplottable values remain in source selection and counts,
  never receive invented coordinates. Finite physical bound violations
  stay visible. Click a marker or select a group and pick an exact source
  key (min/max identified); Inspect source row navigates to the existing
  filtered table and selected source row. Duplicate coordinates can be
  inspected independently using the source selector. Native zoom/reset.
- Captured experiment pressure is not combined with stored pressure.
  Lab status uses the already-loaded artifact selection. Lab comparison
  deferred until #114 merge and separate basis-aware implementation.
- Expected simulation pressure, extrapolation, spatial PVTNUM assignment,
  export/run eligibility are explicitly not evaluated. No PVTNUM/EQLNUM
  inference, new threshold, policy or readiness conclusion.

![Actual native keyword evidence; missing PVDG and alternate/N/A families](../screens/fluid-keyword-evidence-synthetic.png)

- Six Core table-presence and seven stored-region (six coverage, one
  contiguous) outcome rows. Distinguish present from predicate pass,
  missing required, not applicable, not evaluated, unavailable; source
  counts and original reason with readability formatting. Legacy
  violation severity is shown only on failure; exact rule/outcome JSON
  accessible in tooltip and existing diagnostic inspector. Core phase
  and switches visible. Observed and expected stored-region sets are
  Core's mapped comparison inputs, not grid-cell assignments.
- Explicit missing/inconsistent optional outcome evidence cannot turn
  into a passing status. All evidence is descriptive and clears on
  revision change, stale response, disconnect or refresh. Existing
  review/acceptance unchanged. Pressure inventory has its own native
  reset, existing surrounding reset remains the stored chart control.

## Verification

Actual Core fixtures from #111 (METRIC and FIELD) and #115 (METRIC with
noncontiguous regions, invalid values and required PVDG absent). No new
field studies. Regenerate #115 fixture and run real CLI→Qt worker with:
`PYTHONPATH=<absolute Core checkout> QT_QPA_PLATFORM=offscreen python
tests/fixtures/generate-fluid-special-fixture.py --studio-smoke`.
Passed; exact pressure point linked back to stored source and Core
required-table failure remained inspectable. Synthetic load 0.311 s
(not an agreed performance benchmark); unchanged database SHA-256 and
empty file store. Core and Studio were not asked to review or accept.

- `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q
  tests/test_fluid_readiness.py tests/test_fluid_special.py
  tests/test_fluid_qc.py` — **59 passed**, one pre-existing AnyIO warning,
  final presentation state. Actual FIELD and METRIC pressure units,
  branch separation, missing/unknown/N/A/invalid evidence, source link,
  filter/page, stale clearing and existing regression.
- Disposable combined projection of #114 (lab) and #116/#117: zero
  textual conflicts with #114 changes; `PYTHONPATH=. QT_QPA_PLATFORM=offscreen
  pytest -q tests/test_fluid_lab.py tests/test_fluid_special.py
  tests/test_fluid_qc.py tests/test_fluid_readiness.py` — **82 passed**,
  one existing warning (1.93 s). No live branch was merged or modified.
- `python -m compileall -q arsnt_studio` and `git diff --check` passed.
  Affected-area and full offscreen test runs started; actual subsequent
  outcomes in PR comments. No completed full-suite claim from subset.
  Final CI and independent review required.

## Remaining work

#97 stays open. After #114 merge, extend pressure inventory to captured
experiment points (distinct captured METRIC units, no silently converted
or inferred comparison). Expected pressure/domain from initialization
and actual active cell assignment, extrapolation policy, additional
keyword/export readiness, revision comparisons and M0A workflow
integration require Core-owned evidence and related #99/#110.
No engineering UAT, release benchmark, installer or release approval.
Guide impacts: User Guide, Developer Guide, Engineering Methods and
References, Test Cases and Troubleshooting; no protected Google Docs edits.

## Synchronization after #114 merged

ChatGPT synchronized the existing #118 branch (previous head
`351f912390a5ad8c9db9c93bd4911d9d6afb283a`) with Studio main
`e5169d024071367782bc86399268b5026f15224a` (merged #114).
The three-way merge was clean. Core remains pinned to #468 as above;
no Core or SCAL work changed. The shared Reset zoom action now targets
the visible stored, readiness or laboratory plot, with a regression
test including switching back to readiness. No engineering state or
data contract changes.

Verification on this combined code, same Qt/Python package versions
as above:

- `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q tests/test_fluid_lab.py
  tests/test_fluid_special.py tests/test_fluid_qc.py
  tests/test_fluid_readiness.py` — 83 passed, one existing AnyIO warning.
- Both `generate-fluid-lab-fixture.py --studio-smoke` and
  `generate-fluid-special-fixture.py --studio-smoke` in tests/fixtures
  with PYTHONPATH pointing to the exact pinned Core and Qt offscreen
  exited 0. Captured/refused lab and special stored cases loaded through
  actual Core CLI and Studio worker; database and file store unchanged.
- Compileall and staged diff check passed.
- Affected workbench/GUI regression results recorded in PR #118 comments.
  Full suite not repeated locally for this sync; new-head CI and
  independent review remain required, with no field UAT or release claim.
