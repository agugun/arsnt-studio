# Handover — Issue #281 (M3 Studio views, part 2: table coverage and well connections)

Refs: #99 (M3), #277, agugun/arsnt#638, agugun/arsnt#642. Owner: Claude Code.

## Summary
- **Reader (`arsnt_studio/init_data.py`):**
  - `table_coverage` and `completions` are optional. Absent means an older Core, accepted.
  - When present, each must be an object with `status`; when `available`, its shape is checked (`VIEW_BLOCKS`).
- **Projections (same module):** `coverage_rows`, `coverage_notes`, `coverage_choices`, `coverage_figure`,
  `connection_rows` (all, or only flagged), `well_rows`, `repeated_cell_rows`, `unexpanded_records`,
  `flag_counts_text`, and two CSV exports.
- **View (`arsnt_studio/init_view.py`):**
  - Plot tab `Table Coverage`: a table and column selector, Core's notes, and the range chart.
  - Table tabs:
    - `Table Coverage`: one row per array, table and region value.
    - `Well Connections`: the flag counts and units, the wells, the connections with a flag filter, the cells
      connected twice and the records Core didn't expand.
  - Two export buttons.

## Decisions as built
- Nothing computed or judged in Studio (D1). Values, statuses and reasons are shown as Core writes them.
- **Not evaluated:** an array, table or value Core didn't evaluate reads "not tested", with Core's reason (D2).
- **Notes above the chart:**
  - end-point scaling: on, off or "cannot be told", with the arrays in the INIT;
  - a region array missing from the INIT, with Core's note;
  - the tables with no range (`pvtw`).
- **Range chart:** one row per evaluated region value, two horizontal bars each: the table's range (grey) and the
  cells' range (blue).
  - The colour names the range, not a verdict.
  - The x unit is Core's `units.pressure` for pressure columns, and none otherwise (saturations, Rs, Rv).
- **No emphasis (D4, maintainer's decision):** no colour or bold in either table; the counts and the filter carry it.
  A test checks every cell.
- **Connections:** the factor and depths are in the units Core names, shown in the flags line. A connection only in
  COMPDAT shows dashes where Core gives null.

## Tests
- `tests/test_init_qc_coverage_connections.py` (19 tests):
  - reader acceptance and ten refusals;
  - coverage rows and notes;
  - the range chart;
  - connection rows, wells, repeats and records;
  - both exports;
  - the view, with no colour or bold anywhere;
  - an older Core and blocks Core couldn't make;
  - end-point scaling on.
- Payloads are synthetic, in the shapes Core's `arsnt/deck/init_view.py` writes on `main`.

## Not done
- No contract fixture or `docs/COMPATIBILITY.md` change: M5 keeps those in sync.
- Linking a connection to the spatial viewer: out of scope (#281).
- The user guide section: planned, with the release's docs review.
