# Studio #127 — M0C.4 ROCK pore-volume multiplier

ChatGPT owns `feature/127-rock-pore-volume`.
Studio merged #126 `266f6becc711cdf973343f3922cd919ce52ee834`,
tree `6c5542efd7090b3d50a4369db157708700bcb1e0`.
Core merged #484 `f3c46285e1a6a05b9c6a19399fd6c30a65e1619f`,
local projection tree `73bdb4a658300467854076ece99a67932ce6e7dd`;
reconstructed from the verified #480 projection and 13 changed files
through #484, each blob SHA checked. No changes to Core/Claude's branch.

## Implementation

Core-declared optional formula and coefficient evidence. Exact pinned
formula/source, original row identity, declared units, state and reason
are checked before display. The engineer enters a positive absolute
pressure range in stored units; no pressure is assumed or persisted.
Studio evaluates the exact Core-documented second-order expression
for display only (not an engineering rule). 101 illustrative samples plus
reference pressure if in range; zero Cr is unity, invalid or overflow
records omitted explicitly. Record selection, click-to-sample and
source-row navigation, zoom/theme/reset, stale and edit invalidation.
Tick formatting keeps distinct numeric ticks distinguishable.
Hypothetical stored P ref only; no actual cell/deck phase, STORE,
ROCKOPTS/ROCKCOMP, transmissibility or ROCKNUM mapping inferred.
Unsupported or malformed optional evidence is isolated.

Actual native Qt screenshots from synthetic workspaces; pressure
bounds in the images are deliberately entered for illustration, not
defaults or field estimates.

![METRIC ROCK multiplier](../screens/rock-pore-volume-metric-synthetic.png)
![FIELD and invalid coefficient evidence](../screens/rock-pore-volume-field-synthetic.png)

## Verification

Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0,
pytest-qt 4.5.0, plotly 7.2.0.
`PYTHONPATH=<absolute Core checkout>:. QT_QPA_PLATFORM=offscreen python
tests/fixtures/generate-rock-pore-volume-fixture.py --studio-smoke`
passed three actual Core CLI-to-Qt worker fixture cases: SWOF METRIC,
SWFN FIELD, empty METRIC; valid positive/zero Cr and invalid Cr/P ref;
three curves for five records, source inspection, no acceptance/server
enablement, stale clear and unchanged DB/registered file digests.
Actual generated fixtures are recorded, not invented payloads.

`PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q
tests/test_rock_pore_volume.py tests/test_rock_simulator.py tests/test_rock_regional.py
tests/test_rock_qc.py tests/test_fluid_qc.py tests/test_fluid_lab.py
tests/test_fluid_readiness.py tests/test_fluid_lab_pressure.py tests/test_fluid_special.py`
— 173 passed, including 31 new tests, one existing AnyIO warning.
Native shared canvas trace/render/click regression also passed
(`tests/test_workbench.py::test_native_plot_canvas_renders_all_trace_types_and_clicks`).
Compileall and staged diff check. Full local suite started before final
tick-format and click-detail adjustments; exact-head CI pending.
No field model or simulation verification, no engineering acceptance.

## Next
Different-client independent review of exact PR head and CI before merge.
Parent #100 remains open for laboratory SCAL, deck-specific scaling,
active-cell assignment, compaction/other simulator models, revision
comparison, acceptance integration and engineering UAT. Docs impact:
Studio User Guide QA/QC; master guide edits not authorized.
