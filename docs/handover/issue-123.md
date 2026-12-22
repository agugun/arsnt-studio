# Studio #123 — SCAL endpoints and regional evidence (prototype checkpoint)

ChatGPT, feature/123-rock-regional-evidence. Branched from merged Studio
main `13b7191fe5df7a3110e07f4f73ae51ba26d8c03f` while #122 CI was
running. Core merged #476 `7cbed957fffe89ca4507be8086fa5a3b422b8366`,
exact tree `d9d4eaaad1c71c6e6f0a09d4df2c683abe455993`.
No changes to Studio #122 or Core.

## Prototype delivered

Standalone native RegionalRockView consumes the loaded Core v1 source.
Grouped same-unit endpoint marker plots with original Core records,
missing endpoint rows, exact source references, Core notebook reasons;
SATNUM/ROCKNUM source populations and recorded coverage/usage predicates;
ROCK reference pressure and compressibility plots, original rows and
reported diagnostic thresholds/states. No recalculation, assumed
correspondence, field pressure multiplier or approval. Actual Qt
prototype screenshots below (not yet integrated in live workbench).

![Actual native endpoint prototype](../screens/rock-endpoints-synthetic.png)
![Actual native reference compressibility prototype](../screens/rock-regional-cr-synthetic.png)

## Verification

Python 3.12.16, PySide6 6.12.1, pytest 9.2.0, pytest-qt 4.5.0.
`PYTHONPATH=<absolute Core checkout> python tests/fixtures/generate-rock-regional-fixture.py`
passed: actual Core CLI synthetic FIELD model, two SATNUM endpoint sets,
missing SGOF in SATNUM 2, verified SATNUM/ROCKNUM arrays, three ROCK
rows with one Core notebook compressibility diagnostic fail; DB/recorded
files unchanged. No field study. Recorded fixture committed.

`ARSNT_STUDIO_ROCK_FIXTURES=<absolute #122 checkout>/tests/fixtures PYTHONPATH=.
QT_QPA_PLATFORM=offscreen pytest -q tests/test_rock_regional.py` —
13 passed, one existing AnyIO warning. Uses four actual Core fixtures
from unmerged #122 (environment override for prototype only), plus
the new fixture. Basic plot/table selection, evidence refusal, region
and compressibility semantics, source-ref signal, reset/theme/clear.
Compileall and diff check passed.

## Blocker and next exact step

Do not open a PR for this incomplete slice until #122 merges. After
merge, synchronize this feature branch from **current main** (normal
merge, no force), confirm exact validated source schema, connect
RegionalRockView to RockStoredView as a tab, pass the same loaded data,
clear on invalidation, route theme/reset and inspect_ref to source
navigation; extend actual Core CLI→Qt workspace smoke and integration
tests incl. stale/unavailable data. Remove the fixture override after
#122 fixtures are in main, add changelog/compatibility entry and final
verified results; run relevant regression tests, then open draft PR
Closes #123. Parent #100 remains open. No CI, independent review,
workbench integration, full engineering UAT or release approval yet.

## Integration after #122 merged

ChatGPT, same feature branch; normal merge from Studio main
`b7dcfcf9066bc60c8fe28b88013b5da457bf3226` after #122, with
prototype head `52ce6759c6b6f2102d160e0ae1eb38ba3df4be14`.
Core pin remains #476 (above). Installed versions unchanged.
The **Endpoints and regions** tab now consumes the same workbench
snapshot as Stored SCAL / ROCK. Original row links select the exact
stored source; zoom, theme and invalidation are wired to the live
workbench. Explicit Core notebook mobile-oil and Cr guides appear only
for consistent applicable bounds, never as approval criteria. Array
populations cover every geo-grid cell, not Flow active cells; no
ROCKNUM-to-ROCK correspondence is inferred.

Actual integrated Qt screenshots (synthetic FIELD fixture):

![Mobile oil window and source evidence](../screens/rock-endpoints-synthetic.png)
![SATNUM and ROCKNUM evidence](../screens/rock-regional-coverage-synthetic.png)
![Reference compressibility and diagnostic guides](../screens/rock-regional-cr-synthetic.png)

`PYTHONPATH=<absolute Core checkout> QT_QPA_PLATFORM=offscreen python
tests/fixtures/generate-rock-regional-fixture.py --studio-smoke` passed
actual Core CLI -> Qt workbench background read; exact SATNUM 2 and
ROCK 2 navigation, revision invalidation, no engineering writes,
database and registered bytes unchanged. The independent
`generate-rock-qc-fixture.py --studio-smoke` command passed all four
actual Core fixtures (SWOF METRIC, SWFN FIELD, mixed FIELD and empty
METRIC).

`PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q tests/test_rock_regional.py
tests/test_rock_qc.py tests/test_fluid_qc.py tests/test_fluid_lab.py
tests/test_fluid_readiness.py tests/test_fluid_lab_pressure.py
tests/test_fluid_special.py` — 119 passed, one existing AnyIO warning;
final regional rerun 16 passed after table-label adjustment. Compileall
and diff check passed. Full suite and affected regression suite started;
record final outcomes on the PR. No field study, SCAL laboratory or
advanced keyword verification, expected pressure-domain multipliers,
active-grid assignment, engineering acceptance or independent review.
Next: CI, different-client review of exact PR head, and engineering
UAT; parent #100 remains open. Docs impact: Studio User Guide QA/QC
workbench; guide changes require maintainer approval.
