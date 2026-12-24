# Studio #143 — M0D.5 volumes by layer, zone and region with Core's numbers (G07/G08), workbench side

Claude Code owns this issue, the fifth geology slice under #98 and #109. Its scope was narrowed on the issue so two
clients can develop in parallel: the canvas side (list colour scales, colour-bar ticks, axis tick labels in
`arsnt_studio/plot_canvas.py`) is #144, owned by Antigravity CLI. ChatGPT reviews both. The interface between them is
Core's figure JSON, merged in agugun/arsnt#504 (agugun/arsnt#505), so neither waits for the other.

Branch `feature/143-geo-region-volumes` from Studio `main` 7263cdd. Core reference: agugun/arsnt `main` 067d24f
(#504 merged). No Core change; Studio computes no volume, group or colour.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 067d24f), plotly 7.2.0, numpy 2.5.5.

## What changed

- `arsnt_studio/workbench.py`:
  - **Controls** for the `volumes` view, from Core's `meta.volumes` only:
    - "Group by" lists the groupings Core lists (layer, zone, a region keyword);
    - "Compare with" offers "None" or the model's other versions from Core's `meta.versions`, sent as
      `base_version_id`. "None" sends no comparison.
    - A Core without `meta.volumes` gets no volume controls.
  - **Volume table** in M0D.4's statistics panel:
    - one row per group: active cells, bulk, net rock and pore volume, missing PORO and NTG counts, and mean PORO and
      NTG by cell;
    - Core's units in the column headers, and a bold total row from Core's `totals` (not summed by Studio);
    - inactive cells and cells without a geometry, Core's convention text and Core's notes.
    - With a comparison: three rows per group (this version, base v*n*, difference). A group Core marks as in one
      version only shows "not in this version", "not in the base version" or "not in both versions".
    - A missing key or unit reads "not given by Core"; an answer without `stats` says the Core predates #504. A count
      Core doesn't give at all (no NTG: no missing-NTG count) shows "—".
    - Values are formatted only (thousands separators, 6 significant digits below a million, whole numbers above).
  - **Checked selection:** a grouping or comparison version the revision doesn't offer is named and dropped.
  - **Bar click:** Core's locate anchors a layer or zone, pinned as any anchor. A region bar, which Core gives no
    anchor, pins nothing, with a notice.
- `tools/record_geo_region_volumes_fixture.py` records two models through Core's `ReviewApp`:
  - Core's synthetic corner-point grid (`tests/grid_samples.py`: 6×5×3, rotated, faulted, 2 inactive cells, two
    SATNUM regions, no NTG) through Core's real grid import, twice (versions 1 and 2);
  - a model Core builds from its synthetic tops and logs.
  - Calls: meta, comments, volumes by every grouping, version 2 compared with version 1, the SATNUM layer map and
    section, and two bar clicks.
  - `tests/fixtures/geo-region-volumes.json.gz`: 18 calls from Core 067d24f, temporary paths replaced by
    `<workspace>`.
- `tests/test_geo_region_volumes.py`: 10 replay tests and 1 `real_core` test.

## Commands and observed counts

- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_region_volumes.py`: 10 passed, 1 skipped
  (`real_core`).
- Geo and workbench replay files (`tests/test_geo_*.py tests/test_workbench.py`): 69 passed, 5 skipped.
- Live Core (Core checkout at 067d24f and its venv's site-packages on `PYTHONPATH`, `JUPYTER_PATH` set to Core's venv
  `share/jupyter`): `-k live` over the five geo test files gave 5 passed (M0D.1–M0D.5).
- Regression, file by file with a 1500 s limit per file: 578 passed, 13 skipped, 0 failed, no timeouts. M0D.4's
  run on `main` 7263cdd gave 568 passed, 12 skipped (`docs/handover/issue-141.md`). The difference is the new file:
  10 passed, 1 `real_core` skip. `test_review_decision.py` gave 66 passed (936 s).

## Not verified

- How the region map and the volume axis look: until #144 merges, the canvas draws Core's region scale as Viridis,
  its colour bar with three values, and the volume axis as 1..n. The tests check that Core's figure reaches the
  canvas unchanged; #144's tests check the drawing. After both merge, the live test should be extended to the drawn
  colours.
- A comparison where a group is in one version only, against live Core: the recorded versions share their groups,
  so that case is tested with Core's answer edited, and Core tests it on its side.
- A large grid with many layers or regions (the table scrolls; not measured).

## Core dependencies

- None open for this slice: #504 is merged.
- Still open: a region anchor key (a region bar pins nothing until Core has one); units in Core's other answers.

## Next step

Independent review by ChatGPT. Merge in either order with #144; once both are in, extend the live test to the drawn
region colours. Then the remaining #98 items as the maintainer chooses: G06 vertical profiles, G09 grid quality, and
filters across views.
