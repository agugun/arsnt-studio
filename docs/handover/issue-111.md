# Studio #111 — Native stored fluid QA/QC vertical slice

## Ownership and pair

- Implementation owner: ChatGPT; Studio branch `feature/111-native-fluid-qc` from
  Studio main `0ab2c8b945390e8da9551653046173608dfbce4d`.
- Core: merged #468 at `144e71e6bed867c6484d24db6e46546e78a38022`, identical
  source tree to tested #468 PR head `a2d9bdc1fffd87cae9e10dbebcc070f288517878`
  (tree `ddeae9514d64755de0319db65e1b3399cb681125`). No change to Core in this PR.
- Studio source metadata declares 1.2.0. Initial source-only test run had no
  installed metadata; an editable local installation (`pip install -e .
  --no-deps --no-build-isolation`) reports `arsnt-studio 1.2.0`. Core source
  reports 1.2.1 (development checkout with the exact tested tree); release target
  v1.3.0.
  Linux x86_64, Python 3.12.16, PySide6 Essentials 6.12.1, pytest 9.2.0,
  pytest-qt 4.5.0, Qt offscreen.
- Claude Code is independently preparing Core rock (SCAL) QA/QC under Core #440;
  no shared Studio files or branch. Keep #97, #105, #110 and parent Core issues open.

## User experience

Within QC & Visualization, select a fluid model revision and press **Load stored
PVT**. Core's data is read in a background worker with a dedicated StudyReader.
There is no report session, notebook, HTML, WebEngine, AI, EOS invocation, new
dependency or additional approval step. The top bar retains **Load QC &
Visualization** for the existing review path; choosing stored data disconnects
any old review session so controls for another revision cannot appear alongside
the new data. A refusal or unavailable capability shows recovery without
enabling decisions from this evidence.

![Actual native Qt view, synthetic METRIC fixture, selected original table row](../screens/fluid-qc-stored-synthetic.png)

- Exact revision, stored system/status, scoped fingerprint, Core predicate counts
  by result and applicability, captured-lab artifact selection state/reason,
  and visible diagnostic scope limitations.
- Select PVTNUM (EQLNUM for depth-table inspection), table and branch. PVTO
  Bo/viscosity pressure curves are stored Rs families with orange diamonds on
  the explicitly saturated rows. PVDO and PVDG pressure curves are separate.
  PVTG uses fixed-pressure families against actual Rv; an explicit saturated
  pressure-versus-property marker view uses the recorded flag, with no filled
  interpolation or invented envelope. PVTW, DENSITY, RSVD, PBVD are table-only
  in this slice. All eight table populations and declared units are retained.
- Qt native zoom/pan/reset and exact pointNumber/curveNumber-to-composite-key
  linking. Source selection highlights the same point in magenta; a click
  away from a plotted point is not a row anchor. Filter overlapping branches
  to disambiguate coincident plotted points. The existing canvas may omit the
  legend for crowded figures; choose a branch to inspect its identity.
- Invalid/missing cells are retained with their exact types and text; null
  plot values create gaps, not zero or a bridge. Finite invalid physical values
  are not suppressed. An unrepresentable native numeric axis is reported with
  the raw rows still available, never clamped. No Studio-side engineering
  threshold or physical calculation.
- Core diagnostics display the recorded outcome/applicability/reason, original
  structured evidence details and exact referenced rows. A diagnostic with no
  direct row reference remains a diagnostic, not a fabricated source anchor.
  Predicate counts, even successful checks, are not an engineering approval.

## Contract and concurrency

`backend.StudyReader.read_fluid_qc_data` uses a new reader in a Qt worker, checks
the existing workspace/contract/schema and command capability, uses the exact
configured CLI `arsnt --config <workspace.toml> fluid qc-data <id> --json`.
The declared schema must be `arsnt.fluid_qc_dataset` v1, with all required
fields. Strict parsing rejects wrong revision/schema, nonfinite JSON numeric
literals, duplicate JSON keys, incomplete tables, cells inconsistent with
typed identity or references, invalid diagnostic/result structures, and
nonzero exits. Existing Core contract/schema are unchanged. No direct writes.

`FluidStoredView` owns the selected snapshot and a generation identifier. Changing
model or workspace, disconnecting, study switching or losing the current board
invalidates old data and outstanding results. Refresh re-reads the selected
revision; no in-flight data from an earlier target are shared with a new target.
The already-started read-only process is not forcibly killed on invalidation;
its completion is ignored and the subprocess timeout is 60 seconds (plus
the existing 10-second contract check). Qt's virtual source table avoids
allocating an item widget per cell. Rendering and UI selections still operate
on the full returned small-table dataset; larger-table responsiveness and
release benchmarks remain unverified.

## Verification, fixture, and reproducible commands

The two compressed fixtures are actual strict JSON from the above merged Core
source, generated with
`PYTHONPATH=<core checkout> python tests/fixtures/generate-fluid-qc-fixtures.py`
in a temporary schema-25 workspace. They contain synthetic METRIC and FIELD
revisions, two PVT regions, two Rs branches, PVTG pressure branches, eight
populations, 60 mapped predicates and explicit unavailable lab evidence. Their
numbers deliberately exercise Core diagnostics rather than represent a field or
validated physical model. No private data or paths, approval, report or model
generation. The generator checks the database digest and unchanged empty file
store. CI consumes the recordings without requiring Core installed.

Executed locally:
- `python -m compileall -q arsnt_studio`: passed.
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_qc.py`: **34
  passed**, one AnyIO/pytest deprecation warning. Includes actual fixture and
  contract parity, malformed/refused transports, native plots/row selection,
  diagnostic navigation, lifecycle, stale generation/close, unrepresentable
  axes and the Studio button/signal path.
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_workbench.py tests/test_gui.py --maxfail=1`:
  **40 passed**, one warning, on the integrated initial slice before the final
  diagnostic navigation/presentation refinements.
- Actual paired CLI and Qt workbench smoke: generated the same disposable models
  with Core source; temporarily put a launcher executing `python -m arsnt.cli`
  on PATH in the smoke environment; opened each through
  `NativeQCWorkbench.open_stored_fluid(Connection.load(config), revision_id)`,
  waited on the Qt worker, inspected exact six displayed PVTO rows of the
  selected region, checked review server not running and approve disabled.
  Both revisions loaded from actual Core (0.346s METRIC and 0.295s FIELD spot
  timings on this small fixture, not performance guarantees). Verified database
  SHA-256 and empty file store unchanged. Captured and visually inspected a
  1040x780 Qt screenshot with selected row and plot highlight.
- Initial broad `QT_QPA_PLATFORM=offscreen python -m pytest -q -ra --maxfail=1`
  run on the integrated 30-test slice: **296 passed, 27 skipped, 1 failed**
  (585.04s). Existing `test_version_prints_the_installed_version_and_exits`
  stopped the run solely because the source checkout had not been installed
  (`PackageNotFoundError: arsnt-studio`). Eight opt-in S02/S04 tests lacked
  their disposable workspace configs; 19 tmux tests lacked tmux. No new fluid
  tests failed. We then installed the exact local Studio package editable and
  confirmed `arsnt-studio --version` = 1.2.0, without changing the existing test.
- Final affected-area regression `QT_QPA_PLATFORM=offscreen python -m pytest -q
  tests/test_workbench.py tests/test_gui.py tests/test_fluid_qc.py --maxfail=1`:
  **74 passed**, one existing warning (69.27s).
- After editable installation, `QT_QPA_PLATFORM=offscreen python -m pytest -q -ra
  tests/test_version_flag.py tests/test_workbench.py tests/test_workflow_graph.py
  tests/test_fluid_qc.py --maxfail=1`: **77 passed**, one existing warning
  (70.24s). This includes the failed setup test, all tests remaining after the
  earlier maxfail stop, and all final fluid tests. No product code changes were
  needed to fix the missing package metadata.

Counts above overlap; do not sum them as if they were one final baseline. A
single final-tree full CI run is required in addition to these local checks.

## Pending verification / docs / handoff

No full field-model UAT, matched hardware benchmark, live OPM/ResInsight,
Windows/WSL, installer or source-archive release-pair signoff in this task.
No persisted QC run, automatic policy application, lab overlay/residual
plots, advanced PVT/RSVD/PBVD/PVTW/DENSITY plots, unit conversion, revision
overlay or integrated material-change acceptance. Keep legacy review and
owner-confirmed D1–D6 unchanged. Native stored plots work without HTML;
the unchanged legacy review path may still require its original evidence.

Docs: repository compatibility note, Unreleased changelog and this handover.
User Guide (native inspection and review fallback), Developer Guide (adapter,
worker, feature detection), Engineering Methods and References (plot units,
bases, traceable rows and limitations), Test Cases (fixtures and evidence),
Troubleshooting (unsupported/missing/refused data) updates planned. Protected
Google Docs masters not edited or approved.

Next: maintainer reviews the native screenshot and PR, CI verifies final tree,
then independent review. Next Studio slice can reuse the same worker and
dataset for depth and water/density plots or the separate laboratory experiment
match workspace; choose a new child issue. Claude can develop Core rock
projection in parallel under Core #440, without editing Studio #111.
