# Studio #121 — Native stored SCAL source curves and QA/QC contract

## Ownership and tested pair

ChatGPT, feature/121-native-rock-qc, Studio main
`13b7191fe5df7a3110e07f4f73ae51ba26d8c03f` (merged #120, exact
tree `0282a510b1fec0b54d58bb5632c1fa548a320e85`).
Core merged #476 `7cbed957fffe89ca4507be8086fa5a3b422b8366`,
identical tree to head `ca7d2e62a999f02198330731755cc6f070b5d884`
(tree `d9d4eaaad1c71c6e6f0a09d4df2c683abe455993`). Claude's Core
handoff #475, no Core changes. Studio editable 1.2.0, pinned Core source
1.2.1; Python 3.12.16, PySide6 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
Linux Qt offscreen. Target 1.3.0.

## Engineer's workflow

Select a res model revision in QC workbench → Load rock QA/QC. The
background reader discovers the exact declared command and schema.
Old/incompatible Core, failed read or stale revision is not an empty
valid result. Existing review session is stopped; no review writer,
HTML or approval is needed for native inspection. Source plots show
SWOF / SGOF paired kr, Pc, SWFN / SGFN single-phase kr and Pc, SOF3 oil kr,
using the declared stored coordinates and units. Select a SATNUM or
all; first valid region default. Lines guide the eye for complete
series; incomplete series use markers, not guessed coordinates or
bridges across omitted data. Negative Pc is visible. ROCK reference
pressure and compressibility stay as original rows; no multiplier
inferred. Source row selection highlights original plotted points;
clicking a point selects the exact typed key. Core Diagnostics includes
recorded results, applicability, legacy severity and exact payload;
linked evidence rows navigate to the appropriate source table. Context
shows saturation family, predicate counts, region array read states and
scope gaps. Eligibility remains not evaluated.

![Actual synthetic native SWOF saturation-function view](../screens/rock-qc-swof-synthetic.png)
![Actual synthetic native Pcow incl. negative point](../screens/rock-qc-pcow-synthetic.png)

## Verification

- Four actual synthetic Core CLI recordings via
  `PYTHONPATH=<absolute pinned Core checkout> QT_QPA_PLATFORM=offscreen python
  tests/fixtures/generate-rock-qc-fixture.py --studio-smoke`:
  METRIC SWOF/SGOF with two SATNUMs and text Pc, FIELD SWFN/SGFN/SOF3,
  FIELD mixed with changed/refused SATNUM bytes, METRIC empty. Actual
  worker for each version, no DB or registered file writes; no server
  or approval control enabled. All four passed. No field examples.
- `PYTHONPATH=. QT_QPA_PLATFORM=offscreen pytest -q tests/test_rock_qc.py
  tests/test_fluid_qc.py tests/test_fluid_lab.py tests/test_fluid_readiness.py
  tests/test_fluid_lab_pressure.py tests/test_fluid_special.py` —
  103 passed (16 new rock tests), one existing AnyIO warning.
  Covers strict response/contract, source identity, units, family, invalid
  coordinates, negative Pc, region/state, selection and stale clearing.
- Broader affected-area result recorded in PR comments; full local
  suite not rerun. CI, independent review and engineering UAT pending.

## Deferred work

#100 stays open. Derived endpoint and ROCK/ROCKNUM inventory plots,
region evidence summaries, lab SCAL/RCAL evidence (not persisted in
Core), revision comparisons, multipliers and simulator-ready pressure/
spatial coverage require separate implementation and Core evidence.
No new engineering rules, thresholds, policy or acceptance; no
release approval. Guide impacts: User Guide, Developer Guide,
Engineering Methods and References, Test Cases and Troubleshooting.
No protected guide edits.
