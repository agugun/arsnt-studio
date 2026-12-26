# Studio #187 — M0D.12 Property statistics table from Core (GT03)

Claude Code owns this issue: the workbench side of agugun/arsnt#526, merged in agugun/arsnt#527. D1 (the table), D2
(the cell filter), D3 (from a row to its histogram) and D4 (blanks) are as approved on the issue.

Branch `feature/187-geo-property-stats` from Studio `main` 2a3ca23. Core reference: agugun/arsnt `main` b0a5b21
(#527 merged). No Core change. Studio computes no statistic: it shows Core's rows, weight, percentile method and basis.

Environment: Linux container, Python 3.13, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at b0a5b21).

## What changed (`arsnt_studio/workbench.py`)

- **D1, `property_stats`:** joins `TABLE_VIEWS` and opens on #162's table page.
  - **"By":** None, or a region keyword from Core's `meta.regions`. None sends no `by`.
  - **"Weight":** Core's `meta.distributions.weights`.
  - **Columns:** Keyword, Region (with "By"), Count, Missing, Inactive, Min, Max, Mean, Std, P10, P50, P90 and
    Outside QC limits, from Core.
  - **Outside QC limits:** Core's counts, with each limit's wording as the tooltip. A property no check limits is
    blank, with "no existing QC check limits this property".
  - **Below the table:** Core's weight, percentile method and basis, as Core words them.
- **D2, the cell filter:** M0D.8's filter group applies, and Core's filter line shows above the table, as on the cell
  table.
- **D3, from a row to the histogram:** selecting a row enables "Histogram of this property", which opens Core's
  distributions view of that keyword with the same weight and filter. A region row sets the filter's region to that
  keyword and ID, replacing any region already chosen, and keeps the layers and zone.
- **D4, blanks:** a statistic Core leaves out is blank, with "no active cell with a value", never 0.
- **Older Core:** without `property_stats` in `meta.views` there's no entry. A region keyword carried to a revision
  without it is named and dropped.

Other files:
- `tools/record_geo_property_stats_fixture.py`: drives the workbench against #162's two models.
  - **Imported:** the whole version; by SATNUM; by SATNUM with the filter on layers 2–3 and SATNUM 1 and 2; then a
    SATNUM 2 row's histogram.
  - **Built:** pore-volume weight with the zone MidRes filter, then a PERMX row's histogram.
- `tests/fixtures/geo-property-stats.json.gz`: 19 calls from Core b0a5b21, with paths replaced by `<workspace>`.
- `tests/test_geo_property_stats.py`: 7 replay tests and 1 `real_core` test.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_property_stats.py` gave 7 passed and 1
  skipped (`real_core`).
- **Live Core:** `-k live` over the geo test files, with Core b0a5b21 on `PYTHONPATH`, gave 12 passed (M0D.1–M0D.12).
- **Regression,** file by file (`python -m pytest`), every file but `test_review_decision.py`: 751 passed, 20 skipped,
  0 failed, including the new file. `test_review_decision.py` (about 20 minutes) is left to CI; this slice doesn't
  touch the decision panel.

## Observed in Core's answers

- **A region ID the filter leaves no cell of has no row:** Core's D5 on #526. With the filter on SATNUM 1, the table
  by SATNUM has SATNUM 1's rows only.

## Not verified

- **Blanks:** every row in this recording has values. The test removes them from one of Core's rows to check D4.

## Next step

ChatGPT reviews independently at the end of the release.
