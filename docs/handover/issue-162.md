# Studio #162 — M0D.9 grid summary and cell property tables in the workbench

Claude Code owns this issue: GT01 and GT02 of #98 (roadmap #109), on the workbench side. Core's side is
agugun/arsnt#516, merged in agugun/arsnt#517. D1 (the tables in the view list, on a native table page), D2 (the
summary as Core's rows), D3 (the cell table, paged by Core) and D4 (row actions) are as approved on the issue.
No change to `arsnt_studio/plot_canvas.py`: tables aren't drawn on the canvas.

Branch `feature/162-geo-tables` from Studio `main` bd1ea88 (#159 merged). Core reference: agugun/arsnt `main`
db0d5d7 (#517 merged). No Core change. Studio computes no value, sorts nothing and fills in no missing value.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at db0d5d7).

## What changed

- `arsnt_studio/workbench.py`:
  - **Table page (D1):** a third page in the plot area's stack.
    - When Core answers `grid_summary` or `cells` with `figure: null`, the plot area switches to it.
    - Any other view, a refused view or a section mismatch switches back to the canvas.
    - The statistics panel stays hidden for the tables; the basis line says "Table view: rows as Core gives them
      (no plot)".
  - **Grid summary (D2):** Item, Value, Unit and Source, from Core's rows in Core's order. "not recorded" is in italics.
  - **Cell table (D3):**
    - **Columns:** I, J, K, Global index, Active index, Active, then Depth, Bulk volume and Pore volume with Core's
      units in the header ("unit not recorded" when Core gives none), then each keyword in Core's order.
    - **Header tooltips:** the global and active index give Core's definitions; each keyword gives its source from
      Core's `sources`.
    - **Missing and inactive:** a null is an empty cell with the tooltip "no value (Core)". An inactive row is
      greyed and reads "no (ACTNUM 0)", with its stored values shown. Without a geometry, the title says there's no
      depth or volume.
    - **Paging:** Previous and Next, and "Rows 61–70 of 90 (Core)". Rows per page is 1 to 1,000, Core's 200 by
      default, and is set from Core's echo.
    - **Go to cell:** I, J and K spin boxes bounded by `meta.grid`. Studio sends `cell`, Core answers with the page,
      and that row is selected but not pinned. Paging or a new page size leaves the cell.
    - **Filter:** the #157 filter group applies, because Core lists `cells` in `meta.filter.views`. A filter change
      goes back to the first page. Core's `stats.filter.text` is shown above the table, in bold when no active cell
      passes.
    - **No sorting or editing:** the table stays in Core's order.
  - **Row actions (D4):**
    - A click on a row pins its cell (`{'cell': [i, j, k]}`, figure `cells`) with Core's IJK and active state.
    - The cell actions offer the sections and the profile, as before.
    - A new "Layer map at this layer" button opens Core's layer map at the pinned cell's K. It shows for any pinned
      three-index cell, but not on the layer map itself.
  - **Restoring:**
    - A comment's view, or Core's echo, sets the page size, the offset and the cell gone to.
    - Opening the cell table afresh starts at its first page.
    - `_checked_selection` drops a cell outside the revision's layers, and an offset beyond its cell count, and
      says so. Neither is clamped.
- `tools/record_geo_tables_fixture.py` drives this workbench against Core's live `ReviewApp` in-process, using
  #157's recording client.
  - **Models:** Core's synthetic imported grid with MAPAXES (2 inactive cells, SATNUM), and #146's built model
    (zones).
  - **Fixture:** `tests/fixtures/geo-tables.json.gz` holds 18 calls from Core db0d5d7, with temporary paths replaced
    by `<workspace>`.
- `tests/test_geo_tables.py`: 11 replay tests and 1 `real_core` test.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_tables.py` gave 11 passed and 1 skipped
  (`real_core`).
- **Live Core:** with the Core checkout at db0d5d7 and its venv's site-packages on `PYTHONPATH`, and `JUPYTER_PATH`
  set to Core's venv `share/jupyter`, `-k live` over the geo test files gave 9 passed (M0D.1–M0D.9).
- **Regression,** file by file (`python -m pytest`, as CI runs it), every file but `test_review_decision.py`: 615 passed, 17 skipped, 0 failed. Without the new file (11 passed, 1 `real_core` skip), that's `main`'s 604 passed and 16 skipped from CI's 670 and 16, less `test_review_decision.py`'s 66. That file (about 20 minutes) is left to CI; this slice doesn't touch the decision panel.

## Not verified

- **Large grids:** a page of 1,000 rows on a wide model (many keywords) wasn't timed.
- **A changed file:** no recorded model has a keyword whose file changed since it was registered. Its tooltip text
  is tested only on a modified answer.
- **Revision switch:** a real switch between two versions of one model with different grids. It's tested through
  `_checked_selection` on a changed meta.

## Core dependencies

- None open for this slice: #516 is merged.
- Out of scope: exporting or copying rows; sorting or filtering by value; editing; tables for the res and well
  models.

## Next step

ChatGPT reviews independently at the end of the release. The remaining #98 work is for the maintainer to choose.
