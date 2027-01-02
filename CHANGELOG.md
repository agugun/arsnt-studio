# Changelog

## 1.3.0 (2027-01-02)

- Check five direct Workflow evidence routes and track SPE1 action counts (#338)

- Open pending Fluid, Geological, Rock and Well QA/QC from Workflow (#337)

- Open pending initialization evidence directly from Workflow (#336)

- Add a separate live SPE1 regression for native presentation interactions preserving adopted models, initialization acceptance and historical simulation evidence (#332)

- Re-pin SPE1/SPE9 Flow qualification after guarded adoption; check the live contract against its fixture and exercise paired fresh/upgrade and failed-run reads (#330)

- Update an adopted model revision explicitly from Readiness, with confirmation and Core’s guarded baseline check; refresh on refusal and report affected tasks without erasing historical runs (#328)

- QC pages fit the default window: the run's and the initial state's exports are in one Export menu, where a row of buttons cut off the plots and hid "Open Run in ResInsight" (#333)

- A simulation started from Studio runs in the background for as long as it takes: its results are stored and its task completed, the pages stay usable, and the status bar shows its time. Studio used to give up after 30 seconds and call it refused. Closing Studio meanwhile asks first; loading data, builds and reports get 10 minutes, and a command Studio gives up on is called that (#342)

- A simulation that failed or was stopped is explained: what Core recorded, where Flow's log is, and how to go on (#343)

- Open exact-target human decisions from stored Fluid and Initialization QA/QC, and the existing joint approval dialog from study Readiness, without a separate Reviews-page visit (#326)

- Re-pin the SPE1/SPE9 Flow pair qualification to Core `81cc7c3` after the QC provenance and run fixes; evidence remains revision-specific (#324)

- Leaving a large run's page with a row of its table selected no longer freezes Studio (14 to 20 s on Norne) (#344)

- Rechecked with Core `541eb81`, which has the 1.3.0 approval rules: the contract fixture, the pinned Core of the SPE1 and SPE9 job and `docs/COMPATIBILITY.md` name it; no change to the app (#322)

- Approve stays locked, and says why, when Core marks a finding as blocking approval (a failed mandatory check, agugun/arsnt#818): in the decision dialog, Approve together and the QC workbench. Rejecting stays possible (#320)

- Reviews and the QC workbench: approving shows what QC found for the submission, as Core lists it, with a field to justify each material warning (agugun/arsnt#815). **Approve together…** approves two or more waiting model versions with one confirmation, all or none (agugun/arsnt#814). Both need a Core that declares them; with an older one, approving a single version is as before (#318)

- Run QC: the notice starts with a warning when Core reports that a run stopped before its simulation ended (agugun/arsnt#801), with the report step it reached, and the log table shows the percent of the simulated time. The opt-in real OPM Flow job moves to Core `9c3d29a` and adds a run stopped with `arsnt runs stop` and a killed run settled by a new session (#316)

- The opt-in real OPM Flow job also runs simulations: SPE1 and SPE9 to their end, one killed partway and one Flow refuses, stored by Core and read by Studio's own parsers, with every stored value compared with Flow's summary file and no file changed by the reads; its Core pin is refreshed (#314)

- Record the pinned Core–Studio read-only integration checkpoint and outstanding release gates with a reproducible disposable audit driver; no production change (#310)

- Refresh canonical `tests/fixtures/contract-1-schema-29.json` from Core `7d68841` (48 declared commands, adding `deck init-zones` and `deck init-mobile-water`), add cross-repo `NotDeclared` degradation tests for `deck init-state`/`init-zones`/`init-mobile-water`, and update `docs/COMPATIBILITY.md` with paired RC wheel qualification (#308, #108)

- Add a focused, opt-in real OPM Flow SPE1/SPE9 initialization-to-Studio verification job with pinned Core, read-only adapter and CSV checks, and pending engineering acceptance (#312)

- Init QC: add a **Mobile Water** tab with the water above its critical saturation above the OWC, per equilibration region, from Core's `arsnt deck init-mobile-water` (agugun/arsnt#766): a plot by depth, a table and its CSV; nothing is judged (#306)

- Init QC: add a **By Zone / Layer** tab with the cells, pore volume, fluids in place and region numbers of the initial state per stored zone and per layer, from Core's `arsnt deck init-zones` (agugun/arsnt#757): a bar plot, two tables and their CSV, read when the tab is opened (#304)

- Synchronize Studio with Core Contract 1 / schema 29 (`a58544d`, 46 declared commands): accept additive schemas 28–29 read-only in `backend.py`, record canonical `tests/fixtures/contract-1-schema-29.json`, update cross-repo contract/release-gate/live-pair suites (schema 26→29 upgrade gate, schema 30 refusal), refresh `docs/COMPATIBILITY.md`, and qualify clean-venv paired Core + Studio wheel/sdist installs (#302, #108)

- Init QC: phase densities by depth, the hydrostatic profile and bubble and dew point beside Flow's pressure, and a plot of Flow's pressure minus the profile, all as Core gives them (agugun/arsnt#751); a missing one shows Core's reason, and the depth bins CSV has the new values (#300)

- Init QC: add an **Initial State** tab with maps and cross-sections of the initial state from Core's `arsnt deck init-state` (agugun/arsnt#747): the restart state view's keyword, layer, row or column, region, pinned cell, *Open in geo model* and geo QC marks, read when the tab is opened; it says when the view no longer describes the deck, and asks for a refresh when it was made again (#298)

- Init QC: add **Rs and Rv by Depth** and **Saturation Histograms** plot tabs, drawn from Core's `depth_profiles` ratios and `saturation_distributions` (agugun/arsnt#743), with the Rs and Rv columns in the depth bins table and CSV and a histogram CSV export; the EQLNUM region chosen on one tab is now the region of all of them (#296)

- Init QC: add a **Pore Volume by Depth** plot tab in `NativeInitQCView` (`init_data.pore_volume_depth_figure`) showing Core's `depth_profiles` bin pore volume and active cell count against depth with stored contact markers (#292)

- Init QC: link well connections and repeated cells in `NativeInitQCView` to the existing Geo spatial viewer via an **Open in Geo Viewer** button and row double-click (`open_geo_cell` -> `Workbench.open_geo_cell`) (#291)

- Count the SPE1 path again on Core and Studio `main`, with the M0A pieces merged: 74 actions as before, context switches 15 → 1, no ID commands (5 → 0), administrative 59 → 54; correct the 1.2 count, which took the builds and the run as terminal commands although Studio 1.2.0's Workflow page offers them (#290)

- Readiness shows what the study uses: an `In use` column with each component's adopted version and the Reservoir case's deck and run, marked `(baseline)` while kept for a replacement still to be adopted, from Core's `adopted` (agugun/arsnt#680); an older Core reads as before, with `not reported` (#288)

- Add a `Readiness` page, where a study opens: each engineering component (Geological, Fluid, Rock, Well) and the Reservoir case with Core's status, reason and next action from `arsnt study readiness` (agugun/arsnt#660), an icon per status and no row colour, *Copy command* and *Show evidence*; an older Core reads "not provided by this Core version" (#284)

- Record the SPE1 action baseline on Core 1.2.1 and Studio 1.2.0: a written protocol from a new study to a stored Flow run without AI, one row per action, and the totals (56 actions, 14 context switches, 15 engineering and 41 administrative), for the M0A before-and-after comparison (#285)

- Show Core's table coverage and well connections in `NativeInitQCView`, as Core gives them with no colour or verdict in Studio: a `Table Coverage` plot tab (each region value's table range beside its cells' range) and table tab, and a `Well Connections` tab with Core's flags, a flagged-only filter, cells connected twice and records not expanded; two CSV exports (#281)

- Recorded the check of two-way selection with ResInsight 2026.11.2 (rips 2026.11.2.1) on SPE1: Studio can set ResInsight's report step and property, and read the cell clicked in ResInsight by polling (0-based, where Studio is 1-based). It can't select a cell or filter a layer in ResInsight's view, and a case id is reused after a reload, so a poll must check the case's file. The one-way launch stays; `docs/handover/issue-37.md` has the capability matrix, the edge cases, a script to repeat them, and the proposed follow-up (#37)

- Display pending, failed and unavailable automatic fluid QC lifecycle observations in native Review; offer exact-submission retry only from a compatible Core contract and preserve existing review/approval gates (#276)

- Show Core's initialization blocks in `NativeInitQCView`, drawn as Core gives them with no tolerance or verdict in Studio: `Fluid in Place: Cells vs Flow` (Core's sums from the cells beside Flow's, one panel per unit, with Core's basis; agugun/arsnt#608), `Depth Profiles` (one EQLNUM region at a time: pore-volume-weighted pressure and saturations with their min and max against depth, datum, OWC and GOC as stored; agugun/arsnt#609), `Region References` (each region number's tables, not-evaluated arrays as "not tested", unused tables listed; agugun/arsnt#618), a banner when the view no longer describes the deck (agugun/arsnt#622), three CSV exports, and "not provided by this Core version" for an older Core (#277)

- Add run-lifecycle summary bar and direct `Open Run in ResInsight` handoff (`resinsight_run_requested`) to `NativeSimQCView` wired to `StudioWindow.open_in_resinsight(run_id=...)`, and sync `tests/fixtures/contract-1-schema-27.json` & `docs/COMPATIBILITY.md` with Core `8cdefd5` (`region_references` on `deck qc-data`) (#274)

- Discover and display current automatic fluid draft QC evidence in native Review, reusing its exact receipt for read-only readiness checks with an explicit live-review fallback (#268)

- Refresh `tests/fixtures/contract-1-schema-27.json` from live Core `d894d46` (35 commands, including `material_balance`, `operational_controls`, `history_alignment`, `fluid auto-review`, `independent_fip`, `depth_profiles`), extend live Core–Studio paired verification in `tests/test_m5_live_core_pair.py` for end-to-end M4 diagnostics, and update `docs/COMPATIBILITY.md` (`Studio 2602eb0` / `Core d894d46`) (#271)

- Add `Operational Controls` and `History Alignment` tabs, deterministic CSV exports (`Export Controls CSV…`, `Export History CSV…`), and double-click observed-vs-simulated overlay to `NativeSimQCView` with graceful older-Core degradation (#269)

- Add `ActivityTimelinePanel` (`arsnt_studio/activity_view.py`) on the Activity tab with Task, Actor, Origin (`Human approval` / `AI / agent` / `System / Core`), and search filtering, explicit Core `study_events` 100-row history-limit indicator, refresh deduplication, and study-switch isolation (#266)

- Add an optional contextual Check review readiness action in native Fluid Review, displaying Core draft evidence, unresolved blockers and the separate legacy guard; discard results when the review or saved draft edits change (#262)
- Add capability-checked Studio adapter operations for explicit Core fluid draft evidence registration, historical receipt lookup and stdin preflight; validate exact intent/evidence binding and preserve every Core blocker without changing approvals (#259)

- Add `Material Balance` tab, mismatch banner, `Export Material Balance CSV…`, and `Timestep Sizes` convergence plot (`step_series`, `cnv_max`, `mb_max`) to `NativeSimQCView` with graceful older-Core degradation (#263)

- Refresh `tests/fixtures/contract-1-schema-27.json` from live Core `90dc76f` (adding `fluid review-register`, `fluid review-receipt`, and `fluid review-preflight` from `agugun/arsnt#602`/`#604`), assert the new declarations in `tests/test_cross_repo_contract.py`, and finalize `docs/COMPATIBILITY.md` `v1.3.0 (pre-release)` pair pins (`Studio 29577e2` / `Core 90dc76f`) (#258)

- Add contextual in-memory draft warning justifications after exact evidence inspection in native fluid review; preserve unresolved blockers and discard on refresh or refusal (#255)

- Simulation run: the "Restart state" tab stops a slice read that a newer one replaces, ending its Core process, and keeps Core's last 32 slice answers for the run, shown again without asking Core and noted in the status line ("from this session's cache: Refresh to read again"). A region slice takes its whole slice from them. They go on Refresh, a new run or listing, or when the workspace's storage paths change; refusals aren't kept (#252)

- Refresh `docs/COMPATIBILITY.md` `v1.3.0 (pre-release)` pair pins to `Studio 691a725` / `Core 0c4ee12` and record the verified automated M5 release-gate matrix across Core and Studio (#253)

- Plot selected captured PVT curve findings with exact Core-reported violating pairs, units and source-row selection in native Review findings; retain raw evidence and refuse unsupported plots (#249)

- Add Studio M5 source provenance and offline fluid review workspace release-gate tests (`tests/test_m5_provenance_and_review_gates.py`) (#248)

- Extend M5 release-gate verification with live schema-26 -> schema-27 upgrade and failed/missing run read-only tests (`tests/test_m5_live_core_pair.py`) plus packaging, dependency hygiene, and offline QC view performance smoke tests (`tests/test_m5_packaging_smoke.py`) (#246)

- Open consolidated Core fluid review findings in the native stored-fluid workspace, with background summary and selected-evidence reads, explicit refresh and stale-result isolation; retain existing plots and acceptance controls (#242)

- Tests: each test's windows are deleted after it, not only closed. A closed Studio window was kept alive by its own signal connections, so every later test built its windows more slowly: the suite in one process took about 51 minutes and now takes about 3. The tmux tests wait until the stand-in client is in raw mode, so a paste can't be lost before it. CI runs the full suite on Python 3.12 and a short install, compile and import check on 3.11, under the same check names (#240)

- Refresh `tests/fixtures/contract-1-schema-27.json` from live Core `c9c63db` (adding `fluid review-data` and `fluid review-evidence` from `agugun/arsnt#580` plus updated `results state` metadata), verify `fluid_review_data` contract declaration and older-Core degradation in `tests/test_cross_repo_contract.py` and `tests/test_m5_release_gates.py`, and update the v1.3.0 pre-release pair pins in `docs/COMPATIBILITY.md` (#241)

- Add live Core–Studio paired read-only integration test (`tests/test_m5_live_core_pair.py`, `@pytest.mark.real_core`) verifying real `contract`, `well qc-data`, `results qc-data`, and `deck qc-data` end-to-end with unchanged SQLite SHA-256, and record the v1.3.0 pre-release development pair and remaining release gates in `docs/COMPATIBILITY.md` (#232)

- Add automated offline M5 release-gate verification suite (`tests/test_m5_release_gates.py`) covering schema 25/26/27 negotiation and refusal, Remaster/ResInsight handoff preservation, approval/failed-run/stale-acceptance isolation across native QC views, and packaging/license/import hygiene (#229)

- Simulation run: the "Restart state" tab marks the geo model's warn and fail QC findings in their cells as Core lists them (agugun/arsnt#578): outline squares, red for fail and amber for warn, a layer finding on its whole layer, with a "QC" checkbox; hover and the pinned cell name each cell's findings, and a "Geo QC findings" row lists them with what of each is in the slice, or gives Core's reason. The native canvas draws a "square" marker (#231)

- Simulation run: the "Restart state" tab's "Region" choice narrows the slice to one region of the run's INIT file as Core lists them (agugun/arsnt#573), one choice per keyword and value with its cells: cells outside the region in a neutral colour apart from inactive ones, with a legend, the colour range over the region, the Slice row giving Core's counts in and outside it, and the region kept over slice changes; off with Core's reason when the run has no regions (#228)

- Refresh `tests/fixtures/contract-1-schema-27.json` from live Core `c1684e2` (adding `results state` from `agugun/arsnt#546`/`#553`) and verify `results state` declaration and older-Core `NotDeclared` degradation in `tests/test_cross_repo_contract.py` and `docs/COMPATIBILITY.md` (#224)

- Simulation run: the "Restart state" tab draws the step's well connections in the slice as Core reads them from the restart file (agugun/arsnt#558): open filled, shut hollow, each well named once, with a "Wells" checkbox; hover and the pinned cell say each connection's well, open or shut and ICON status, and a "Wells in slice" row counts them per well or gives Core's reason. The native canvas draws a hollow "circle-open" marker (#226)

- Simulation run: in the "Restart state" tab a click pins a cell, and "Open in geo model" opens the deck's geo version in the workbench at the cell's layer with the cell pinned, offered only where Core's comparison of the run's grid with the geo version (agugun/arsnt#550) allows it: same dimensions and ACTNUM compared. A cell Core lists as active on one side only is offered with Core's words as a notice; the comparison is shown in a "Geo model" row, geometry not compared (#222)

- Inspect Core read-only review readiness on exact pending engineering model revisions from Study Overview, separately showing legacy guards and engineering acceptance state, without adding an approval gate (#215)

- Add a capability-checked read-only adapter for Core consolidated fluid review summaries and exact selected-scope evidence; validate review identity, canonical hashes and source pointers without changing existing views or acceptance (#234)

- Simulation run: a "Restart state" tab beside the stored run's plots shows Core's restart state slices (agugun/arsnt#546): choose a report step, a keyword written at it, and a layer, row or column; the slice is drawn on cell-index axes coloured over its own min and max, inactive cells grey, with Core's unit (Eclipse convention, or the reason none is given), stats and file provenance, and the cell under the pointer. An older Core gets a notice (#219)

- Refresh `tests/fixtures/contract-1-schema-27.json` from live Core `79b1dc5` and assert all five additive v1 diagnostic keys (`well_checks`, `numerical_diagnostics`, `summary_checks`, `fip_reconciliation`, `deck_checks`) end-to-end across contract declarations, native Qt views, and CSV exporters in `tests/test_cross_repo_contract.py` and `docs/COMPATIBILITY.md` (#216)

- Show Geological, Fluid, Rock and Well model revisions together in Study Overview with recorded status and QC report presence, plus explicit one-click QA/QC navigation for multiple pending revisions; no baseline or approval policy change (#212)

- Add a standalone native fluid review panel with scope/outcome filtering, Core-reported blocker focus, exact finding references and selection-bound evidence requests; no approval or existing workspace integration yet (#237)

- Workbench: Core's metadata, views and clicks are read off the GUI thread, one at a time, on the workbench's own thread; the last picture stays, greyed, under "Asking ARSNT Core…" while it waits, the controls stay usable, a click on the old picture is ignored, and an answer (or error) for a view, revision or session no longer shown is dropped. Writes and the decision stay as they were (#214)

- Display Core's additive deck/initialization consistency checks (`Deck Checks` tab and failure banner in `NativeInitQCView`) and add deterministic CSV export (`export_deck_checks_csv`, `Export Checks CSV…` in `init_data.py`/`init_view.py`), degrading gracefully when omitted by older Core versions (#209)

- Open the exact pending model revision directly in the existing QA/QC workbench from Study Overview when only one model awaits review, rechecking the board before navigation and leaving all Core approval controls unchanged (#206)

- Display Core's additive simulation summary consistency checks (`Summary Checks` tab and failure banner in `NativeSimQCView`) and add deterministic CSV export (`export_summary_checks_csv`, `Export Checks CSV…` in `sim_data.py`/`sim_view.py`), degrading gracefully when omitted by older Core versions (#203)

- Workbench: an imported grid's layer map can be shown in map coordinates (agugun/arsnt#540) where Core offers it: an "Axes" choice on layer maps, Core's flat cell mesh drawn at equal x and y scale with its colour bar, left-out cells in grey, a click inside a cell reaching Core's locate, faults as in #202, and a basis line saying it's each cell's top face; other 3D figures are refused, not projected (#208)

- Extend the cross-repo v1 QC contract compatibility test matrix (`tests/test_cross_repo_contract.py`) and `docs/COMPATIBILITY.md` to cover Core's three additive v1 diagnostic sections (`well_checks`, `numerical_diagnostics`, and `fip_reconciliation`) across both newer and older Core payloads (#200)

- Workbench: an imported grid's section by depth (agugun/arsnt#535) is drawn with its uneven columns where they are, a click on it reaches the cell rather than a layer line, a click on a fault shows Core's fault text and pins nothing, the basis line says what Core drew it by, and a line under each layer map and section lists the faults Core drew (#202)

- Display Core's additive well consistency checks (`Consistency Checks` tab and failure banner in `NativeWellQCView`) and add deterministic CSV export (`export_well_checks_csv`, `Export Checks CSV…` in `well_data.py`/`well_view.py`), degrading gracefully when omitted by older Core versions (#198)

- Add deterministic CSV export for Core's numerical convergence diagnostics (`export_numerical_csv`, `Export Numerical CSV…` in `sim_data.py`/`sim_view.py`) and regional-vs-field FIP closure reconciliation (`export_fip_closure_csv`, `Export FIP Closure CSV…` in `init_data.py`/`init_view.py`) (#195)

- Display Core's additive numerical convergence diagnostics (`Numerical Convergence` tab in `NativeSimQCView`) and regional-vs-field FIP closure reconciliation (`FIP Closure` tab and mismatch banner in `NativeInitQCView`), degrading gracefully when omitted by older Core versions (#192)

- Workbench: the QC findings table shows Core's observed value and limits for each geo finding, with Core's evidence (where each limit is set and why) as the tooltip, and keeps them with a pinned finding (#194)

- Accept matching Core contract 1 and database schema 27 (additive laboratory SCAL storage), retain schema 25/26 and strict future/mismatch/pending-upgrade refusal, and verify all five native QC dataset readers with actual fresh and Core-upgraded schema-27 workspaces (#188)

- Workbench: a property statistics table from Core with every property's count, missing values, range, mean, spread, P10/P50/P90 and values outside existing QC limits, for the whole version or by region ID, by cell or pore volume, with the cell filter, and a row's histogram one click away (#187)

- Add deterministic CSV export for stored well summaries (`export_wells_csv`, `Export Wells CSV…`), completions (`export_completions_csv`, `Export Completions CSV…`), and events (`export_events_csv`, `Export Events CSV…`) to `NativeWellQCView` (`well_data.py`, `well_view.py`) (#185)

- Add cross-repository v1 QC dataset contract compatibility test matrix (`tests/test_cross_repo_contract.py`) covering `fluid_data`, `rock_data`, `well_data`, `sim_data`, and `init_data` (canonical v1 acceptance, additive-field forward compatibility, older-Core graceful degradation, strict schema-version rejection, and pre-subprocess ID validation) and document `well qc-data`, `results qc-data`, and `deck qc-data` v1 in `docs/COMPATIBILITY.md` (#183)

- Add deterministic CSV export for stored field & regional Fluids-in-Place (`export_fip_csv`, `Export FIP CSV…`) and linked deck component revisions (`export_components_csv`, `Export Components CSV…`) to `NativeInitQCView` (`init_data.py`, `init_view.py`) without touching `workbench.py` or `plot_canvas.py` (#181)

- Wire native initialization and fluid-in-place QA/QC into ARSNT Studio (`StudyReader.read_init_qc_data` in `backend.py`, async `ReadInit` loader and stored-view lifecycle in `init_view.py`, `open_stored_init` in `workbench.py`, and `launch_stored_init` / `Inspect Init & FIP QA/QC` task-card action in `app.py`) (#177)

- Show Core's revision comparison: a table comparing this version with another property by property, with Core's activity counts and rule, a row's diff map in one click, Core's changed-cell line above the diff map and which version has a clicked cell active (#179)

- Add multi-vector overlay comparison (`+ Overlay`, `Clear overlays`, `active_vectors()`) and non-interpolated CSV export (`export_vectors_csv`, `Export CSV…`) to `NativeSimQCView` (`sim_data.py`, `sim_view.py`) without touching `workbench.py` or `plot_canvas.py` (#175)

- Add native read-only initialization and fluid-in-place QA/QC reader (`arsnt_studio/init_data.py`) and Qt view (`arsnt_studio/init_view.py`) for Core's declared `arsnt.init_qc_dataset` v1 payload (`arsnt deck qc-data <deck_id> --json`), rendering component approval/unit tables, field & regional FIP bar charts, init checks, and hash-bound `accepted_current`/`stale_acceptance` banners without touching `workbench.py` or `plot_canvas.py` (#173)

- Draw Core's cell filter on layer maps, sections and profiles: the left-out cells' grey trace never sets the colour bar and is named in the hover, a profile shows Core's "left out by the cell filter" state and count, a clicked cell says when it is outside the filter, and Core's filter line sits above the picture (#171)

- Wire native simulation run QA/QC into ARSNT Studio (`StudyReader.read_sim_qc_data` in `backend.py`, async `ReadSim` loader and stored-view lifecycle in `sim_view.py`, `open_stored_sim` in `workbench.py`, and `launch_stored_sim` / `Inspect Run QA/QC` task-card actions in `app.py`) (#169)

- Add native read-only simulation run QA/QC reader (`arsnt_studio/sim_data.py`) and Qt view (`arsnt_studio/sim_view.py`) for Core's declared `arsnt.sim_qc_dataset` v1 payload (`arsnt results qc-data <run_id> --json`), validating contract/JSON strictly and rendering scope-filtered summary vector plots, field overview, Flow log diagnostics, lazy output artifacts, and explicit `execution_vs_qc` / `scope_gaps` notices without touching `workbench.py` (#167)

- Add native well trajectory X–Y plan view (with equal aspect and surface/TD markers), BHP/THP pressure-vs-date plot, and field-wide X–Y well-head & trajectory map to `NativeWellQCView` (`well_data.py`, `well_view.py`) without touching `workbench.py` (#164)

- Wire native stored well QA/QC into ARSNT Studio (`StudyReader.read_well_qc_data` in `backend.py`, async `ReadWell` loader and stored-view lifecycle in `well_view.py`, `Load well QA/QC` button and read-only session switching in `workbench.py`, and `launch_stored_well` in `app.py`) (#101)

- Show Core's grid summary and cell property tables natively in the QC workbench (GT01/GT02): the summary as Core's rows, with "not recorded" said as Core says it; the cell table paged by Core (200 rows by default, 1 to 1,000), with its units, empty cells for Core's nulls, inactive cells greyed, keyword sources, "go to cell", the cell filter, and a row that pins its cell with a new "Layer map at this layer" action (#162)

- Add native read-only stored well QA/QC reader (`arsnt_studio/well_data.py`) and Qt view (`arsnt_studio/well_view.py`) for Core's declared `arsnt.well_qc_dataset` v1 payload (`arsnt well qc-data <version_id> --json`), validating contract/JSON strictly and rendering trajectory (TVD vs MD with MD completion overlays), per-well ISO-date rate events, field schedule, stored tables, and explicit unavailable QC / scope-gap notices without touching `workbench.py` (#158)

- Add one geological cell filter across the statistics views with Core's numbers: choose layers, a zone and region IDs Core offers, kept while switching between the distributions, crossplot, volumes and grid quality views and greyed on views that take none; the statistics panel leads with Core's count of the active cells that pass, and comments, Core's echo and other revisions restore the filter, naming what a revision lacks (#157)

- Support proportional ISO 8601 date/datetime axes in the native plot canvas (automatic detection and `type: "date"` axes, nice calendar date ticks, ISO date `range`/`tickvals`/`shapes`/`annotations`, ISO date hover formatting, and ISO date strings in click payloads), preparing for well history, cumulative and schedule views (#155)

- Draw filled `rect` shapes (`fillcolor` with alpha, explicit `opacity`, `line` outline with `width: 0` meaning no outline, data/paper/domain references, and Plotly `layer` ordering above traces by default or `"below"` underneath) and `layout.annotations` (data/paper/domain references, `xanchor`/`yanchor`, `font` colour/size, `showarrow` plain text or leader line, clipped to the plot area) in the native plot canvas (#152)

- Add the geological vertical property profiles (G06) with Core's numbers: choose a property and a well or a column (I, J) Core offers, and read Core's per-layer rows (inactive cells never shown as values), counts, depth basis, QC-limit layers and the change across each layer boundary; a layer row pins its cell, and a pinned cell offers the profile through its column (#151)

- Support list colour scales (`[[position, colour], ...]`, linear between distinct stops and hard-stepped at shared positions, falling back to the default on malformed input), explicit colour-bar `tickvals`/`ticktext`, and explicit axis `tickvals`/`ticktext` on linear and log axes in the native plot canvas, keeping named scales, category axes and figures without those fields unchanged (#144)

- Add the geological grid quality view (G09) with Core's numbers: choose a cell geometry metric Core lists (bulk volume, DX, DY, DZ, centre depth or an aspect ratio) and read Core's statistics with its units, and Core's geometry flags with their counts, PINCH and MINPV marked as information; select a flag to step through its cells on the layer map, as a geometry flag and not a QC finding; layer maps also show Core's thickness, depth, bulk volume and active cells (#146)

- Add the geological volumes view (G08) with Core's numbers: group by the layers, zones or region keywords Core offers, or compare with another version of the model; the statistics panel lists Core's bulk, net rock and pore volumes with Core's units, totals, convention and notes, or this version, the base and the difference by group, and a click on a bar pins its layer or zone (#143)

- Add the geological property histograms and porosity-permeability crossplot (G04/G05) with Core's statistics: choose the property, weight (by cell, or pore volume where Core offers it) and log scale, or colour the crossplot by a region keyword Core lists; Core's bins are drawn as bars, Core's counts, percentiles and QC-limit counts are listed as Core gives them (a value Core didn't send says so), and a click on a crossplot point pins the cell Core locates (#141)

- Locate a geological QC finding in the spatial viewer: say which cells, layers, wells or zones Core recorded it is about (or that an older report didn't record them), step through its cells to the layer map with each cell pinned and its I/J sections offered, and mark the cells at Core's own cell centres on layer maps and by-layer sections, without guessing a position Core's figure doesn't give (#139)

- Link geological review comments and views both ways: open a comment on the view it was made on with its anchor pinned, show another revision's comment here with what this revision lacks or load its own revision, select a comment from its pin on the map or section, and say when a comment has no view to open (#135)

- Add native geological I/J cross-sections through a Core-confirmed cell or a well, opening a layer-map cell's sections from its pin with Core's own IJK identity, active state and values, labelling physical-coordinate and grid-index views, carrying the selection across revisions with what each lacks reported rather than clamped, and drawing Core's plotly typed-array figures, which the native canvas previously left empty (#133)

- Add native per-SATNUM SCAL table provenance and given/defaulted Corey parameters, exact blank-Pc stored-row links and separate zero-placeholder markers; keep missing and malformed evidence distinct from stored data (#131)

- Add native Core ROCK selector provenance, regional coverage and source-row evidence; retain older rock datasets, distinguish stored selection from actual deck behaviour, and support matching Core database schemas 25 and 26 without migrations or new engineering rules (#129)

- Add native illustrative ROCK pore-volume multiplier plots over an explicitly entered absolute pressure range, using Core’s pinned OPM second-order formula and stored coefficients, with exact row provenance, no inferred deck selection or engineering acceptance, and distinct numeric tick labels (#127)

- Add native OPM unscaled saturation, relative permeability and capillary pressure endpoints by SATNUM, with Core states, phase basis, interpolation metadata and exact source-row navigation, separately from notebook diagnostics and engineering acceptance (#125)

- Add native Core-derived SCAL endpoints by SATNUM, mobile-oil notebook guide, SATNUM/ROCKNUM population and coverage evidence, and ROCK reference pressure/compressibility with exact source-row navigation and recorded Core diagnostic bounds; keep engineering acceptance separate (#123)

- Add native stored rock QA/QC from Core’s declared res dataset v1: saturation-function and capillary-pressure plots by SATNUM, exact source rows, ROCK reference properties, mapped diagnostic links and array read states, with existing review unchanged (#121)

- Extend native fluid readiness with captured laboratory and EOS pressure observations by experiment property, separate stored and captured units, property-specific extrema/counts and exact linked excluded/invalid source rows (#119)

- Add native captured fluid laboratory matching (five experiment properties, pressure overlays, crossplots, signed and percentage residuals, Core fit coverage and exact source evidence), keeping stored PVT and legacy review independent of refused lab artifacts (#113)

- Load stored fluid QA/QC directly from Core’s declared versioned read-only dataset in the QC workspace: native PVT curves with region/branch filters, exact linked source rows and diagnostic references, explicit unavailable evidence, background reads and older-Core fallback; existing review and approval unchanged (#111)

- Add native RSVD/PBVD depth profiles and regional PVTW/DENSITY reference-property plots, with Core-reported limit/range guides, violation markers and exact linked evidence (#115)

- Add native fluid readiness evidence: stored pressure observations and extents by region/branch, mapped keyword and stored-region findings with linked source navigation and explicit unsupported simulation checks (#117)

- Document the Studio 1.2.0 installation and review workflow in the README. (#95)

- Add a thumbnail gallery and browser player for all nine ARSNT 1.2.0 previews, including the SPE1 Remaster handoff. (#27)

## 1.2.0 (2026-12-17)

- The apt package (`tools/build-deb.sh`) now bundles `/usr/share/doc/arsnt-studio/copyright` (covering ARSNT Studio GPL-3.0-or-later, bundled CPython PSF-2.0, and bundled Qt 6 / PySide6-Essentials / Shiboken6 LGPL-3.0/GPL with corresponding-source pointers and dynamic-relinking notice) and full license texts under `/opt/arsnt-studio/licenses/` (`GPL-3.0.txt`, `LGPL-3.0.txt`, `PYTHON-LICENSE.txt`), verified by `tools/check-apt.sh` (#90).
- Studio installs with apt on Ubuntu 24.04 or newer, from its own signed repository. It is optional, like OPM Flow beside ARSNT Core, and released on its own. Core's `get.sh` installs it with `WITH_STUDIO=1` (agugun/arsnt#402), or `sudo apt install arsnt-studio` once its source is added. A `vX.Y.Z` tag publishes the wheel, the sdist, the package and the repository, signed with ARSNT's key. `arsnt-studio --version` gives the version that `arsnt doctor` reports. Studio now depends on PySide6-Essentials, the QtCore, QtGui and QtWidgets it uses, rather than the whole of PySide6, which cuts the package from 201 MB to 77 MB. CI installs the package from a signed repository in a clean Ubuntu 24.04, where Qt's libraries must resolve and Studio must start (#87).
- The opt-in S02 and S04 integration tests (`ARSNT_STUDIO_SPE1_CONFIG`, `ARSNT_STUDIO_PACKAGE_CONFIG`) find the installed `arsnt` on PATH again: they are marked `real_core`, and only such a test is exempt from the autouse guard that hides the installed Core; every other test stays isolated from it, as before, and without their configs all eight still skip (#85).
- The Remaster comparison details line now reads Core's recorded plural `days` field in `init` `detail.records` (preserving `0` / `0.0` and legacy singular `day`, keeping provenance such as `time-zero runs of both decks`, and never inventing missing times) (#83).
- A Remaster's comparison verdict is shown separately from stage completion in the overview, summary banner, property editor, workflow graph `compare` details and AI evidence: a color-and-icon badge beside the stage progress reports match, differences, partial/unavailable evidence, not run (`--rebuild` not used) or unverified (older records without level results), and the Comparison section lists Core's recorded per-level outcome and reason without ever inferring a match from stage completion; reads Core's top-level `comparison` block (agugun/arsnt#393) when present and falls back to `compare.detail.checks` for earlier records, keeps **View report**, manual handover and read-only Remaster behavior intact, and clears the previous verdict when switching projects (#80).
- Show the paired Core setup, Study and Remaster screens, human review, optional AI evidence and ResInsight targets in the README. (#26)
- The source archive ships the tests' fixtures (Core's recorded contracts, the Remaster record, the readiness and AI-screen samples), so its tests run from it; `tools/check-sdist.sh` builds both packages from the committed tree, installs the wheel in a clean environment, checks it starts, and runs the full suite from the unpacked archive, and CI runs it on every pull request (#79).
- Remasters (agugun/arsnt#355) appear in the study selector beside the Studies, as `<name> · Remaster`, once Core's contract declares `arsnt projects --json`; a Study and a Remaster of the same name stay apart. A selected Remaster is read through Core (`arsnt remaster status --json`) and shown in the existing pages: the overview gives its source, status, each stage with Core's reason, **Open recovered data folder**, **View report** and what is safe to copy (the whole package, or each dataset with what it needs beside it; PVT, SCAL and completions only in the package); the workflow graph draws its stages with Core's dependencies. Studio copies and loads nothing, and Study actions stay off. Switching project clears the other's state and discards a late answer; an output that is missing, or outside the Remaster's folder, doesn't open. AI previews name the workflow and the project id, and a Remaster can be attached as evidence, checked again through Core before sending. An older Core, or no `arsnt` on PATH, lists Studies only, as before; Core failing marks the board stale, keeping what it showed (#75).
- Studio reads ARSNT database schema 25, which Core 1.2.0 moves to (agugun/arsnt#368): a workspace upgraded by Core opens, and one still at schema 24 is refused with Core's upgrade message, as before. The tests read Core's real contract at schema 25, newly recorded; the older recordings are kept as they were (#76).
- A deck whose initial-state acceptance is no longer its own (its view made again with other results, its files or Flow options changed), which Core's run gate refuses, waits again on the board: once Core's contract declares `arsnt review list --json` (agugun/arsnt#347), Studio asks Core, and the Reviews page, the overview and the workflow graph show the deck with what changed, who accepted it and the next step. A new decision is offered, or blocked with Core's next step when Core says it would refuse it (agugun/arsnt#349). Core is asked again when something it checks may have changed, at least every minute, and always just before a decision; Core's contract is read again each time it is asked; if Core fails or answers out of form, the board keeps what it showed and is marked stale. Only the workspace Studio connected to is asked about, and only the columns Core's contract declares are read. An older Core's board, or one read without Core's program, is unchanged (#73).
- The Reviews page passes the QC report and submission it showed (or a deck's initialisation view) to Core's terminal decision, in the command it runs and the one it copies, so Core refuses a decision on a version resubmitted since, before asking for the word (agugun/arsnt#339); the board reads the submission time, so Studio's own recheck catches a resubmission with the same report; the options are used only once Core's contract declares them; and Core's refusal is shown with the board refreshed, never retried. The dialog names the report and submission (or view) it decides on; Studio records no decision itself through a Core that can't be told them; Copy reads Core's contract again; and a timeout or crash after the word is reported as an unknown outcome, not a refusal (#71).
- The QC workbench sends Core the QC report and submission its decision bar showed, so Core refuses a decision on a version resubmitted since, recording nothing (Core #336); Studio's recheck compares them too and stops such a decision before sending, a refusal reloads the version without resending, and a board showing another report for the version locks both decisions; a reload that shows another version state clears the typed confirmation, and a lost reply from Core is reported as such (the decision may have been recorded), not as a refusal. A version without a QC report allows no decision on the Reviews page either, as Core now refuses one on every path (#69).
- Model review around evidence, blockers and the human decision: one set of decision rules shows Core's eligibility and each specific blocker (open change comments, a decided or superseded version, a stale or disconnected board) in a persistent decision bar on the Reviews page and in the QC workbench; Studio reads the study and Core again before recording, or copying the terminal command, and records nothing if the target or its evidence (QC report, initialisation view) changed during confirmation; the workbench keeps study, model, version and QC counts in sight, keeps its view and zoom across reloads, asks AI and opens ResInsight on the version under review; review links go back to the task they came from; and the review pages fit a small window (#32).
- A Workflow Graph page: the study's tasks as a dependency graph drawn only from the dependencies Core recorded, with forks and joins, states in icon and words as well as colour (skipped and unknown states included, a waiting human review marked beside the state), missing dependencies and cycles shown explicitly, and edges routed around the tasks they skip, each in its own lane; selecting a task shows its prerequisites, its blockers by Core's rules, and links to its reviews and its exact recorded artifact; arrow keys, Enter, zoom, fit and an accessible task list, with links that open by keyboard here and in the overview; selection and viewport kept across refreshes, nothing kept across a study switch, and links off on a stale board (#29).
- A study overview above the workflow: progress as applicable tasks done, with the denominator explained (a skipped match and a complete study's untouched optional tasks left out) and the same count in the banner, tree and properties; human reviews, review comments, failed and blocked tasks and agent requests, each linking to its exact target; what can start next and why each waiting task waits; guidance for an empty workspace; and a stale state that keeps the last board but turns its links off (#31).
- ResInsight no longer exits at once when Studio runs with `QT_QPA_PLATFORM` set (`wayland`, `offscreen`): Studio leaves the variable out of Core's launch, so Core's default (`xcb`) applies (#64).
- After Codex's review of #45: Studio sends nothing to, and starts no session of, an AI client whose own config registers Core's reviewer server (`opm-reviewer` or `--profile reviewer`), naming the file; evidence is checked again after the confirmation question; the recheck also catches a changed task note, a resubmitted QC report and a stale-reference artifact; switching workspace clears the question; plot pins keep Core's values; two terminals of the client in the workspace are refused rather than guessed; the prompt names the config; and the preview reaches the client untrimmed (#59).
- After Codex's review of #44, a ResInsight launch is checked again more strictly: from the board, the run, deck or geo version must still be the one Core records; a run counts for a study only if the study records it or it is on the study's own deck and no other study records it (catalog too); a run folder or deck file resolving outside the workspace opens nothing; a Windows (WSL) launch gets a final status; and an exited, unreaped viewer process counts as exited (#58).
- After Codex's review of #55: a Core refusal that carries only `spoken_summary` shows it rather than raw JSON, the log keeps both of a failed command's output streams, and a `--config` path with an unknown `~user` is reported as not found rather than failing at startup (#57).
- AI client recovery and terminal launches, after Codex's review of #50 and #53: the Codex trust advice now names what works outside a git repository (`git init`, or a trust entry in `~/.codex/config.toml`); a terminal that fails to start is no longer reported as opened; a client on its sign-in screen never gets a prompt; the sign-in offer stays with its workspace and starts the client even in a session left with a shell; failure signs count only in the client's own last lines (#56).
- A workflow action, review comment or reply that Core refuses now shows Core's own message under a title for the action, not its raw JSON (which stays in the log); a missing config file says "ARSNT configuration not found" and how to choose one, not Python's `[Errno 2]` (#54).
- When an AI client isn't signed in (Claude Code's "Not logged in", Codex CLI's `401 Unauthorized`), the AI Console says so and offers **Open terminal to sign in**: it starts the client, with no prompt, in a terminal in the workspace folder, where you sign in yourself. Studio never handles credentials (#52).
- One set of instructions for Claude Code, Codex CLI and Antigravity CLI: `AGENTS.md` is finalized to match Core's workflow, with rules for issue ownership, handovers and independent review between clients, and `docs/handover/1.2.0-evidence.md` reconciles #1–#6 with their recorded evidence for the 1.2.0 release (#23).
- When Codex refuses an AI Console turn because it doesn't trust the workspace (not a git repository), Studio now says what to do: open Codex once in the workspace and answer its trust question, or make the workspace a git repository. Studio still never bypasses Codex's check (#49).
- Recorded the 1.2.0 check of the collaboration views against Core on SPE1 and SPE9: requests, feedback threads and pending reviews match Core after refresh and study switching, and inspecting them changes no record (#5).
- Recorded the 1.2.0 desktop startup check from a clean installation: PySide6 6.12.1 from PyPI, the suite passing with the installed package, and native Wayland startup on SPE1 and SPE9 with every config source (#1).
- Recorded the 1.2.0 check of the artifact catalog against Core on SPE1 and SPE9: run paths match, missing and stale artifacts show as such, and initial-state and static grids aren't catalogued, a known gap left for a later release (#3).
- Ask AI about Evidence: attach the selected task, review feedback, pinned QC finding or plot point, or artifact; choose Explain, Investigate (read-only) or Propose changes (not applied); preview the exact prompt, edit it, and send it to the selected client through either transport. Attachments that the board contradicts are marked stale and never sent, the study is read again before sending, and the client's sign-in is never assumed. The AI console also closes the client's stdin, so Claude Code no longer waits 3 s for input (#33).
- Open in ResInsight opens only the study's own run, initial state or geo static grid, by its ID: the actions name the record, Studio checks it again against the database just before the launch, and Core is never left to choose a run. Studio reports the process start apart from whether ResInsight is still running 5 seconds later (with its log if not), and each refusal comes with a recovery step (#30).
- Send to AI no longer answers an AI client's folder-trust dialog: before the paste and before Enter, Studio reads the reused terminal's screen and sends nothing while the client shows a dialog, saying to answer it in the terminal first. Before, Enter trusted the folder in Codex and Antigravity, and made Claude Code exit (#42).
- Send to AI no longer pastes into a tmux pane that isn't running the AI client: a pane is used only when it is alive, runs the client in the foreground and is in the workspace; it is checked again before the paste and before Enter, and addressed by its stable pane ID. A session whose client exited gets nothing and an explanation (before, the prompt ran as a shell command). Each send has its own tmux buffer, so simultaneous sends keep their own text (#40).
- Test Data Readiness against Core's real output for a study loaded from a deck-extract package (agugun/arsnt#329), a refused package and an incomplete inbox: every Core finding is shown under its modeler, including the package's provenance and partial coverage, with Core's readiness and nothing added (#4).
- Check ARSNT Core by its contract (`arsnt contract --json`: contract revision 1, schema 24, a current workspace database) instead of the 1.1.0 version string and `schema_by` metadata, which rejected every ARSNT 1.1.1 install; show Core's recovery message otherwise. Read the review workbench link and the ResInsight result from Core's `--json` output instead of its messages. Needs ARSNT 1.2.0 or later (agugun/arsnt#325) (#2).
- Align Studio version with ARSNT Core `1.2.0` (`1.2.0.dev0`); add ResInsight-style Project Tree layout (hiding duplicate tab bars), native PySide6 QC & Core-gated approval workbench, ResInsight launcher, per-item workflow actions, and unified **Send to AI** (`tmux` terminal reuse + top AI Client toolbar) for the three active ARSNT clients: Claude Code, Codex CLI, and Antigravity CLI (#21).
- Add offscreen desktop smoke tests and disable stale-board actions (#1).

- Introduce independent native PySide6 Studio development preview.
- Add read-only ARSNT study board, workspace and requests explorer, optional CLI inventory, and AI handover.
- Add synthetic backend regression tests and GitHub Actions test workflow.

GUI runtime, real ARSNT integration, compatibility and distribution are not yet verified.
