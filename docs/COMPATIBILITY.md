# Studio and Core compatibility

See the [M5.23 bounded checkpoint (#310)](handover/issue-310.md) for newer pinned Core–Studio read-only parser and migration evidence, distinct from the full test and packaging evidence below. Engineering, native desktop, Flow, packaging and documentation release gates remain open.

## Development pair for 1.3.0 (pre-release, M5 / #108)

| Component | Verified revision | Scope |
| --- | --- | --- |
| [Studio](https://github.com/agugun/arsnt-studio/commit/2f8cc65) | `2f8cc65` + `#308` (`main`) | Contract 1, schemas 25–29; Study Readiness (`#284`, `#288`), native Fluid (+ consolidated fluid review, curve review, draft warning justifications, contextual preflight & automatic fluid QC lifecycle/retry), Rock, Geo, Well, Sim (Material Balance, Timestep Sizes, Operational Controls, History Alignment, Summary Checks, run lifecycle/ResInsight handoff & CSV exports), Init (Independent FIP, Depth/PV/Rs-Rv/Hydrostatic/Saturation Histograms, Table Coverage, Well Connections + Geo link, Initial State slices, Zones/Layers FIP, Mobile Water above OWC), Restart State (cached sliced reads, regions, geo QC, well connections), and filterable Activity Timeline (`#107`). |
| [Core](https://github.com/agugun/arsnt/commit/7d68841) | `7d68841` (`main`) | Contract 1, schema 29 (48 declared commands); `fluid`/`res`/`well`/`results`/`deck qc-data` v1 (including `material_balance`, `operational_controls`, `history_alignment`, `step_series`/`cnv_max`/`mb_max`, `independent_fip`, `depth_profiles`, `saturation_distributions`, `region_references`, `table_coverage`, `completions`), `deck init-state`/`init-zones`/`init-mobile-water`, `study readiness`/`adopt`, `fluid`/`geo`/`res`/`well` `auto-qc-status`/`retry-auto-qc`, `fluid review-*`/`auto-review`, `results state`, `review readiness`. |

**Verified automated M4, M5 & packaging qualification (`Studio 2f8cc65 + #308` + `Core 7d68841`):**
- **Studio offline M4, M5 & contract matrix** (`tests/test_cross_repo_contract.py`, `tests/test_m5_release_gates.py`, `tests/test_m5_packaging_smoke.py`, `tests/test_m5_provenance_and_review_gates.py`, `tests/test_sim_qc.py`, `tests/test_activity_timeline.py`): **126 passed** (contract-1/schema-29 fixture parity across all 48 declared commands including `deck init-state`, `deck init-zones`, and `deck init-mobile-water` + older-Core `NotDeclared` degradation, schema 25–29 negotiation & schema 30 refusal, M4 Material Balance/Timestep/Controls/History/Activity Timeline/ResInsight handoff views, Remaster/ResInsight handoff, source provenance, offline fluid review, packaging/license hygiene, and offline view instantiation budget; **161 passed** including `test_init_zones_view.py` + `test_mobile_water_view.py`).
- **Live Core–Studio paired read-only suite** (`tests/test_m5_live_core_pair.py`, `@pytest.mark.real_core`): **3 passed** (live `contract` at schema 29, `well`/`results`/`deck qc-data` including end-to-end `material_balance`, `operational_controls`, `history_alignment`, and `step_series`, schema-26 → schema-29 upgrade gate, and failed/missing run degradation with byte-identical SQLite SHA-256).
- **Core pure-stdlib M4 & M5 gates** (`tests/test_m5_core_contract_gates.py`, `tests/test_m5_core_packaging_gates.py`, `tests/test_m5_core_provenance_gates.py`, `tests/test_sim_qc_dataset.py`, `tests/test_sim_m4_diagnostics.py`): **32 passed** (contract/schema-29 declarations, M4 material balance, step convergence, operational controls, history alignment, schema-26 → 29 upgrade, CLI subprocess contract exit 0/2, packaging/package-data, and SPE1/SPE9 sample-fixture hygiene).
- **Installation & packaging qualification:** Both `arsnt` (`1.2.1` pre-tag wheel 1,106 KB, 229 `.py` modules, `LICENSE`, 6 console scripts) and `arsnt-studio` (`1.2.0` pre-tag wheel 368 KB, 58 `.py` modules, `LICENSE`, `arsnt-studio` console script) build cleanly, install into a clean paired venv, negotiate Contract 1 / schema 29 / 48 commands (including `deck init-state`, `deck init-zones`, `deck init-mobile-water`), and open a fresh Core-initialized schema-29 workspace read-only with byte-identical SQLite SHA-256.
- **Full Studio offscreen regression sweep** (`QT_QPA_PLATFORM=offscreen pytest -q`, `#302` baseline): **1,297 passed, 27 skipped, 0 failed**.

**Rechecked on 2026-12-31 (`#322`): Studio `5ac1205` + `#322` and [Core `541eb81`](https://github.com/agugun/arsnt/commit/541eb81597b0d8082c1c3d5c53f15b8181656db6).** Core now has joint approval (agugun/arsnt#814), justified warnings (agugun/arsnt#815), blocking mandatory checks (agugun/arsnt#818) and the deck rebuild after an adoption (agugun/arsnt#821). Contract 1, schema 29, 49 declared commands (new: `review approve-together`).
- **SPE1 and SPE9 with real OPM Flow** (`tools/verify-spe-flow-pair.py`, `tools/verify-spe-run-pair.py`): both pass. SPE1 and SPE9 run to their end; four SPE1 runs that were killed, stopped or refused are recorded as failed.
- **`real_core` tests:** 23 passed, 8 skipped (they need workspaces from the S02 and S04 handovers).
- **Full Studio offscreen suite:** 1,386 passed, 0 failed.
- The earlier results in this section are for the revisions they name. See [the handover](handover/issue-322.md).

**Post-#329 qualification checkpoint (#330, 2027-01-01; new Flow run pending).** Studio main `84ab4300e41e15254f9bd7d6fd62a05ea6bceafb` and Core main `ab908cd0f07fcaa818951ea5da1e577746b2e837` (#833). [Studio #329 CI](https://github.com/agugun/arsnt-studio/actions/runs/53086878890) tested merge `0a69e2d9b84d4ed98bbfabd3ad7167218af67dd9`, with the same tree as Studio main, and passed 1,410 tests (31 skipped, 26 subtests passed). The APT build log confirms exact Core `ab908cd0`; fresh Ubuntu 24.04 offscreen installation passed using development package versions 1.2.1/1.2.0 and a disposable signing key. [Core main CI](https://github.com/agugun/arsnt/actions/runs/53086207841) passed 3,008 tests (55 skipped, 644 subtests passed), 11 workspace upgrade tests, 110 installed-wheel tests and pipx. The separate UID lab passed. These results are historical evidence for the named tree, not results from the new Flow workflow.

- #330 pins the existing Flow job to Core `ab908cd0` and adds exact live contract and targeted fresh/upgrade/failed-run read-only tests. The canonical fixture's adoption declaration is source-aligned to #833; its historical `version_line` and sanitized example workspace paths are retained. The new job checks live stable fields, current workspace, guard flags and unchanged database bytes, not that historical metadata.
- New paired SPE1/SPE9 Flow and live paired test results have not yet been obtained. See [#330 handover](handover/issue-330.md). No human engineer acceptance, productivity, native display, ResInsight, production signing or guide publication claim.

**Known limitations / remaining release gates before tagging v1.3.0** (tracked in `#108` and `#190`):
- Automated tests use synthetic/recorded fixtures and disposable SQLite workspaces; the SPE1 and SPE9 runs with real OPM Flow (`#314`, `#316`, `#322`) use stand-in QC reports and test-only approvals, so they are not an engineering acceptance.
- Native desktop Wayland/X11 GUI session verification and signed `.deb` / wheel packaging UAT remain separate release-candidate gates.
- All native QC views and deterministic checks are read-only inspection aids and never replace human engineering approval or simulator validation.

## Development pair for 1.2.0

| Component | Reviewed revision | Check |
| --- | --- | --- |
| [Studio](https://github.com/agugun/arsnt-studio/commit/5e047171f25fd1aca4bdc36bc5046b24039a7712) | 5e04717 · 1.2.0.dev0 | Reads schema 25. Uses Core for engineering decisions. |
| [Core](https://github.com/agugun/arsnt/commit/e1cf37ba2e18027f59d0b9c922c0e360923a2250) | e1cf37b · reports 1.1.1 | Contract 1, schema 25, workspace state `current`. |
| [Released Core v1.1.1](https://github.com/agugun/arsnt/releases/tag/v1.1.1) | Release tag | Lacks `arsnt contract`. Use the [development setup](../README.md#development-preview) to try Studio. |

Run `command -v arsnt` in the shell that starts Studio. Run `arsnt --config /path/to/arsnt.toml contract --json`
and check the database path, contract revision, schema and workspace state. The version and `schema_by`
alone cannot identify a compatible build. Back up your workspace before a migration. Only Core can perform it.

The [offscreen review](https://github.com/agugun/arsnt-studio/issues/6) covered 335 tests against the installed development wheel,
including eight live Core cases with disposable workspaces. The [native review](https://github.com/agugun/arsnt-studio/issues/25#issuecomment-7801316289)
covered Ubuntu Wayland, SPE1 and Norne viewer launches, and same-name Study and Remaster isolation.
These results apply to the revisions above. Follow [release verification](https://github.com/agugun/arsnt/issues/323)
for candidate packages and authenticated clients.

## Stored fluid QA/QC development slice (#111)

The **Load fluid QA/QC** action (called **Load stored PVT** in #111) in QC & Visualization is optional. It uses the
existing Core contract revision 1 and database schema 25; additionally, Core
must declare `fluid qc-data <version_id> --json` and
`dataset_schema: {"name": "arsnt.fluid_qc_dataset", "version": 1}`.
The first supported Core implementation is
[agugun/arsnt#468](https://github.com/agugun/arsnt/pull/468), merged at
`144e71e6bed867c6484d24db6e46546e78a38022`.
Studio does not require this command for any existing review view. An absent
command or unsupported response displays a recovery message instead of an
empty successful dataset; the existing Load QC & Visualization action remains
available. The stored view never runs an HTML report or starts the review server.

For supported data, Studio uses the exact configured workspace and selected
revision, preserving the stored units, exact row keys and Core outcomes.
PVTO/PVDO/PVDG pressure curves, fixed-pressure PVTG curves versus Rv and
stored saturated markers are inspectable with a shared plot/source table.
The remaining stored tables include the native depth and plausibility views
from #115, as described below. The view is diagnostic only: no acceptance, run persistence
or dependency freshness calculation is introduced. See
[the #111 handover](handover/issue-111.md) for tested pairs and explicit limits.

## Captured laboratory matching (#113)

The same Core #468 contract v1 response supplies the new **Laboratory matching**
tab of **Load fluid QA/QC**. No further CLI request, notebook or HTML is needed.
The optional lab section is separately validated against the selected revision:
unavailable, refused or unsupported/malformed lab data blocks only its plots,
not the valid stored PVT data. A malformed overall JSON response or mandatory
stored-data contract still refuses the entire snapshot.

Five properties are supported: CCE relative volume, DL Bo_D, DL Rs_D, DL oil
density and reservoir-fluid oil viscosity. Captured METRIC absolute bar and
each experiment's property basis remain separate from stored deck units, even
for FIELD revisions; DL uses the captured `dl_lab_steps`, never dense DL or
PVTO. Native pressure overlays show actual valid observations (including
unpaired points); crossplots and residuals show only Core-matched pairs.
Undefined relative residuals are excluded. Source rows, candidates, invalid
values, pointers and Core descriptive fit/coverage are preserved. Registry
verification establishes recorded-byte agreement, not engineering readiness,
freshness or proof of an accepted-run binding. Review/approval stays on its
existing path. See [#113 handover](handover/issue-113.md) for synthetic tests
and unverified scope.

## Distribution after Studio #88

Python source distribution and pure-Python wheel, which depends on PySide6-Essentials (QtCore, QtGui and QtWidgets). On Ubuntu 24.04 or newer, also the `arsnt-studio` apt package, which Studio's own release publishes in Studio's signed apt repository, signed with ARSNT's key (`tools/build-deb.sh`, `tools/make-apt-repo.sh`, `.github/workflows/release.yml`). It holds Studio, its own Python and PySide6-Essentials in `/opt/arsnt-studio`, and depends on `arsnt` (any version: Studio's contract check decides) and on Ubuntu's Qt system libraries. Studio's releases are independent of Core's.

## Historical preview results

The tables below describe earlier builds. Their schema 24 requirement and refusal of schema 25
apply to those builds only.

| Studio | Core | Result |
| --- | --- | --- |
| 1.2.0.dev0 (`feature/2-core-contract`) | ARSNT Core `main` at `42a9cda` (the merge of agugun/arsnt#330; reports `arsnt 1.1.1 (main, 2 commits after v1.1.1, 42a9cda)`), contract 1, schema 24 | Supported. Disposable SPE1 workspace: board, requests, feedback and both inventories match the CLI, and the database is unchanged (`tests/test_spe1_integration.py`). |
| 1.2.0.dev0 | Same Core, workspace with `schema_by = '1.1.0'` (upgraded without a migration) | Supported. |
| 1.2.0.dev0 | Same Core, database at schema 25 (from a newer Core) | Refused before any command with Core's recovery; database unchanged. |
| 1.2.0.dev0 | Same Core, pending migration (captured `contract-1-upgrade.json`) | Refused with Core's recovery (`arsnt study list` upgrades after a backup); database unchanged. |
| 1.2.0.dev0 | ARSNT 1.1.0 package (`/usr/bin/arsnt`) | Refused: no `arsnt contract`, needs 1.2.0 or later. Database unchanged. |
| 0.1.0.dev0 | ARSNT 1.1.0 only | The earlier pin on `--version` and `schema_by = '1.1.0'`, which rejected every 1.1.1 install. |

At that review, SPE9, the released 1.2.0 packages and an upgraded real workspace were still pending.


| Component | Verified scope |
| --- | --- |
| Native desktop | Ubuntu 26.04.1 LTS x86-64, GNOME Wayland, CPython 3.12.13 and PySide6 6.12.1. Tested with public SPE1 and SPE9. |
| Automated Qt suite | Linux offscreen CI: the full suite on Python 3.12; on Python 3.11, install, compile and import of every module (#240). Native Windows, macOS, WSLg and other desktop sessions are unverified. |
| ARSNT Core | The Core–Studio contract, `arsnt contract --json` (agugun/arsnt#325): contract revision 1 and SQLite schema 24. Studio checks them, not the version string, and doesn't compare `schema_by` (the release that last migrated the schema). |
| Core CLI actions | ARSNT 1.2.0 or later on PATH. Studio checks the workspace paths, then Core's contract for the workspace: same database, state `current`. Other states stop with Core's recovery message. ARSNT 1.1.x has no `arsnt contract` and is refused. |
| SQLite runtimes | Studio used Python SQLite 3.50.4 for its read-only board. The installed Core CLI used SQLite 3.54.1 for its commands. |

Keep the workspace on a local filesystem in the same Linux environment as Core. SQLite WAL reads can need access to the database's `-wal` and `-shm` sidecars or permission to create them in the same directory. A lock that prevents a board read marks the current observation stale. A Core inbox check that cannot acquire its write lock reports **Unknown**. [SQLite WAL behavior](https://sqlite.org/wal.html#readonly)

The board and manual data results are observations of the selected study. Opening an artifact hands the file to the selected system application. External viewers can load network resources embedded in HTML, so open trusted output. The continuation prompt stays on the clipboard until the user pastes it.

## Distribution and licenses

- Studio declares GPL-3.0-or-later in its metadata and includes the license in both archives. Keep the license and corresponding Studio source available when distributing the wheel. [Studio license](../LICENSE)
- A wheel installation uses a separately installed Python interpreter and Qt dependencies. The current Studio wheel requires PySide6-Essentials. The earlier full PySide6 installation also included Addons, PDF and WebEngine.
- The apt package (#87) bundles Python, PySide6-Essentials and Shiboken6 under `/opt/arsnt-studio`. The Qt libraries and plugins remain separate and dynamically loaded. Because PySide6-Essentials and Shiboken6 6.12.1 declare license choices in `METADATA` without shipping license text files under `.dist-info`, `tools/build-deb.sh` (#90) bundles `/usr/share/doc/arsnt-studio/copyright` (with corresponding-source links and dynamic-relinking notice) and full license texts under `/opt/arsnt-studio/licenses/` (`GPL-3.0.txt`, `LGPL-3.0.txt`, `PYTHON-LICENSE.txt`), verified by `tools/check-apt.sh`.
- Track release-candidate packaging and license signoff in [#6](https://github.com/agugun/arsnt-studio/issues/6). [Python license](https://docs.python.org/3.12/license.html), [Qt for Python licensing](https://doc.qt.io/qtforpython-6/commercial/index.html), [Qt redistribution obligations](https://www.qt.io/development/open-source-lgpl-obligations)
- The SPE1 and SPE9 decks used for verification came from OPM. Those deck headers identify ODbL 1.0 and the Database Contents License. The Studio archives contain synthetic test definitions and no SPE decks, reports, run files, or study databases. [OPM test data](https://github.com/OPM/opm-tests), [OPM data licensing](https://opm-project.org/?page_id=559)

## Depth and reference-property QA/QC (#115)

The same declared Core #468 dataset v1 provides RSVD/PBVD by EQLNUM with
depth increasing downward; Core's reported global effective PVTO comparison
limits and flagged source rows, not local saturation predictions. PVTW Bw,
viscosity, reference pressure, compressibility and viscosibility and separate
surface oil/water/gas DENSITY are stored-reference markers by categorical
PVTNUM. Only the five mapped Core plausibility checks supply inclusive
indicative legacy ranges; FIELD bounds are the recorded rounded values, not
converted METRIC values. Double-click a Core evidence cell to inspect the
exact diagnostic and tied PVTO/source row anchors. Unknown, malformed or
unavailable optional annotation evidence is explicit; valid stored
observations remain. No pressure-dependent water curve, calculated density,
engineering eligibility or approval changes. See [#115 handover](handover/issue-115.md).

## Stored pressure and keyword readiness evidence (#117)

The same Core #468 dataset v1 supplies the **Readiness evidence** tab from
the selected fluid revision. The pressure inventory displays original
stored pressure coordinates by PVTNUM and PVTO Rs branch, PVTG pressure
levels, and distinct PVTW reference-pressure markers with row-level
provenance and observed finite extrema. It never infers a continuous
pressure domain. Keyword and stored-region findings show Core-reported
presence, mapped region comparisons and applicability. Expected
simulation pressure, extrapolation, active-cell PVTNUM assignments
and export/run eligibility are explicitly not evaluated. Captured
experiment coverage is a separate METRIC basis and not numerically compared
with stored PVT; see #119 below.
See [#117 handover](handover/issue-117.md).


## Captured laboratory pressure inventory (#119)

In **Readiness evidence → Captured lab pressure**, the existing validated
Core #468 optional lab section supplies actual absolute-bar laboratory
and EOS pressure markers by experiment property. Finite pressures are
displayed even when the corresponding property is invalid or the pair
was excluded by Core; missing pressure coordinates remain in the linked
source table. Population counts and observed extrema are descriptive,
property-specific summaries, not pressure-domain coverage or fit
acceptance. DL properties may share source row pointers; no cross-property
deduplication or pooling. The stored FIELD/METRIC inventory remains a
separate view in declared source units. No new schema, command, write,
unit conversion, inferred PVTNUM correspondence, or approval gate.
Refused, unavailable, mismatched and malformed lab evidence clears only
lab views; the stored snapshot remains available. See
[#119 handover](handover/issue-119.md).


## Native stored rock QA/QC (#121)

When a res revision is selected in the existing QC workbench, **Load rock
QA/QC** checks Core's declared `res qc-data` command and
`arsnt.rock_qc_dataset` v1 (Core #476) on a background worker. Unsupported
Core or refusal is shown explicitly; **Load QC & Visualization** retains
its existing review path. SWOF, SGOF, SWFN, SGFN and SOF3 are plotted as
stored populations, by SATNUM, without switching families or calculating
interpolated tables. Pcow = Po − Pw; Pcog = Pg − Po; pressure differences
are labelled bar or psi, not psia. Negative finite Pc remains visible.
ROCK reference pressure/compressibility is a source table only. Invalid
coordinates/identities stay inspectable but are not plotted. Core
predicate outcomes (including null table/model and region scopes), exact
source refs, region array state/reason and scope gaps remain separate
from engineering acceptance. No schema change, new report requirement
or Studio engineering write. See [#121 handover](handover/issue-121.md).

## SCAL endpoint and regional evidence (#123)

The same loaded and validated rock dataset v1 supplies **Endpoints and
regions**. Core-derived endpoint markers are grouped by SATNUM, family
and property units; missing data stay missing. Mobile-oil and ROCK
compressibility guides appear only when original Core diagnostics provide
consistent applicable limits. They are notebook diagnostic evidence,
not new policy or acceptance thresholds. SATNUM / ROCKNUM array
populations describe every geo-grid cell, not simulator active cells.
Stored ROCK reference pressure and compressibility are under their
original ROCK region identifiers; no rule tying them to ROCKNUM is
inferred. Original source references navigate to the stored row.
Invalid regional evidence clears the regional view without replacing
the stored tables; project/revision changes invalidate both. No
calculated pressure multipliers, laboratory SCAL, active-cell coverage,
new command, schema change or engineering write. See
[#123 handover](handover/issue-123.md).

## OPM unscaled table endpoints (#125)

The **Endpoints and regions → OPM unscaled endpoints** page consumes
the optional Core-declared `simulator_endpoints` field in rock dataset
v1 (Core #477/#479, merged PRs #478/#480). Eight saturation endpoints,
seven Kr endpoints and PCW/PCG use original stored units and Core's
typed results, state/reason, definition, OPM function, exact row refs,
dependency and interpolation metadata. Markers have categorical
horizontal offsets within each SATNUM for readability only. No endpoint
or interpolation calculation is performed by Studio. Core's reported
phase activity is inferred from stored tables, not deck phase flags;
TOLCRIT is the recorded OPM default, and ENDSCALE and deck TOLCRIT
are not evaluated. Older Core with no optional section retains existing
notebook and stored evidence; the intermediate eight-endpoint contract
is supported. Invalid optional evidence is isolated. No eligibility,
new rule, schema migration, additional command or engineering write.
See [#125 handover](handover/issue-125.md).

## Illustrative ROCK pore-volume multiplier (#127)

**Endpoints and regions → Pore-volume multiplier** consumes the optional
Core-declared `rock_pore_volume` v1 field (Core #481, merged PR #484).
The record table retains original ROCK keys, stored P ref and Cr, unit,
state, reason, source row, formula and selector provenance. No automatic
pressure interval or plot is created. Enter positive absolute pressure
bounds in the displayed units (bar or psia), then choose **Plot selected
range**. The native display evaluates only the audited OPM second-order
formula, using the stored reference pressure, with 101 illustrative
pressure samples plus the reference pressure if inside the interval.
Zero Cr gives a flat multiplier of 1; invalid or nonrepresentable
records are not plotted. Edit either bound or load a new revision to
invalidate the plot. Clicking a sampled value identifies its record
and displays the illustrative numeric sample; no stored model changes.

Actual simulator phase, STORE reference pressure, deck record selector,
ROCKTAB/ROCKCOMP compaction and transmissibility are not evaluated.
PVTNUM is OPM's default; do not infer ROCKNUM from the ROCK record key.
Older undeclared evidence is unavailable, malformed optional evidence
isolated. Numeric tick labels retain existing formatting unless distinct
ticks otherwise round to identical strings. No new engineering verdict,
threshold, command, schema, acceptance or persistence. See
[#127 handover](handover/issue-127.md).


## ROCK selector evidence (#129, development)

At #129, Studio added schema 26 to its existing Core contract 1/schema 25 support (see #188 below for schema 27). Core #486's
`res_rock_selector` migration only adds a constrained `rock_selector` column
and index to `res_model_versions`; existing exposed Studio read columns and
their meanings remain unchanged. Studio checks the actual database schema
against Core's contract on each verified CLI read. Pending migration,
mismatched schema, and any other schema are refused; only Core migrates.

Core #484 (`f3c46285`) provides rock dataset v1 with a v1 source fingerprint and
no stored selector; Core #491 (`af85b228`) provides dataset v1 with fingerprint
format v2 and optional declared `rock_record_selection_qc`. The new ROCK record
selection page consumes the latter when declared. It displays Core evidence
and navigates to exact ROCK source rows. PVTNUM coverage and actual deck
behaviour are explicitly not determined, and no acceptance is implied.
See [the #129 handover](handover/issue-129.md) for the tested pairs and scope.

## Native SCAL table provenance (#131)

Core #492 (`8accf1a`) declares optional `rock_table_origin` in the existing
rock dataset v1. Studio consumes it only when declared; older Core remains
supported under the schema 25/26 and fingerprint v1/v2 checks (schema 27 added by #188 below).
The SCAL provenance tab shows origin by SATNUM, source labels, Core-recorded
Corey values/defaults, and exact stored SWOF/SGOF rows for omitted Pc.
The original zero remains in the table and is plotted separately (orange
diamond, no line through the placeholder). Explicit zero supplied in a
table remains table-supplied. Unmatched spec coordinates have no navigation
link. Malformed optional evidence is refused by region, not treated as a
failed stored snapshot. This is not a fitting or regeneration check and
does not prove laboratory measurements, deck use or engineering acceptance.
Refresh the selected snapshot to obtain updated spec-origin evidence.

## Native stored well, simulation run, and initialization QA/QC (#158, #163, #164, #167, #169, #173, #175, #177, #181, #183)

Under Core contract revision 1 and database schemas 25/26/27 (see #188), Studio
supports three additional read-only declared v1 dataset commands. Each command
is optional for existing review workflows: if an older Core omits a command,
only that read-only view reports a clear recovery message while all other views
remain available.

| Command | Dataset schema | First Core merge | Studio view & wiring |
| --- | --- | --- | --- |
| `well qc-data <version_id> --json` | `arsnt.well_qc_dataset` v1 | `agugun/arsnt#513` (`8aa7898`) | `NativeWellQCView` (`well_data.py`, `well_view.py`, `Load well QA/QC` in workbench) |
| `results qc-data <run_id> --json` | `arsnt.sim_qc_dataset` v1 | `agugun/arsnt#519` (`738bd86`) | `NativeSimQCView` (`sim_data.py`, `sim_view.py`, `Inspect Run QA/QC` on `run`/`view` cards, overlays + CSV export) |
| `deck qc-data <deck_id> --json` | `arsnt.init_qc_dataset` v1 | `agugun/arsnt#523` (`3b23a04`) | `NativeInitQCView` (`init_data.py`, `init_view.py`, `Inspect Init & FIP QA/QC` on `deck` cards, FIP + components CSV export) |

All five v1 dataset readers (`fluid_data`, `rock_data`, `well_data`, `sim_data`,
`init_data`) and their `StudyReader.read_*_qc_data` entry points are verified
together in `tests/test_cross_repo_contract.py` for canonical v1 acceptance,
additive-field forward compatibility, graceful older-Core degradation, strict
schema-version checks, and positive-integer ID validation prior to subprocess
execution. None of these read-only views mutate the database, run Flow, or
bypass human engineering approval gates.


## Schema 27 compatibility (M5.2, #188)

Core #496 adds the `res_lab_scal` migration: a nullable `data_scal.lab_json`
column, `rock_lab_series` and `rock_lab_points`, their index and locks. It
does not remove or rename any existing Studio-declared read column; Core
contract revision 1 and the five QC dataset schemas remain v1. Studio
accepts database schemas 25, 26 and 27, only with a matching Core declaration
and a current workspace for CLI reads. Unsupported future schemas, mismatched
schemas, different workspace paths and pending upgrades are still refused.
Studio never migrates a database; the recovery message is Core's.

The five-reader compatibility matrix now uses an actual sanitized
`arsnt contract --json` recording from Core #525 (6b00984), not a
hand-authored schema-26 contract. The real fresh and upgraded schema-27
workspaces were checked with all five native data adapters and the read-only
board; the prior schema-26 pair also reads fluid and rock. The synthetic
fixtures do not prove engineering acceptance or field-model accuracy.
See [#188 handover](handover/issue-188.md).

## Additive v1 diagnostic sections (#192, #195, #198, #200, #203, #209, #216)

Five optional additive diagnostic sections were added to existing v1 QC
dataset payloads in Core without bumping contract revision 1, database schema
27, or any dataset schema version:

| Command | Additive v1 field | First Core merge | Studio view & CSV export |
| --- | --- | --- | --- |
| `results qc-data <run_id> --json` | `numerical_diagnostics` | `agugun/arsnt#530` (`7e899f9`) | `NativeSimQCView` **Numerical Convergence** tab & `Export Numerical CSV…` (#192, #195) |
| `results qc-data <run_id> --json` | `summary_checks` | `agugun/arsnt#539` (`60f0043`) | `NativeSimQCView` **Summary Checks** tab, failure notice banner & `Export Checks CSV…` (#203) |
| `deck qc-data <deck_id> --json` | `fip_reconciliation` | `agugun/arsnt#532` (`800bec7`) | `NativeInitQCView` **FIP Closure** tab, mismatch notice banner & `Export FIP Closure CSV…` (#192, #195) |
| `deck qc-data <deck_id> --json` | `deck_checks` | `agugun/arsnt#543` (`efd5450`) | `NativeInitQCView` **Deck Checks** tab, failure notice banner & `Export Checks CSV…` (#209) |
| `well qc-data <version_id> --json` | `well_checks` | `agugun/arsnt#536` (`b68d174`) | `NativeWellQCView` **Consistency Checks** tab, failure notice banner & `Export Checks CSV…` (#198) |

All five fields are optional for backward compatibility: older Cores that omit
any of these keys continue to pass reader validation, display `not provided by
this Core version` in the corresponding tab, and keep the corresponding CSV
export button disabled. Both presence (recorded in `tests/fixtures/contract-1-schema-27.json`
from Core `c1684e2`, which also declares `results state` from `agugun/arsnt#546`/`#553`)
and omission are verified across the contract matrix, native Qt views, and CSV
exporters in `tests/test_cross_repo_contract.py`.
None of these diagnostics modify the database or replace human engineering
acceptance. See [#200 handover](handover/issue-200.md), [#216 handover](handover/issue-216.md),
and [#224 handover](handover/issue-224.md).

