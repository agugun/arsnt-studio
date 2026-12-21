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
