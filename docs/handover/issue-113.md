# Studio #113 — Native captured fluid laboratory matching

## Ownership and pair

- ChatGPT; branch `feature/113-native-fluid-lab`, based on Studio main
  `690b1e821205f5dd652415232a50cdcda97faaee` (merged #112, tree
  `aeb39cf930b616085c6bb583d682d5dc479278c5`).
- Core `144e71e6bed867c6484d24db6e46546e78a38022` (merged #468, tree
  `ddeae9514d64755de0319db65e1b3399cb681125`, same as the previously verified
  #468 head). No Core changes. Claude owns independent Core SCAL work.
- Editable Studio 1.2.0 package; Core source reports 1.2.1 (development
  checkout; exact tree verified, not an installed release). Linux, Python
  3.12.16 / SQLite 3.55.0, PySide6-Essentials and shiboken6 6.12.1,
  pytest 9.2.0 / pytest-qt 4.5.0, Qt offscreen. Target release 1.3.0.

## Engineer's workflow

Select the model revision in QC & Visualization; **Load fluid QA/QC** (renamed
from Load stored PVT) opens a single read-only snapshot. Select **Stored PVT**
or **Laboratory matching**, then the experiment property and plot type.
No additional report/session/material-change approval step is added.

| Experiment property | Captured source | Basis / unit |
| --- | --- | --- |
| CCE relative volume | lab/cce, model/cce | V/Vsat |
| DL oil FVF Bo_D | lab/dl, model/dl_lab_steps | rm3/sm3 relative to residual oil |
| DL solution GOR Rs_D | lab/dl, model/dl_lab_steps | sm3/sm3 relative to residual oil |
| DL oil density | lab/dl, model/dl_lab_steps | kg/m3 at experiment pressure |
| Reservoir-fluid oil viscosity | lab/viscosity, model/viscosity | cP |

All captured experiments are METRIC absolute bar; actual source pressures are
retained. Pressure pairing belongs to Core (3 decimals in this v1 evidence).
No PVTNUM association, re-pairing, EOS calculation, interpolation, conversion,
fit metric recomputation, new tolerance, or approval decision in Studio.

![Native CCE pressure overlay; selected ambiguous source row, synthetic data](../screens/fluid-qa-lab-overlay-synthetic.png)

- Pressure overlay: lab matched/excluded valid observations and all valid
  EOS observations as markers, including unmatched grid points. Invalid
  coordinate/value cases remain in the source tables and are not plotted.
- Crossplot: lab x and EOS y; matched absolute pairs only, common numeric
  bounds and identity reference line.
- Signed residual: Core model-minus-lab residual versus actual lab absolute
  pressure; dashed zero reference.
- Percentage residual: Core supplied relative residual only; a zero lab
  denominator or other undefined relative residual has no marker.
  The selected row still displays its exact raw evidence and reason.
- Separate virtual read-only tables for all lab rows/pairs and all model
  observations. Selected rows show readable exact pressure/value, pair
  candidates, state/reason and Core JSON. Click an observation to select
  its exact pointer via trace/point index. Click a row to highlight its
  corresponding marker or show explicitly that it has no marker in the
  current plot. A matched lab row highlights its unique EOS candidate in
  the overlay. Overlapping point targets can be inspected separately by
  table selection; no inference from nearest pressure or duplicate rounded
  pressure. The external legend avoids obscuring plot extrema.
- Core supplied AARE, RMSE, maximum absolute and mean signed error; absolute
  and relative coverage and exclusions explicitly shown. Complete pairing
  is coverage, not a good fit; unavailable statistics are blank/dash.
- Registry digest/source state and artifact selection reason refer only to
  captured registered bytes, not authenticity, accepted-run binding or
  current-state freshness. Invalid optional lab evidence does not prevent
  valid stored PVT inspection. Strict invalid overall JSON or incompatible
  mandatory response still refuses the snapshot. Selection changes,
  refresh, disconnect and stale responses share the parent generation gate.
  Native canvas toolbar reset acts on the current tab.

![Native DL Rs_D relative residual; selected zero-denominator row is absent from the plot, synthetic data](../screens/fluid-qa-lab-residual-synthetic.png)

## Verification

Real Core generated recordings:
`tests/fixtures/fluid-lab-v1-captured.json.gz` and
`tests/fixtures/fluid-lab-v1-refused.json.gz`, in a disposable schema-25
FIELD revision with a registered synthetic METRIC artifact. The HTML report
is deleted before the Core read; the refused case deliberately changes the
registered bytes. CCE includes a matched pair with distinct actual pressures,
duplicate model candidates, unmatched lab and EOS points and a nonnumeric lab
value; DL includes zero Rs_D and dense DL decoys; viscosity has an invalid
model pressure. No real field-study data, private paths or actual model tuning.
The previous #111 unavailable fixtures still exercise missing payload behavior.

- `PYTHONPATH=<absolute Core checkout> QT_QPA_PLATFORM=offscreen python
  tests/fixtures/generate-fluid-lab-fixture.py --studio-smoke`: passed.
  Actual configured Core CLI contract and qc-data command through Studio's
  Qt worker for both verified and refused payloads: 0.426 s and 0.352 s
  respectively (synthetic spot checks, not benchmark targets). Two stored
  PVT rows retained, no review server/approval, captured model points and
  zero-denominator behavior inspected, database SHA-256 and payload unchanged
  during each read. Captured screenshots on the final native Qt presentation.
- `QT_QPA_PLATFORM=offscreen pytest -q tests/test_fluid_lab.py
  tests/test_fluid_qc.py`: **57 passed**, one existing AnyIO/pytest
  deprecation warning; final-tree tests after external legend. Includes
  optional malformed sub-envelope isolation, property identity and basis,
  exact references, related stored-PVT regressions and no approval/stale
  state. The older #111 mandatory parser test for malformed lab selection
  was replaced by explicit isolation tests per #113.
- `python -m compileall -q arsnt_studio` and `git diff --check`: passed.
- An initial bare full pytest collection failed because the local repository
  was missing from the tests namespace import path (`tests.test_gui`);
  using `PYTHONPATH=.` resolves collection. A broad local run was started
  with that correction before the final external-legend refinement; full
  final-tree CI is required on the PR. See PR/issue for subsequent test
  results; no claim of a completed final full run or field-model UAT.

## Scope left open

No automatic policy application, engineering fit tolerances, persisted
trusted QC run binding, material-change acceptance, revision comparison,
PVTW/DENSITY/RSVD/PBVD specialized visuals, full engineering UAT, release
performance benchmark, Windows/macOS/WSL, installer or field acceptance.
Keep Studio #97, #105, #109 and #110 open. Next slice: specialized native
depth/PVTW/DENSITY evidence views under #97; coordinate separately with
Claude's rock work in Core. Document User Guide workflow, Developer Guide
contract/projection, Engineering Methods and References experiment basis,
Test Cases and Troubleshooting impacts; no protected Google Docs edits.
Independent client review, passing issue/backend-tests CI and maintainer
merge approval are pending.

## Synchronization with main after #116 (2026-12-21)

The original #113 evidence above remains tied to its original revision. The
maintainer requested updating PR #114, which was two commits behind main.
Merged the verified latest Studio main `188e391b700c23338299565c2773b6193dfd16ed`
(tree `690a9441d679a00e3acf729541cae5cc8c4936fe`, #116) into the existing
PR head `3a1cceadfa6c4128e8758fc927b2197f48658caa` (tree
`af20e01d2a87b4af3052ee30b4c186e3d094588f`). Clean three-way merge across the
shared stored view, changelog, compatibility docs and baseline tests; no
history rewrite. This retains the separate native lab tab and the merged
RSVD/PBVD, water and surface density views, exact reference navigation and
legacy review control. #118 remains a separate unmerged PR.

Core remains pinned to merged #468 as above; editable Studio 1.2.0, PySide6
Essentials 6.12.1, Python 3.12.16, pytest 9.2.0. No engineering behavior
changed specifically for this sync. Combined verification on the merged
source:
- `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q tests/test_fluid_lab.py
  tests/test_fluid_special.py tests/test_fluid_qc.py` — **76 passed**, one
  existing AnyIO warning (1.50 s).
- Actual Core integration, `PYTHONPATH=<Core checkout>
  QT_QPA_PLATFORM=offscreen python tests/fixtures/generate-fluid-lab-fixture.py
  --studio-smoke` — verified/refused worker loads passed (0.348/0.258 s
  synthetic spot checks). `tests/fixtures/generate-fluid-special-fixture.py
  --studio-smoke` with the same environment passed (0.334 s). DB/store
  unchanged; fixtures reproduced byte-for-byte. No engineering UAT.
- `python -m compileall -q arsnt_studio` passed. Further affected-area
  verification is recorded in the PR sync comment; final CI on the updated
  head and independent review are required. No merge to protected main
  or field/production acceptance was authorized.
