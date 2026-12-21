# Studio #115 — Native depth profiles, PVTW and surface DENSITY

## Ownership and tested pair

ChatGPT, branch `feature/115-native-fluid-special`. Independent branch from
Studio main `690b1e821205f5dd652415232a50cdcda97faaee` (merged #112, tree
`aeb39cf930b616085c6bb583d682d5dc479278c5`), while #114 CI is running.
Core pin `144e71e6bed867c6484d24db6e46546e78a38022` (merged #468, tree
`ddeae9514d64755de0319db65e1b3399cb681125`); no Core changes. Claude's
SCAL implementation remains separate. Studio installed editable 1.2.0,
Core source reports 1.2.1; target 1.3.0. Python 3.12.16 SQLite 3.55.0,
PySide6-Essentials and shiboken6 6.12.1, pytest 9.2.0 / pytest-qt 4.5.0,
Linux Qt offscreen.

## Native engineer's workflow

Open the selected fluid revision's stored QA/QC view. Table selector now
provides the following native plots as part of the same snapshot.

| Table | Horizontal | Vertical | Context |
| --- | --- | --- | --- |
| RSVD | Rs (stored unit) | Depth (increasing down) | EQLNUM, Core global saturated PVTO Rs comparison maximum and effective limit |
| PBVD | Pb (stored pressure unit) | Depth (increasing down) | EQLNUM, Core global all-PVTO pressure comparison maximum and effective limit |
| PVTW | Categorical PVTNUM | Bw, water viscosity, reference pressure, compressibility, viscosibility separately | Bw/viscosity only have mapped legacy plausibility bounds |
| DENSITY | Categorical PVTNUM | Separate surface oil, water, gas densities | Core-reported inclusive legacy indicative ranges |

![Actual Qt RSVD profile, selected above-limit row, synthetic fixture](../screens/fluid-depth-synthetic.png)

Depth plot connects actual stored points within the selected EQLNUM, with gaps
for unplottable values. No interpolation, extrapolation, PVTNUM-to-EQLNUM
mapping, local saturation or cell initialization claim. The dashed guide
displays Core's *effective* comparison limit, with the global reference
maximum/basis and tied limiting PVTO rows identified in the recorded evidence.
Exclusivity violation is a separate reported Core condition, not a local
pressure or Rs range rule. Core reports range outcomes and legacy severity;
Studio only associates exact source anchors and validates the annotation
population/units against the loaded snapshot.

![Actual Qt categorical oil surface density, separate recorded range and above/below values](../screens/fluid-density-synthetic.png)

Reference-property/density plots use marker-only source values and actual
category labels (including nonconsecutive PVTNUMs), all regions or a specific
one. Shading and dashed lines show the existing inclusive Core range only
where valid evidence exists; FIELD bounds are the original stored-system
values. No invented pressure-dependent water curves or reservoir density;
reference-property plots with no mapped range say so. Amber diamonds denote
reported Core violations, blue markers actual values, pink selected source
rows. Counts and notes remain diagnostic, never approval/eligibility.

The virtual source table retains all stored cells, adds current-property Core
state, limit/range, severity, and reason columns, and provides exact
structured evidence as a tooltip. Double-click an evidence cell to open the
existing Core diagnostics with its row-reference selector, including tied
PVTO keys. Select a region or plot, click a marker or table row; guides are
not point anchors. Optional annotation inconsistency/unavailability suppresses
the guide and violation coloring, retains valid raw values and marks
not evaluated. No extra read, HTML, rule thresholds, writes or approval action.
Existing load generation/selection/disconnect and legacy review gates remain.

## Verification

Fixture: `tests/fixtures/fluid-special-v1-metric.json.gz`, actual Core CLI
output, disposable schema-25 METRIC model. Synthetic EQLNUM 1 contains RSVD
and PBVD above-range and within-range points and a conflict; EQLNUM 2 has an
invalid RSVD value. PVTNUM 1,3,7 exercise arbitrary category spacing,
below/above/within and invalid water properties. Previous real Core #111
FIELD fixture checks original FIELD ranges and units. No field data.
- `PYTHONPATH=<absolute Core checkout> QT_QPA_PLATFORM=offscreen python
  tests/fixtures/generate-fluid-special-fixture.py --studio-smoke` — passed.
  Actual configured Core contract/CLI through Studio worker, RSVD reversal and
  exact flagged point, density range and categories, no review server or
  decision. Synthetic spot load 0.302 s (not a benchmark). SQLite digest and
  empty file store unchanged during reads.
- `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q tests/test_fluid_special.py
  tests/test_fluid_qc.py` — **53 passed**, one existing AnyIO/pytest warning.
  Includes malformed/unavailable evidence, reference values, FIELD units,
  exact native table/diagnostic links, invalid gap, depth direction and
  categorical labels, stale clearing, existing stored PVT regression.
- `python -m compileall -q arsnt_studio` / `git diff --check` — passed.
- Final affected-area regression: `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q
  tests/test_fluid_special.py tests/test_fluid_qc.py tests/test_workbench.py
  tests/test_gui.py` — **93 passed**, one existing warning (67.07 s).
- Two-branch compatibility: three-way textual merge of the four files changed
  on both #114 and #115 (CHANGELOG, stored view, compatibility docs, existing
  fluid tests) had zero conflicts. In a disposable local projection of both
  branches, `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q
  tests/test_fluid_lab.py tests/test_fluid_special.py tests/test_fluid_qc.py`
  — **76 passed**, one existing warning (1.68 s). No live branch was merged
  or modified by this check. Counts overlap, not additive.
- Full offscreen suite started; no completed full-suite claim from focused
  results. Final full CI and independent review required.

## Handoff

Keep parent #97 open for remaining plot inventory, coverage, revision
comparisons, run identity, policy integration, engineering UAT and performance.
Pressure-dependent water properties, independently reconstructed density,
local saturation/cell validity, missing experiment metadata, release packaging
and hardware benchmarks not delivered by this slice. No new thresholds.
After #114 and this PR are merged, verify combined Studio main with both
native lab and special-property views using the exact same Core dataset;
then plan remaining engineering-evidence views and next domain.
Docs impact: User Guide, Developer Guide, Engineering Methods and References,
Test Cases and Troubleshooting; no protected Google Docs edits.
