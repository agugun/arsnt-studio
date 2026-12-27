# Studio #202 — M0D.14 imported grids' sections by depth, and faults on layer maps and sections (G01/G02)

Claude Code owns this issue: the workbench side of agugun/arsnt#535, merged in agugun/arsnt#537. D1 (uneven heatmap
columns), D2 (clicks), D3 (Core's basis), D4 (the faults line) and D5 (no new rule) are as approved on the issue.

Branch `feature/202-geo-sections-faults` from Studio `main` 29c1272. Core reference: agugun/arsnt `main` 90a3d2c
(#537 merged). No Core change. Studio detects, judges and recolours nothing: it draws Core's figure and shows Core's
served stats.

Environment: Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`. Core's
venv: arsnt 1.2.1 (editable at 90a3d2c).

## What changed

`arsnt_studio/plot_canvas.py`:
- **D1, uneven columns:** a heatmap whose x (or y) centres aren't evenly spaced has each column (row) drawn between
  the midpoints of its neighbours, as plotly places them (`_cell_edges`). Evenly spaced heatmaps (`_evenly_spaced`,
  to a part in a million), which is every view before agugun/arsnt#535, are drawn as before, as one image.
- **D2, clicks:**
  - **Layer lines:** the nearest-point search ignores `role: skip` traces, so a click on a depth section reaches
    the section's cell, not a layer line.
  - **Faults:** `role: faults` traces are picked by their line, within 5 px anywhere along a segment
    (`_nearest_fault_line`), with that segment's hover text. They aren't picked by their end points, so a click
    beside a fault still reaches the cell below. Neither `skip` nor `faults` is used as the fallback role.

`arsnt_studio/workbench.py`:
- **D2:** a `faults` click shows "Fault: <Core's hover text> (nothing pinned)". It pins nothing and doesn't call
  Core, since Core gives a fault no anchor.
- **D3, basis:** where Core serves `basis` "by depth from the cell geometry", the basis line reads "By depth from
  the cell geometry · horizontal: … · vertical: …", from Core's axis titles. Its tooltip gives Core's basis and
  `length_unit`, or "not recorded by Core".
  - "Layers by index: no depths in this model" now appears only where Core says "by layer index (no cell
    geometry)", or where an earlier Core sends no basis for a database-only model (today's wording).
  - Built models are unchanged.
- **D4, faults line:** under a layer map or section, "Faults drawn: F1 (2 records)" from Core's `faults`. An empty
  list reads "No FAULTS on this layer" or "No FAULTS cross this section". There's no line where Core sends no list.

Other files:
- `tools/record_geo_depth_sections_fixture.py`: the workbench drives Core's ReviewApp in-process on Core's
  synthetic imported grid (`tests/grid_samples.py`) and a built model. It records layer maps 1 and 3, sections
  along x (cell 1, 2) and y (cell 1, 1), and a click on cell (4, 2, 1).
- `tests/fixtures/geo-depth-sections.json.gz`: 12 calls from Core 90a3d2c, with paths replaced by `<workspace>`.
- `tests/test_geo_depth_sections.py`: 9 replay and canvas tests, and 1 `real_core` test. (`tests/test_geo_sections.py`
  is M0D.1's, so the new file has its own name.)

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_depth_sections.py` gave 9 passed and 1
  skipped (`real_core`).
- **Against `main`'s canvas** (this branch's workbench): 4 failed. These are the D1/D2 tests: layer-line click,
  fault click, cell edges, uneven columns. That shows the tests cover the change.
- **Live Core:** `-k live` over the geo test files, with Core 90a3d2c on `PYTHONPATH`, gave 14 passed (M0D.1–M0D.14).
  - `-k live` over the whole `tests/` stops at collection: `tests/test_readable_failures.py` (on `main`) imports
    `tests.test_gui`, which clashes with Core's own `tests` package on that `PYTHONPATH`. That's not this branch's.
- **Regression:** see the PR.

## Observed

- **Paint before reading positions:** the canvas builds its subplots when it paints, so tests that turn data into
  pixels paint first (`canvas.grab()`).

## Not verified

- **An earlier Core:** the test removes `basis`, `length_unit` and `faults` from Core's answer rather than recording
  an earlier Core.
- **Large sections:** an uneven heatmap is drawn cell by cell (240 depth bins × columns), and wasn't timed on large
  grids.

## Next step

ChatGPT reviews independently at the end of the release.
