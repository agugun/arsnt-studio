# Studio #119 — Captured laboratory and EOS pressure inventory

## Ownership and tested pair

ChatGPT, feature/119-lab-pressure, Studio main
`f58fff2c9c336adf2c9d04fac3895146b5a49da1` (merged #118, exact
tree `b82bab960dd970f1632010ce7b05434742055f96`).
Core merged #468 `144e71e6bed867c6484d24db6e46546e78a38022`
(tree `ddeae9514d64755de0319db65e1b3399cb681125`).
Studio editable 1.2.0, Core exact source 1.2.1, target v1.3.0.
Python 3.12.16, SQLite 3.55.0, PySide6 6.12.1, pytest 9.2.0,
pytest-qt 4.5.0, Linux Qt offscreen. No Core or Claude SCAL changes.

## Engineer's workflow

Select the fluid revision → Stored PVT → Readiness evidence → Captured lab
pressure. Choose CCE relative volume, DL Bo_D/Rs_D/oil density or oil
viscosity. Three property-specific populations show paired lab, excluded lab
and EOS observations in absolute bar, with total, finite, omitted pressure
counts, observed min and max. Source table retains exact scoped pointers,
typed pressure/value, Core state/reason and coordinate issues. Selecting
a point or table row highlights the observation and opens its exact raw
Core evidence. Shared reset and theme follow the visible canvas.
Stored PVT pressure (including FIELD psia) remains on its own tab; no
conversion, mapping or range overlap claimed. Finite pressure with invalid
property value remains visible as pressure-only evidence, not a valid fit.
No lab observations inferred from the rounded pairing key or dense DL curves.
DL property counts refer to each property separately, not unique sample counts.
The existing lab matcher validates the transport once; cleared/refused/malformed
or wrong-revision evidence cannot populate this view. Registry digest is not
freshness or current-model binding. No new HTML, approval or database writes.

![Native Qt synthetic captured pressure view with excluded lab row selected](../screens/fluid-lab-pressure-synthetic.png)

## Verification

- Fixture: existing synthetic captured/refused recordings built by actual
  pinned Core CLI; FIELD stored PVTO, captured METRIC CCE/DL and viscosity.
  A CCE row at 400 bar with a nonnumeric property is shown as pressure;
  excluded lab versus EOS observations remain distinct. Null EOS viscosity
  pressure remains in source table, unplotted.
- `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q tests/test_fluid_lab_pressure.py
  tests/test_fluid_lab.py tests/test_fluid_readiness.py tests/test_fluid_special.py
  tests/test_fluid_qc.py` — 87 passed, one existing AnyIO warning, 1.66 s.
- `PYTHONPATH=<absolute pinned Core checkout> QT_QPA_PLATFORM=offscreen python
  tests/fixtures/generate-fluid-lab-fixture.py --studio-smoke` — real Core
  CLI through Studio worker, captured/refused fixtures, selected 400-bar
  source and both unavailable-state views, unchanged database and payload
  bytes; no report dependency. Both exited 0 (synthetic spot checks
  0.255 s captured and 0.322 s refused, not performance benchmarks).
- Compileall and staged diff check passed. Full suite not repeated locally.
  Full CI and independent review pending; local affected-area outcome
  recorded in PR comments. No field engineering UAT or release benchmarks.

## Remaining work

Parent #97 remains open. Expected initialization pressure domain, actual
grid-cell PVTNUM, extrapolation policy, revision comparisons, export/run and
acceptance integration need Core-owned evidence and #99/#110. No assumptions
about engineering eligibility. Guides impacted: User Guide, Developer Guide,
Engineering Methods and References, Test Cases and Troubleshooting. No
protected guide edits.
