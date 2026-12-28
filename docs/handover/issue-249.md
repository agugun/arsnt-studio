# Studio #249 — Selected PVT curve evidence in the native review

Owner Codex/ChatGPT; branch `feature/249-curve-review-plot`. Studio base
`93d2983b5d3be0603a87c9c47473a49b6e6f65f0` (includes #245 and #247);
Core main at review `67eeef6360f5aed04c95b50f413d25125e4cbfe6` (includes #588).
No Core code or contract changes. Existing synthetic Core #581 summary/evidence
fixture from #234 is used, not a fresh live capture from this pair.
Python 3.12, Studio 1.2.0 editable, PySide6-Essentials 6.12.1,
pytest 8.4.2, pytest-qt 4.5.0.

Select a captured PVT curve finding and Inspect evidence. Supported curves
use the exact selected canonical anchor: pressure or saturation Rs axis as
declared by the v1 rule identity, original axis/value units, PVTNUM and Rs
branch, blue captured points, red Core-reported violating pairs; click a point
to select its exact captured source row in the table. The Core result and
blocker remain unchanged. No inferred violation, sorting, interpolation,
new threshold, or model change. Raw evidence remains available. Unsupported
rule/shape, invalid or oversized inputs (>2000 points or pairs), or
nonrepresentable values fall back to raw evidence with an explicit notice.
All projection work is in the existing background evidence read; stale results
cannot reopen a cleared plot. Theme and reset zoom follow the native workspace.

Tests use the repository's synthetic Core-generated
`tests/fixtures/fluid-review-v1-synthetic.json.gz`; mock the already-tested
adapter boundary for Qt lifecycle tests, use the actual captured anchors
for pass/fail/material warnings, saturated/undersaturated curves and exact
pair/point/row matching. No real study or field validation. Offscreen manual
render at 1100×970 checked a PVTO Bo failure: two Core points, one red pair,
pressure bar and Bo rm3/sm3 axes, row identities visible. The final layout
places the color key in the context line instead of over the curve.

`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_review_curve.py
tests/test_fluid_review_workspace.py tests/test_fluid_review_panel.py
tests/test_fluid_review_adapter.py tests/test_fluid_qc.py tests/test_fluid_lab.py
tests/test_fluid_lab_pressure.py tests/test_fluid_readiness.py
tests/test_fluid_special.py`: 136 passed, no skips. Full local suite and
live paired CLI smoke not rerun for this presentation change; required CI,
independent review and engineering UAT pending.

Docs impact: User Guide (curve evidence and row inspection), Developer Guide
(worker projection and bounds), Test Cases, Troubleshooting (raw fallback);
planned, no edits to original guides. Next: extend safe visual evidence to
other scopes and wire authoritative human acceptance only once Core supports it.
