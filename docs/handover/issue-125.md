# Studio #125 — M0C.3 OPM unscaled endpoint evidence

Implementation owner ChatGPT, `feature/125-opm-endpoint-evidence`.
Studio merged #124 `75bc3ad860b0fd202970c90a53f48f47b07a135f`,
tree `497691a5981a0b2cdb1cd079d0f756ee60d78c3d`.
Core merged #480 `eae44b708347c69fc9bc543eb8f4d57e0ab91bf6`;
local projection tree `d1c56b0d504375765658cf9120262622318afa9c`,
reconstructed from the exact #476 snapshot and the seven changed
files through #480, each verified by blob SHA. No Core writes or
changes to Claude's work. The later Core main was not the fixture pin.

## Delivered

The native QPainter endpoint page separates simulator evidence from
notebook endpoints and diagnostic guides. Four property groups, all
17 endpoint names, exact SATNUM and source values, Core state/reason,
definition, OPM function, phase basis, TOLCRIT provenance, dependencies,
interpolation arguments/weight and row links. Horizontal marker offsets
are purely categorical to avoid overlapping identical values. No new
threshold, calculated endpoint, scaling, deck phase assumption, storage
or approval. Older undeclared data are not consumed; the eight-endpoint
subset is supported and absent/malformed optional evidence does not
invalidate other loaded data.

Actual native Qt screenshots from synthetic METRIC model:

![Water saturation](../screens/rock-opm-water-synthetic.png)
![Relative permeability](../screens/rock-opm-kr-synthetic.png)
![Capillary pressure with invalid and missing values](../screens/rock-opm-pc-synthetic.png)

## Verification

Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0,
pytest-qt 4.5.0, plotly 7.2.0. Six generated disposable synthetic
workspaces (SWOF METRIC, SWFN FIELD, mixed FIELD, empty METRIC,
oil-water METRIC, family-II oil-water FIELD). Core CLI is actual,
not a hand-authored simulator payload. No private paths or field data.

`PYTHONPATH=<absolute Core checkout>:. QT_QPA_PLATFORM=offscreen python
tests/fixtures/generate-rock-simulator-fixture.py --studio-smoke`
passed all six actual Core CLI → Qt worker tests. Applicable source
links select the original row, mixed/empty show no values, revision
invalidation clears evidence, and all DB and registered file digests
unchanged. Approve/server unchanged. Original #476 fixtures retained.

`PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q
tests/test_rock_simulator.py tests/test_rock_regional.py tests/test_rock_qc.py
tests/test_fluid_qc.py tests/test_fluid_lab.py tests/test_fluid_readiness.py
tests/test_fluid_lab_pressure.py tests/test_fluid_special.py`
— 142 passed, one existing AnyIO deprecation warning. Includes 23 new
tests, declared contract gating, older eight-endpoint shape simulated
by removing additive keys (not a separate Core #478 recording),
both families, typed values and units, missing and invalid evidence,
source identity, click navigation, theme, reset, invalidation.
Full test suite started before final minor presentation/refusal-test
adjustments; final full CI pending, do not conflate local result with
exact-head CI. Compileall and staged diff check passed.

## Remaining

Independent client review of exact PR head, full CI, field engineering
UAT, lab SCAL, active-cell assignments, deck-level ENDSCALE/TOLCRIT,
pressure-dependent multipliers and acceptance integration remain open.
Parent #100 stays open. Docs impact: Studio User Guide QA/QC; no
master guide edit without authorization. Next: assess readiness of
remaining rock/geology slices against declared Core contract.
