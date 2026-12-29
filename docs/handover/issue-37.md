# #37: two-way selection between Studio and ResInsight

Client: Claude Code, the suggested implementer. The independent review is Codex's. This is a feasibility check: no
Studio source changes, and ResInsight and Core are unmodified. It supersedes the two earlier comments on the issue,
which could not run ResInsight and read the API only from source (kept on the issue, labelled as such).

## What was tested

- **Host:** Ubuntu 26.04.1, x86_64, a GNOME Wayland desktop; ResInsight ran under XWayland (`xcb`), with
  OpenGL 4.6 on Mesa 26.2.4, AMD Radeon 680M.
- **ResInsight:** 2026.11.2-dev.01, SHA `23d4413`. This is a local build, not an official release.
- **rips:** 2026.11.2.1, the copy bundled with that build (`<ResInsight>/bin/Python`). It ran on Python 3.14.6
  with grpcio 1.86.1 and protobuf 7.37.1.
- **Revisions:** Studio `e512549` (`main`), Core `f225322` (`main`, 1.2.1 plus 298 commits). Neither was run;
  Studio's existing launch (#30) stays the path that opens a case.
- **Case:** disposable copies of opm-tests' `SPE1CASE1` (10 × 10 × 3, 300 active cells, one grid, 121 report
  steps). ResInsight was started on a copy directly, as `ResInsight --server 0 --portnumberfile port.txt --case
  <copy>/SPE1CASE1.EGRID`.
- **Script:** [`issue-37/probe.py`](issue-37/probe.py) reproduces each check (its docstring gives the steps). The
  selection was made by hand: one click on the injector cell, bottom left in the top view.

## Capability matrix (measured)

| Direction | Operation | Call | Result |
| --- | --- | --- | --- |
| Studio → ResInsight | Time step | `View.set_time_step(time_step)` | **Works.** 0-based, into `Case.time_steps()`; index *n* is report step *n* (index 120 is the last of SPE1's 121 restart arrays). There's no getter: the window and a snapshot confirmed it. |
| Studio → ResInsight | Property shown | `View.apply_cell_result('DYNAMIC_NATIVE', 'SGAS')` | **Works**, and `View.cell_result()` reads it back. |
| Studio → ResInsight | Layer, row or column | `DataFilterCollection.add_combined_filter().add_range_filter(...)` | **Not in the view.** In this build, range filters can only be added as case-level data filters, and a view keeps all 300 cells visible. A view's own `CellFilterCollection` is readable but has no method to add a filter. The data filter's mask (`Case.filtered_cells`) shows `start_k` is **1-based** (`3` gives cells 200–299, the bottom layer; `4` gives none; `0` is treated as 1). |
| Studio → ResInsight | Selecting a cell | none | **Unsupported.** No call sets ResInsight's selection. |
| ResInsight → Studio | Selected cells | `Case.selected_cells()` | **Works, by polling.** There's no notification. The injector cell came back as `grid_index 0, ijk (0, 0, 0)`: **0-based**, where Studio and Core's I, J, K are 1-based. `selected_cell_property` gave SGAS 0.54965 at step 120 and PORO 0.3, the same as cell 0 in the UNRST and INIT read with `opm.io` (and the legend's maximum). |
| ResInsight → Studio | Selected cases | `Project.selected_cases()` | Raises `RipsError: No cases selected` when none is selected (a click on a cell selects none). Not a usable signal. |

## Edge cases (measured)

- **No echo from driving the view:** setting the step and the property left the selection as it was. A poll still
  returns the same selection every time, so Studio must react only to a change.
- **Same name, two cases:** two copies loaded side by side are both `SPE1CASE1`, ids 0 and 1, so the name doesn't
  identify the case. `Case.file_path` does.
- **Stale case:** after the project closes, the old handle raises `RipsError: Eclipse Case not found`. A case loaded
  afterwards **gets the same id (0)**, and the old handle then polls it with no error: it silently returns the new
  case's (empty) selection. Studio must compare `file_path` with the case it opened on every poll.
- **Disconnect:** closing ResInsight during polling every 0.5 s raised `RipsError` (connection refused, "lost the
  connection to ResInsight") on the first poll after it closed. It needs catching, not a timeout.
- **Local grids:** `grid_index` ≠ 0 was **not tested**; SPE1 has no LGR.
- **Platforms:** only the one above. Windows (WSL launch) and an official release build were **not tested**.

![The view driven from rips: step 120/120 (29 Dec 2024), SGAS, 300 cells visible](issue-37/driven-view-sgas-step120.png)

## What this means

- **A true two-way selection isn't possible** with this API: Studio can't select a cell in ResInsight.
- **What is possible:**
  - Studio → ResInsight: show the same report step and property.
  - ResInsight → Studio: read the cell clicked in ResInsight by polling.
- **Studio can't show a layer in ResInsight's view.** The range filter only works at case level, so it doesn't
  change what the view shows.
- #30's one-way launch stays the fallback, unchanged.

## Proposed follow-up scope (not started; for the maintainer to decide)

1. **Follow ResInsight's selection** in Studio's Restart State view, opt in. Studio starts ResInsight with
   `--server` through Core, so the launch would be a Core change, in agugun/arsnt. Studio polls `selected_cells()`
   about every 0.5 s and acts only on a change.
   - Add 1 to each of i, j and k.
   - Refuse a cell when the case's `file_path` isn't the run Studio opened.
   - Refuse `grid_index` ≠ 0 until local grids are tested.
   - Stop following on `RipsError`.
2. **Follow Studio's step and property** in ResInsight: `set_time_step` and `apply_cell_result`, with Studio's report
   step as the index.
3. **Not proposed:** selecting a cell and filtering a layer in ResInsight's view. The API offers neither, and
   ResInsight isn't modified (it could be asked upstream).
4. **Before either ships:** an official ResInsight release, a case with local grids, and a Windows check.
