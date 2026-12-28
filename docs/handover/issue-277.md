# Handover — Issue #277 (M3 Studio views: initialization blocks and view currency)

Refs: #99 (M3), agugun/arsnt#608, agugun/arsnt#609, agugun/arsnt#618, agugun/arsnt#622. Owner: Claude Code.

## Summary
- **Reader (`arsnt_studio/init_data.py`):**
  - `independent_fip`, `depth_profiles` and `region_references` are optional. Absent means an older Core, accepted.
  - When present, each must be an object with `status`; when `available`, its shape is checked (`VIEW_BLOCKS`).
  - `init_view.current`, `init_view.not_current_reason` and `acceptance_gate.view_current` must be bool/text or null.
- **Projections (same module):** `independent_fip_rows`/`_figure`, `depth_profile_regions`/`_figure`/`_note`/`_rows`,
  `region_reference_rows`/`_kinds`, `unused_tables`, `block_state`, `rel_delta_text`, and three CSV exports.
- **View (`arsnt_studio/init_view.py`):**
  - Plot tabs: `Fluid in Place: Cells vs Flow` (Core's basis line above the chart) and `Depth Profiles` (EQLNUM
    selector).
  - Table tabs: `FIP: Cells vs Flow`, `Depth Profile Bins`, `Region References` (with the unused tables below).
  - `currency_label` banner and `VIEW NOT CURRENT` notice prefix when `init_view.current` is false; two gate rows.
  - Three export buttons.

## Decisions as built
- Nothing computed or judged in Studio (D1). Statuses, reasons and `missing` are shown as Core writes them.
- **Cells vs Flow:** one panel per unit, so no axis mixes units. Region rows have no unit in Core's payload; they show
  the field row's unit for the same component (Flow reports a component's field and region vectors in one unit).
- **Depth profiles:** each bin plotted at its middle depth. The canvas draws no fill between traces, so the min–max
  range is drawn as dotted min and max lines in the quantity's colour, not a band. Depth axis reversed.
- **Region references:** a column per table kind Core checked (✓ / ✗ / blank where not checked for that array); fail
  status and missing kinds in bold red. A not-evaluated array reads "not tested".

## Tests
- `tests/test_init_qc_views.py`: reader acceptance and refusals, rows and figures, exports, the view with all blocks,
  not current, an older Core, blocks Core couldn't make, and the canvas drawing each figure (bars as bars).
- `tests/test_init_qc.py`: the gate table count, 11 → 13.
- Full suite locally: 1157 passed, 27 skipped.

## Not done
- No contract fixture or `docs/COMPATIBILITY.md` change: M5 keeps those in sync, and the #622 fields sit inside
  existing objects.
- The user guide section: planned, with the release's docs review.
