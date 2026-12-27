# Studio #208 — M0D.15 an imported grid's layer map in map coordinates (G01)

Claude Code owns this issue: the workbench side of agugun/arsnt#540, merged in agugun/arsnt#541. D1 (the axes
choice), D2 (drawing Core's mesh flat), D3 (axes and scale), D4 (clicks), D5 (the basis line), D6 (finding markers)
and D7 (no new rule) are as approved on the issue.

Branch `feature/208-geo-map-layer-map` from Studio `main` 32dd703. Core reference: agugun/arsnt `main` a09c35d
(#541 merged). No Core change. Studio computes no geometry: it draws Core's triangles as served and asks Core which
cell a click is in.

Environment: Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

`arsnt_studio/plot_canvas.py`:
- **D2, a flat mesh:** `mesh3d` and `scatter3d` traces go into one subplot keyed `scene`.
  - A `mesh3d` is drawn as filled triangles in x, y, ignoring z (`_draw_mesh`, `_mesh_triangles`). Each triangle is
    coloured from its `intensity` through Core's colorscale, `cmin` and `cmax`. A trace with `color` (Core's grey
    left-out cells) is drawn in that colour. Triangles are filled without antialiasing, so shared edges leave no seam.
  - The colour bar comes from the first `mesh3d` with a scale, as for heatmaps (ticks included).
  - A `scatter3d` goes down the scatter path in x, y, so faults and pins work as in #202.
- **What it accepts:** 3D traces are drawn only as Core's top-down map: all traces `mesh3d`/`scatter3d`, an
  orthographic camera with eye (0, 0, z > 0). Anything else (another camera, a `surface`, 3D mixed with 2D) shows
  "ARSNT Core sent a 3D view Studio does not draw: not drawn." Nothing is projected (`_unsupported_3d`).
- **D3:** axis titles and settings come from `layout.scene.xaxis`/`yaxis`. With `aspectmode: "data"` the plot area is
  shrunk and centred so one data unit is as long on x as on y, recomputed on every paint (resize, zoom, pan).
- **D4:** `mesh3d` traces are left out of the nearest-point search. A click inside a mesh triangle emits that trace's
  role (`layer` or `filtered_out`, the top-most mesh holding the point) with the clicked data x, y.

`arsnt_studio/workbench.py`:
- **D1:** an "Axes" combo (Cell indices / Map coordinates) on layer maps, only when `meta.layer_map_axes` holds
  `"map"`. `axes: "index"` isn't sent (Core's default); `"map"` is kept across layer and keyword changes. A carried
  `axes: "map"` on a revision without the choice is dropped with "map coordinates are not available in this revision".
- **D5:** where Core serves `axes: "map"`, the basis line reads "Map coordinates (each cell's top face) · horizontal:
  x (m) · vertical: y (m)" from the scene's axis titles; tooltip "Core: axes map; length unit m" (or "not recorded by
  Core"). The faults line is #202's.
- **D6:** `_overlay_points` marks no finding cells on a map in map coordinates and says "cells are marked on layer
  maps on cell indices".

Other files:
- `tools/record_geo_map_layer_fixture.py`: the workbench drives Core's ReviewApp in-process on Core's synthetic
  imported grid and a built model. It records map layer maps of PORO layers 1 and 3 and SATNUM layer 1, PORO layer 1
  filtered on SATNUM 2, the index map, and clicks at the centres of cell (4, 2, 1) and of left-out cell (1, 1, 1).
- `tests/fixtures/geo-map-layer.json.gz`: 14 calls from Core a09c35d, with paths replaced by `<workspace>`.
- `tests/test_geo_map_layer.py`: 9 replay and canvas tests, and 1 `real_core` test.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_map_layer.py` gave 9 passed, 1 skipped.
- **Live Core:** `-k live`, Core a09c35d on `PYTHONPATH`: 1 passed each in `test_geo_map_layer.py`,
  `test_geo_depth_sections.py` and `test_geo_sections.py`.
- **Regression:** see the PR.

## Not verified

- **Large grids:** the mesh is drawn triangle by triangle with QPainter, and the click test walks every triangle; not
  timed on large grids.
- **Pins on the map:** Core draws pins as a `scatter3d`; they're drawn as markers but not checked by a test.

## Next step

ChatGPT reviews independently at the end of the release.
