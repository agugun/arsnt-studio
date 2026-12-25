# Studio #171 — M0D.10 Core's left-out cells on filtered layer maps, sections and profiles

Claude Code owns this issue: the workbench and canvas side of agugun/arsnt#520, merged in agugun/arsnt#521. D1 (the
colour bar), D2 (the hover), D3 (profile states), D4 (the clicked cell) and D5 (Core's filter line) are as approved
on the issue.

Branch `feature/171-geo-map-filters` from Studio `main` fa89a60 (#170 merged). Core reference: agugun/arsnt `main`
6713b77 (#521 merged). No Core change. Studio computes no count and filters no cell: M0D.8's filter group already
sends the filter on every view Core lists in `meta.filter.views`.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 6713b77).

## What changed

- `arsnt_studio/plot_canvas.py`:
  - **Colour bar (D1):**
    - A heatmap with `showscale: false` never sets the colour bar. Core's grey `filtered_out` trace is such a
      heatmap.
    - A heatmap with no cell drawn but a set `zmin` and `zmax` still does. That's Core's main trace on a layer the
      filter keeps nothing of, whose range Core keeps over the whole picture.
  - **Hover (D2):**
    - Over overlapping heatmaps, the topmost with a value at that cell is read.
    - A heatmap without a scale shows the fixed words of its hovertemplate instead of a Z value. For Core's trace
      that's "left out by the cell filter".
    - `_sample_heatmap_z` keeps its contract.
  - Drawing is unchanged. The overlay already drew, as opaque grey, since the canvas ignores alpha.
- `arsnt_studio/workbench.py`:
  - **Profiles (D3):**
    - The state "left out by the cell filter", with Core's value shown greyed.
    - The counts line adds "left out by the filter: n" when Core sends `counts.left_out`.
  - **Clicked cell (D4):** the cell line adds "outside the cell filter" when Core's `describe.cell.passes_filter`
    is false. A click on a left-out cell reaches Core with the main trace's role, as before, and Core returns the
    cell.
  - **Filter line (D5):**
    - On a layer map, section or profile with a filter, "Cell filter: …" from `stats.filter.text` (with Core's
      `not_filtered` note) sits above the canvas, in bold when Core says `empty`.
    - It's hidden on other views, on tables and on refused views.
- `tools/record_geo_map_filters_fixture.py` drives this workbench against Core's live `ReviewApp` in-process, on
  #162's imported grid (SATNUM, sections by layer index) and built model (zones, sections by depth).
  `tests/fixtures/geo-map-filters.json.gz` holds 28 calls from Core 6713b77, with temporary paths replaced by
  `<workspace>`.
- `tests/test_geo_map_filters.py`: 8 replay tests and 1 `real_core` test.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_map_filters.py` gave 8 passed and
  1 skipped (`real_core`).
- **Live Core:** with the Core checkout at 6713b77 and its venv's site-packages on `PYTHONPATH`, and `JUPYTER_PATH`
  set to Core's venv `share/jupyter`, `-k live` over the geo test files gave 10 passed (M0D.1–M0D.10).
- **Geo, workbench and canvas files:** 147 passed, 10 skipped.
- **Regression,** file by file (`python -m pytest`, as CI runs it), every file but `test_review_decision.py`: 649 passed, 18 skipped, 0 failed. That includes the new file's 8 passed and 1 `real_core` skip. `test_review_decision.py` (about 20 minutes) is left to CI; this slice doesn't touch the decision panel.

## Not verified

- **Look:** the grey on a dark theme (not measured).
- **Translucent heatmaps:** the canvas draws heatmap cells opaque, so Core's alpha of 0.55 is ignored (out of scope).

## Core dependencies

- None open for this slice: #520 is merged.

## Next step

ChatGPT reviews independently at the end of the release.
