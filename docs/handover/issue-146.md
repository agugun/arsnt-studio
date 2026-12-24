# Studio #146 — M0D.6 grid quality, geometry flags and geometry layer maps (G09), workbench side

Claude Code owns this issue, the sixth geology slice under #98 and #109 (rule Geo.GRID). Core's side is
agugun/arsnt#506, merged in agugun/arsnt#507. D1 (reuse #140's cell navigator for flags) and D2 (the flag table in
the statistics panel) as approved on the issue. The canvas drawing of the active map's two categories is #144's
(Antigravity CLI); this issue doesn't touch `arsnt_studio/plot_canvas.py`, so the two merge in either order.

Branch `feature/146-geo-grid-quality` from Studio `main` 9cb62b7 (#145 merged). Core reference: agugun/arsnt `main`
2e93dd9 (#507 merged). No Core change; Studio computes no geometry, statistic or flag.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 2e93dd9), plotly 7.2.0, numpy 2.5.5.

## What changed

- `arsnt_studio/workbench.py`:
  - **"Metric" box** for the `grid_quality` view, from Core's `meta.grid_quality` only: Core's metrics, with Core's
    labels and, where Core gives one, the unit in brackets. Core's default (`bulk_volume`) is selected first. A Core
    without `meta.grid_quality` gets no box.
  - **Grid quality panel** in the statistics panel:
    - the metric's label and unit, or "no unit (a ratio)" for an aspect ratio;
    - active, inactive and missing cells, or for a ratio "Active cells with no defined ratio" (Core's `undefined`);
    - min, max, mean, std, median, P10/P50/P90 and Core's percentile wording;
    - then "Geometry flags (Core)": each flag's label and count, Core's `information` flags (PINCH, MINPV) marked
      "(information)", and "no geometry flag" when no flag counts a cell.
    - An answer without `stats` says the Core predates #506.
  - **Flag cells (D1):** clicking a flag that lists cells puts them in #140's cell navigator. The navigator's label
    reads "Geometry flag (Core grid quality, not a QC finding): …", previous/next open each cell's layer map with
    the cell pinned and marked, and the pin's source names the geometry flag, not a QC finding. A flag without cells
    can't be selected.
  - **Geometry layer maps:** for `layer_map` only, the "Property" box lists Core's `meta.geometry_keywords` after the
    property keywords, behind a separator, as "DZ (thickness)", "Depth (cell centre)", "Bulk volume" and "Active
    cells". Sections and difference maps keep property keywords only. Core's figure is passed through unchanged.
  - **Checked selection:** a metric the revision doesn't offer, or a geometry keyword outside a layer map or on a
    Core without them, is named and dropped.
  - **Cell info:** Core's cell values are properties only, so a click on a geometry map doesn't say the geometry
    keyword is "not in this revision".
- `tools/record_geo_grid_quality_fixture.py` records three models through Core's `ReviewApp`:
  - Core's synthetic corner-point grid (`tests/grid_samples.py`) through Core's real grid import: no flag;
  - a 4×3×3 corner-point grid the recorder writes (vertical pillars, 50×40 m cells, 4/6/8 m layers) with an inverted
    active cell (2,1,2), a collapsed active cell (3,2,2), an inactive pinched-out cell (1,1,1) and a 0.5 m cell
    (4,3,3), imported with PINCH 1 and MINPV 500;
  - a model Core builds from its synthetic tops and logs.
  - Calls: meta, comments, every metric, every geometry map at layer 1 (flagged grid: layers 1 and 2), the flagged
    grid's PERMX map at every layer, and a click on its DZ map.
  - `tests/fixtures/geo-grid-quality.json.gz`: 47 calls from Core 2e93dd9, temporary paths replaced by
    `<workspace>`.
- `tests/test_geo_grid_quality.py`: 12 replay tests and 1 `real_core` test.

## Commands and observed counts

- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_grid_quality.py`: 12 passed, 1 skipped
  (`real_core`).
- Live Core (Core checkout at 2e93dd9 and its venv's site-packages on `PYTHONPATH`, `JUPYTER_PATH` set to Core's venv
  `share/jupyter`): `-k live` over `test_geo_grid_quality.py` and `test_geo_region_volumes.py`: 2 passed.
- Regression, file by file with a 1500 s limit per file (`python -m pytest`, as CI runs it): 590 passed, 14
  skipped, 0 failed, no timeouts. #145's run on `main` gave 578 passed, 13 skipped (`docs/handover/issue-143.md`);
  the difference is the new file: 12 passed, 1 `real_core` skip. `test_review_decision.py` gave 66 passed (950 s).
  A first pass with plain `pytest` failed to import `tests.` in `test_readable_failures.py` and gave 15 failures in
  `test_review_decision.py`; both files pass when run as CI runs them, and neither imports anything this issue
  changes beyond the workbench class.

## Not verified

- How the active map looks: until #144 merges, the canvas draws Core's two-category scale as a continuous one with
  three colour-bar values. The tests check that Core's figure (stepped scale, "inactive"/"active" ticks) reaches the
  canvas unchanged.
- A flag listing more than Core's 1,000 cells against live Core: the navigator's truncation note is #140's, tested
  there.
- A large grid's histogram and flag lists (not measured).

## Core dependencies

- None open for this slice: #506 is merged.
- Still open on Core's side, out of this issue's scope: skewness (#506 D2), and the cell values of geometry keywords
  in Core's click describe (properties only).

## Next step

Independent review by ChatGPT at the end of the release. After #144 merges, extend the live tests of #143 and #146 to
the drawn region and active-map colours. Then the remaining #98 items as the maintainer chooses: G06 vertical
profiles and filters across views.
