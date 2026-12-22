# Studio #129 — M0C.5 ROCK record selection evidence

**Owner:** ChatGPT (Studio only), branch `feature/129-rock-selector-evidence`.
Studio base: merged #128 `de285093f3a7db24bf957309bed4ea91dabeea4c`.
Core pinned to merged #491 `af85b228cb4ffe553a06e6ae3ceb9ab5e2ef2048`;
older compatibility exercised against merged #484
`f3c46285e1a6a05b9c6a19399fd6c30a65e1619f`. Neither Core checkout modified.
Studio source reports 1.2.0; Core #491 reports 1.2.1 development.

## Implementation

Native **ROCK record selection** tab in Endpoints and regions, using optional
Core-declared `rock_record_selection_qc` from the loaded res model revision.
Shows PVTNUM/ROCKNUM selection and recorded provenance, Core coverage state,
record numbering, ROCKNUM array source/state, used values, missing/unreferenced
records and original Core problem descriptions. Exact ROCK record row selection
opens the existing stored source view. Stored selector and actual deck behaviour
are separate; PVTNUM coverage requires fluid NTPVT and is not determined here.
No active-cell assignment, inferred deck behaviour, additional rule, threshold,
acceptance, writes, or recomputation of coverage. Legacy data without the block
and malformed optional sections show an explicit unavailable/refused state.
The pore-volume panel no longer assumes all built decks use PVTNUM.

The #485 Core migration adds a constrained column and index only; read-only
Studio supports schema 25 and 26 with matching contract 1, checks actual database
schema against CLI declaration, and refuses pending upgrades or unknown schema.
The Core dataset schema remains 1; source fingerprint formats v1 and v2 supported.

Synthetic native Qt screenshots:

![ROCKNUM complete](../screens/rock-selector-complete-synthetic.png)
![ROCKNUM gap and missing record, FIELD](../screens/rock-selector-gap-synthetic.png)
![PVTNUM not determined](../screens/rock-selector-default-synthetic.png)

## Verification

Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
plotly 7.2.0. Source checkouts, packages not released.

- `PYTHONPATH=<Core #491 checkout>:<Studio checkout> QT_QPA_PLATFORM=offscreen python -u tests/fixtures/generate-rock-selector-fixtures.py --studio-smoke`:
  nine synthetic actual Core CLI-to-Qt worker cases passed (default PVTNUM,
  explicit PVTNUM, complete ROCKNUM with unreferenced record, gap/missing FIELD,
  constant, absent, digest refused, unavailable, imported metadata).
  Each verifies exact source navigation, invalidation, no review/server activation,
  and unchanged database and file digest. Imported metadata is synthetic, not an
  actual deck import.
- `PYTHONPATH=<Core #484 checkout>:<Studio checkout> QT_QPA_PLATFORM=offscreen python -u <copy of tests/fixtures/generate-rock-pore-volume-fixture.py> --studio-smoke`:
  three actual old schema-25/fingerprint-v1 cases passed (SWOF METRIC,
  SWFN FIELD, empty); navigation, stale clear, old formula, unchanged hashes.
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_rock_selection.py tests/test_backend.py tests/test_rock_pore_volume.py tests/test_rock_qc.py tests/test_rock_regional.py tests/test_rock_simulator.py tests/test_fluid_qc.py tests/test_fluid_lab.py tests/test_fluid_readiness.py tests/test_fluid_lab_pressure.py tests/test_fluid_special.py`:
  **241 passed**, one existing AnyIO warning.
- Full local suite started; it had not completed at handover, so no full-suite
  pass claimed. Exact-head GitHub CI and independent cross-client review pending.

## Next

Review PR and CI before maintainer merge. Core #492 is newer than this pinned
slice: its per-SATNUM table origin/Corey parameters/Pc-not-given evidence is
not consumed here; it needs a separate Studio slice under #100. Then continue
the Geological QA/QC roadmap (#98). No field model, actual OPM run, simulator
deck coverage or field UAT verified. Docs impact: Studio User Guide QA/QC
planned; master edits not authorized.

## CI follow-up — PR #130

On original PR head `2c0404a04bcd34a01954b184f6bfbbb70bb96710`, both
Python 3.11 and 3.12 backend CI jobs reported **524 passed, 8 skipped,
1 failed** in run 51031142519. The failing GUI stale-board regression
still classified schema 26 as unsupported, which contradicts #129's
intentional support. Reproduced locally on that head (1 failed).

Updated the negative GUI regression to use schema 27 (still unsupported),
preserving all stale-state and disabled-action assertions. Added a
positive GUI test that applies the actual additive schema-26 column and
index to a disposable schema-25 fixture, then checks Studio's refresh is
fresh and read-only. No production logic or engineering rules changed.

`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_gui.py::test_unsupported_schema_after_connect_marks_snapshot_stale tests/test_gui.py::test_supported_schema_26_after_connect_refreshes_read_only tests/test_backend.py tests/test_rock_selection.py tests/test_rock_pore_volume.py`:
**101 passed**, one existing AnyIO warning (Python 3.12.16,
PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0).
Full fixed-head CI and independent review pending; Core untouched.
