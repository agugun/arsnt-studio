# Studio #151 — M0D.7 vertical property profiles (G06), workbench side

Claude Code owns this issue, the seventh geology slice under #98 and #109 (rule Geo.PROP). Core's side is
agugun/arsnt#509, merged in agugun/arsnt#511. D1 (the per-layer table in the statistics panel) and D2 (the
"Profile through this column" cell action) as approved on the issue. The canvas drawing of Core's bands and zone
names is #152 (merged in #153); this issue doesn't touch `arsnt_studio/plot_canvas.py`, so the two merge in either
order.

Branch `feature/151-geo-profiles` from Studio `main` acc8406 (#148 merged). Core reference: agugun/arsnt `main`
c6c2335 (#511 merged). No Core change; Studio computes no depth, state, transition or count.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at c6c2335), plotly 7.2.0, numpy 2.5.5.

## What changed

- `arsnt_studio/workbench.py`:
  - **Controls** for the `profile` view, from Core's meta only:
    - "Property": `meta.keywords` (no geometry keywords);
    - "Through": "Well" where Core lists wells, and "Column (I, J)" with I and J bounded by `meta.grid`. These are
      the section's controls (M0D.1) without "Along"; a column is sent as Core's `column`;
    - "log10", sent as Core's `log`. Core ignores it for region keywords.
    - Core's echo of a well's profile (`well` with its `column`) is restored as that well.
  - **Profile table** in the statistics panel:
    - one row per layer: layer, top, base and thickness with Core's unit in the headers ("unit not given by Core"
      without one), state, pinched, value;
    - inactive and missing rows greyed; an inactive cell's value shows "—", even where Core has one, and a missing
      one "no value";
    - then Core's counts, depth basis, the layers outside each QC limit, and the transitions (Core's change, or its
      reason when it gives none);
    - an answer without `stats` says the Core predates #509.
  - **Row to cell:** clicking a layer row pins that cell (`{"cell": [i, j, k], "kw": kw}`), the same anchor as a
    click on its step, with the I and J sections offered. The pin shows Core's IJK only; the row shows the value.
  - **"Profile through this column":** a new cell action beside the section buttons, shown when a cell is pinned
    and Core offers `profile`. It opens the profile at the pinned cell's column with its keyword.
  - **Checked selection:** a column outside the revision's grid is named and dropped, as a well it lacks already
    was.
- `tools/record_geo_profiles_fixture.py` records three models through Core's `ReviewApp`, using #146's builder:
  - Core's synthetic imported grid (no wells, column 1, 1 through an inactive cell, SATNUM);
  - #146's flagged grid (an inactive pinched-out cell at the top of column 1, 1);
  - a built model (wells A–D).
  - Calls: meta, comments, the profiles Studio's controls send, each well's profile and its echo, and a click per
    model.
  - `tests/fixtures/geo-profiles.json.gz`: 29 calls from Core c6c2335, temporary paths replaced by `<workspace>`.
- `tests/test_geo_profiles.py`: 10 replay tests and 1 `real_core` test.

## Commands and observed counts

- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_profiles.py`: 10 passed, 1 skipped
  (`real_core`).
- Geo, workbench and canvas files (`tests/test_geo_*.py tests/test_workbench.py tests/test_plot_canvas_scales.py`):
  111 passed, 7 skipped.
- Live Core (Core checkout at c6c2335 and its venv's site-packages on `PYTHONPATH`, `JUPYTER_PATH` set to Core's venv
  `share/jupyter`): `-k live` over the seven geo test files: 7 passed (M0D.1–M0D.7).
- Regression, file by file with a 1500 s limit per file (`python -m pytest`, as CI runs it): 620 passed, 15
  skipped, 0 failed, no timeouts. #148's CI on its merge with `main` (#144 in) gave 610 passed, 14 skipped; the
  difference is the new file: 10 passed, 1 `real_core` skip. `test_review_decision.py` gave 66 passed (1200 s).

## Not verified

- How the bands and zone names look: #152's canvas (merged in #153, now merged into this branch) draws them, but
  this issue's tests only check that Core's shapes reach the canvas unchanged, not the pixels.
- An active cell without a value against live Core: no recorded column has one, so it's tested with Core's answer
  edited; Core tests it on its side.
- A deep column with many layers (the table scrolls; not measured).

## Core dependencies

- None open for this slice: #509 is merged.
- Out of scope: well-trajectory profiles across columns; cell values in Core's answer for a row pin (a row pin
  shows IJK only).

## Next step

Independent review by ChatGPT at the end of the release. Extend the live test to the drawn bands, now that #152 is in.
The remaining #98 items as the maintainer chooses: filters across views and the GT01/GT02 tables.
