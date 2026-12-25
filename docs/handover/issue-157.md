# Studio #157 — M0D.8 cell filter controls in the workbench

Claude Code owns this issue: the filters of #98 (roadmap #109), workbench side. Core's side is agugun/arsnt#514,
merged in agugun/arsnt#515. D1 (one filter shared across the statistics views), D2 (controls from Core's
`meta.filter`) and D3 (Core's line first in the statistics panel) as approved on the issue. No change to
`arsnt_studio/plot_canvas.py`: Core writes the filter line into the figure title itself.

Branch `feature/157-geo-filters` from Studio `main` 77c1aef (#156 merged). Core reference: agugun/arsnt `main`
1df8cc2 (#515 merged). No Core change; Studio filters no cell and computes no count.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 1df8cc2), plotly 7.2.0, numpy 2.5.5.

## What changed

- `arsnt_studio/workbench.py`:
  - **"Cell filter" row** under the view controls, built from Core's `meta.filter` when a session loads:
    - "Layers": a checkbox, then first and last spin boxes bounded by `meta.filter.layers`. Last can't go below
      first, which Core refuses;
    - "Zone": "any" plus Core's zones, hidden where Core lists none;
    - "Region": "any" plus Core's region keywords, then a checkable list of that keyword's IDs, hidden where Core
      lists none. A keyword with no ID checked sends no region, and the row says so;
    - "Clear filter".
  - **One filter across views (D1):**
    - it's sent (`spec.filter`, only the fields set) on each view in `meta.filter.views`, and kept while switching
      views;
    - on any other view the row is greyed with "The filter doesn't apply to this view", and nothing is sent;
    - any change fetches the view again.
  - **Statistics panel (D3):**
    - Core's `stats.filter.text` is the first row, spanning the table's columns whatever the view;
    - it's bold when Core says no active cell passes;
    - Core's `not_filtered` note is a row of its own.
  - **Restoring:**
    - a comment's view or Core's echo sets the filter from the spec. A filter view saved without one clears it; a view
      that takes none leaves it as it is;
    - `_checked_selection` keeps what a revision has and names what it drops, field by field: layers outside its
      grid, a zone it lacks, a region keyword it lacks, IDs it lacks;
    - on a revision switch the filter is carried even from a view that takes none, with the same check, its note added
      after the view's own.
  - **Older Core:** without `meta.filter`, the row is hidden and no filter is sent.
- `tools/record_geo_filters_fixture.py` drives this workbench against Core's live `ReviewApp` in-process: the
  workbench's client calls `ReviewApp.handle` and each call is recorded. Every spec in the fixture is one Studio sends.
  - Models are #146's imported grid (SATNUM 1 and 2, no zones) and built model (zones TopRes and MidRes, wells, no
    region keyword).
  - `tests/fixtures/geo-filters.json.gz`: 34 calls from Core 1df8cc2, temporary paths replaced by `<workspace>`.
- `tests/test_geo_filters.py`: 8 replay tests and 1 `real_core` test.

## Commands and observed counts

- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_filters.py`: 8 passed, 1 skipped
  (`real_core`).
- Geo, workbench and canvas files (`tests/test_geo_*.py tests/test_workbench.py tests/test_plot_canvas*.py`):
  128 passed, 8 skipped.
- Live Core (Core checkout at 1df8cc2 and its venv's site-packages on `PYTHONPATH`, `JUPYTER_PATH` set to Core's venv
  `share/jupyter`): `-k live` over the geo test files: 8 passed (M0D.1–M0D.8).
- Regression, file by file with a 1500 s limit per file (`python -m pytest`, as CI runs it): 637 passed, 16
  skipped, 0 failed, no timeouts. Without the new file (8 passed, 1 `real_core` skip), that's `main`'s 629 passed and
  15 skipped. `test_review_decision.py` gave 66 passed (1148 s).

## Not verified

- Volumes against a base version with a filter: neither recorded model has a second version. Core applies the same
  filter to both and refuses one the base can't take (Core's tests); Studio shows a refusal as for any view.
- A grid with many region IDs: the ID list scrolls sideways (not measured).
- How the row looks beside the narrowest window.

## Core dependencies

- None open for this slice: #514 is merged.
- Out of scope: filters on maps, sections and profiles (a follow-up Core issue first); value filters; filtering log
  samples.

## Next step

Independent review by ChatGPT at the end of the release. The remaining #98 item, the GT01/GT02 tables, as the
maintainer chooses.
