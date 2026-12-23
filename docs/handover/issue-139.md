# Studio #139 — M0D.3 locate a geo QC finding's cells in the spatial viewer

Claude Code owns this slice, the third geology slice under #98 and #109, after M0D.1 (#133) and M0D.2 (#135). Branch
`feature/139-geo-finding-cells` from Studio `main` c8953cf. Core reference: agugun/arsnt `main` 12a3de6 (1.2.1 plus
#496 and #497). There's no Core change: Core #497 (merged in agugun/arsnt#499) added `affects` to geo QC findings,
and the existing review API serves it unchanged in `/api/meta`.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 12a3de6), plotly 7.2.0, numpy 2.5.5.

## What changed

- `arsnt_studio/workbench.py`:
  - **What a finding is about:** selecting a finding shows a line under the findings table, taken only from Core's
    `affects`: "About: 1 cell", "1,200 cells (first 1,000 listed)", "layer 2", "wells W1, W2", "zone TopRes".
    - A warn or fail without the record says "Cells not recorded in this QC report (run QC again to record them)".
    - A pass or n/a without it says nothing. Studio never says "no cells" for a missing record.
  - **Cells of the finding:** a list of the cells (Core's order), then layers, then wells the model has, with
    Previous, Next and Clear.
    - A cell opens the layer map at its K, keeping the property shown, pins `{"cell": [i, j, k], "kw": …}` and
      offers M0D.1's I/J section buttons. The pin carries IJK only: values come from a click on the cell, as before.
    - A layer opens the layer map at that layer, with nothing new pinned.
    - A well opens the section through it.
    - A zone is named only: Core's layer map takes no zone, and Studio doesn't map zones to layers.
  - **Markers:** the finding's listed cells are marked over Core's figure (a red marker per cell).
    - On a layer map: the cells of the layer shown, at the `layer` heatmap's own `x[i-1]`, `y[j-1]`, which are Core's
      cell centres on both grid-index and physical axes.
    - On a by-layer section through a cell (`y` = 1…nz): the cells of that row (along I) or column (along J), at
      `x[…]` and `y = k`.
    - Where Core's trace has no position per cell, or the view isn't a layer map or such a section, nothing is marked,
      and the line says so ("cells are marked on layer maps and by-layer sections").
    - The marker trace has no `role`, so a click there still reaches Core's own trace, and it's never sent to Core
      (comments carry the same anchor and view as before).
  - The figure is decoded once (`decode_figure`) and kept as Core sent it; the overlay is redrawn on top when the
    finding changes. A figure Studio can't read is still handed to the canvas, which says so.
  - Core's reload after posting a comment keeps the selected finding, as that report records it. Opening another
    revision starts without one (`_reset_session_view`).
- `tools/record_geo_finding_fixture.py` writes a synthetic 3×2×2 GRDECL (100 m cells, 10 m layers from 2000 m) and
  imports it twice with Core's real `geo.grid_import.import_geo_model`, so Core's import QC notebook writes the
  findings. v2's `affects` is taken out afterwards, as a report from before #497. It records Core's answers for every
  layer map and section through each cell, for every property, on both revisions, plus one PORO layer map of a model
  Core builds from Core's own synthetic tops and logs (physical axes). Temporary paths are replaced by `<workspace>`.
  `tests/fixtures/geo-findings-3x2x2.json.gz`: 116 calls from Core 12a3de6. v1's findings:
  - `properties: Porosity within 0-0.4`, warn, cells [[2, 1, 1]];
  - `properties: Permeability up to 20,000 mD`, warn, cells [[3, 1, 1]];
  - `properties: kv/kh at most 1`, warn, cells [[1, 2, 1]];
  - `volumes: Every layer has active cells`, warn, layers [2];
  - 9 pass and 3 n/a, with no `affects`.
- `tests/test_geo_finding_cells.py`: 10 replay tests and 1 `real_core` test.

## Commands and observed counts

- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_finding_cells.py`: 10 passed, 1 skipped
  (`real_core`).
- Live Core: with Core's checkout and its venv's site-packages on `PYTHONPATH`, and `JUPYTER_PATH` set to Core's venv
  `share/jupyter` (the import's QC notebook needs nbconvert's templates), `-k live` over the three geo test files:
  3 passed (M0D.1's, M0D.2's and M0D.3's).
- Regression, file by file with a 1500 s limit per file: 557 passed, 11 skipped, 0 failed, no timeouts. The
  baseline is M0D.2's recorded run on the same code as `main` c8953cf (547 passed, 10 skipped,
  `docs/handover/issue-135.md`; not re-run). The difference is the new file: 10 passed, 1 `real_core` skip.
  `test_review_decision.py` gave 66 passed (986 s). The skips are the same as on `main`: 6 in `test_package_readiness`
  and 2 in `test_spe1_integration`, which need a workspace, plus the three `real_core` tests.

## Not verified

- A real imported field grid, or a finding with more than 1,000 cells, against live Core: the truncated record is
  tested on its summary line only.
- Wells and zones in a live record: the imported fixture has no wells, and zones come only from a built model's
  pinched-zone check. A well target is offered only when the model lists that well.
- Markers on a depth section: Core's sections through an imported grid are by layer; the code marks nothing when the
  trace's `y` isn't 1…nz, tested with a constructed figure.
- The rendered look of the markers (offscreen tests check the trace, not pixels).

## Core dependencies

None new. Still open from M0D.1: full-array figures, no units in `describe`, synchronous calls. Cells beyond the
1,000 listed need the bounded geo dataset contract (#438).

## Next step

Independent review. Then G04/G05 statistics views, or finding acknowledgment (#439), as the maintainer chooses.
