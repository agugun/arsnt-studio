# Studio #179 — M0D.11 Revision comparison table and the diff map's changed cells from Core (GT06/G10)

Claude Code owns this issue: the workbench side of agugun/arsnt#524, merged in agugun/arsnt#525. D1 (the table), D2
(from a row to its diff map), D3 (the diff map's line) and D4 (the clicked cell) are as approved on the issue.

Branch `feature/179-geo-revision-compare` from Studio `main` ff96de8. Core reference: agugun/arsnt `main` 6b00984
(#525 merged). No Core change. Studio compares nothing itself: it shows Core's rows, counts and basis.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 6b00984).

## What changed (`arsnt_studio/workbench.py`)

- **D1, `revision_compare`:** joins `TABLE_VIEWS` and opens on #162's table page.
  - **"Compare with":** lists this model's other versions (no "None").
  - **Columns:** Keyword, Kind, Compared, Changed, Unchanged, Value in one version only, and Δ count, min, mean and
    max, from Core.
  - **Δ cells left empty:** a tooltip says why (a region keyword, or no changed cell with a value in both).
  - **A keyword in one version only:** one spanned line, "only in this version" or "only in the base".
  - **Below the table:** Core's activity counts, its basis (changed rule, cells compared, Δ, unit) and grid identity,
    as Core words them.
  - **A model with no other version:** the page says "This model has no other version", the selector is disabled
    and no request is sent.
- **D2, from a row to the map:** selecting a row present in both versions enables "Diff map of this property", which
  opens Core's diff map of that keyword against the same base at layer 1.
- **D3, the diff map's line:** a line above the canvas shows Core's diff map stats (`changed`, `activity_changed`,
  `range`), with Core's `basis` as its tooltip. It is the line #171 added for the cell filter, and is hidden when
  Core sends no such stats.
- **D4, the clicked cell:** the cell line adds "active only in this version" or "active only in the base" from
  Core's `describe.cell.active_in`.
- **Grey trace:** Core's `activity_changed` trace is drawn by the canvas as for #171, with no colour bar and Core's
  hover words. No canvas change was needed.

Other files:
- `tools/record_geo_revisions_fixture.py`: Core makes every version itself.
  - **Imported:** the synthetic grid imported twice into one model, the second with one cell inactive, PORO + 0.01
    in layer 3 and one SATNUM change.
  - **Built:** v2 rebuilt from an accepted kv/kh request, and v3 from a layering change.
- `tests/fixtures/geo-revisions.json.gz`: 15 calls from Core 6b00984, with paths replaced by `<workspace>`.
- `tests/test_geo_revisions.py`: 5 replay tests and 1 `real_core` test.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_revisions.py` gave 5 passed and 1 skipped
  (`real_core`).
- **Live Core:** `-k live` over the geo test files, with Core 6b00984 on `PYTHONPATH`, gave 11 passed (M0D.1–M0D.11).
- **Geo, workbench and canvas files:** 152 passed, 11 skipped.
- **Regression,** file by file (`python -m pytest`), every file but `test_review_decision.py`: 672 passed, 19 skipped,
  0 failed, including the new file. `test_review_decision.py` (about 20 minutes) is left to CI; this slice doesn't
  touch the decision panel.

## Observed in Core's answers

- **The kv/kh rebuild:** in this recording it showed only PERMZ changed (500 of 500 cells). Core #524 records that
  other rebuilds can show a few cells changed by rounding; Studio shows Core's counts as they are.
- **Changed layering:** Core refuses the comparison (HTTP 400). Its message is shown on the canvas.

## Not verified

- **Presence-only rows:** this recording's models have none. The test adds one to Core's answer to check the line
  (FACIES "only in the base").
- **Zone-mean diff maps:** Studio offers none, so the "columns" wording is untested against Core's answers.

## Next step

ChatGPT reviews independently at the end of the release.
