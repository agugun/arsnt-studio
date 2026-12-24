# Studio #141 — M0D.4 property histograms and the porosity–permeability crossplot (G04/G05)

Claude Code owns this slice, the fourth geology slice under #98 and #109, after M0D.1–M0D.3 (#133, #135, #139).
Branch `feature/141-geo-distributions` from Studio `main` a589841. Core reference: agugun/arsnt `main` 103c31c
(#500 merged in agugun/arsnt#501) plus #502 (crossplot click identity, merged in agugun/arsnt#503 as c2ae3b4).
The fixture is from Core 5dcda25, that PR's head; merged `main` c2ae3b4 has no change under `arsnt/` from it. No Core change in this PR; Studio computes no bins,
counts or statistics.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 5dcda25), plotly 7.2.0, numpy 2.5.5.

## What changed

- `arsnt_studio/workbench.py`:
  - **Controls**, from Core's `meta.distributions` only:
    - `distributions`: Property (PORO by default), Weight ("By cell", and "Pore volume" only where Core lists it)
      and Log. Log takes Core's default when the property changes (`log_keywords`).
    - `poroperm`: Colour by "None" or a region keyword Core lists; disabled when Core lists none. "None" sends no
      `color_by`.
    - A Core without `meta.distributions` (before #500) gets no controls, so no argument it would refuse is sent.
  - **Statistics panel** under the canvas (`stats_table`), from the `stats` Core returns with the view:
    - counts (active with a value, inactive, missing, off the log axis, without a pore volume), then min, max, mean,
      std, median, P10, P50 and P90, the weight, Core's percentile method text, and one row per QC limit with its
      check;
    - for the crossplot: cells drawn, which cells, the cap, paired, inactive, missing and off the log axis, then the
      PORO and PERMX blocks.
    - A key Core didn't send reads "not given by Core"; an answer without `stats` says the Core predates #500. Values
      are formatted (`.6g`, thousands separators), never computed. The panel hides on other views, a failed view
      and a session reset. No units: Core gives none.
  - **Checked selection:** a pore-volume weight or a region keyword the revision doesn't offer is named and dropped
    (Core's default used), like a missing property.
  - **Crossplot click:** the canvas already sends a `cells` point's exact `x`, `y` and text to Core's locate; with
    #502 Core returns the cell, which is pinned with M0D.1's section buttons. A point Core refuses pins nothing, and
    Core's reason is shown.
- `arsnt_studio/plot_canvas.py`: `bar` traces with numeric `x`, `y` and `width` (per bar or one for all) are drawn as
  bars spanning `x ± width/2` from 0 to `y`, with Core's colour and opacity, on linear or log axes. Studio does no
  binning for them. A bar trace without those (categorical `x`, horizontal) is drawn as points, as before.
  `histogram` drawing is unchanged.
- `tests/test_geo_sections.py`: the replay server also matches a locate point exactly (a crossplot value), besides
  the rounded map or section cell it matched before.
- `tools/record_geo_distribution_fixture.py` records Core's answers for M0D.3's imported 3×2×2 grid (through Core's
  real grid import) and for a model Core builds from its synthetic tops and logs: meta, every property × weight Core
  lists, PERMX linear, the crossplot and one crossplot click. Temporary paths become `<workspace>`.
  `tests/fixtures/geo-distributions.json.gz`: 24 calls from Core 5dcda25.
- `tests/test_geo_distributions.py`: 11 replay tests and 1 `real_core` test.

## Commands and observed counts

- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_distributions.py`: 11 passed, 1 skipped
  (`real_core`).
- Live Core (Core checkout at 5dcda25 and its venv's site-packages on `PYTHONPATH`, `JUPYTER_PATH` set to Core's
  venv `share/jupyter`): `-k live` over the four geo test files: 4 passed (M0D.1–M0D.4).
- Regression, file by file with a 1500 s limit per file: 568 passed, 12 skipped, 0 failed, no timeouts. The
  baseline is M0D.3's recorded run on the same code as `main` a589841 (557 passed, 11 skipped,
  `docs/handover/issue-139.md`; not re-run). The difference is the new file: 11 passed, 1 `real_core` skip.
  `test_review_decision.py` gave 66 passed (1082 s). The skips are the same as on `main`: 6 in
  `test_package_readiness` and 2 in `test_spe1_integration`, which need a workspace, plus the four `real_core` tests.

## Not verified

- Region colouring against live Core: neither fixture model has a region keyword, so it's tested with Core's meta
  edited to list one, and Core's coloured traces are covered by Core's own tests.
- A large grid (cap and sampling are Core's, tested there).
- The rendered look of the bars (offscreen tests check the rectangles and that the canvas paints without error).

## Core dependencies

- None open for this slice: #500 and #502 are merged.
- Still open: units in Core's answers; full-array figures; synchronous calls.

## Next step

Independent review. Then the remaining #98 items as the maintainer chooses: filters by zone, region or facies; G06
vertical profiles; G07/G08 region maps and volumes; G09 grid quality.
