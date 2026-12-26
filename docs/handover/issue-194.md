# Studio #194 — M0D.13 QC findings table with Core's observed value, limits and evidence (GT05)

Claude Code owns this issue: the workbench side of agugun/arsnt#529, merged in agugun/arsnt#533. D1 (the columns), D2
(evidence in the tooltip), D3 (nothing derived), D4 (blanks) and D5 (the pinned finding) are as approved on the
issue.

Branch `feature/194-geo-findings-table` from Studio `main` c2f63cb. Core reference: agugun/arsnt `main` 3b98c24
(#533 merged). No Core change. Studio compares nothing and derives no status: it shows Core's fields.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 3b98c24).

## What changed (`arsnt_studio/workbench.py`)

- **D1, the columns:** the findings table is Area, Check, Status, Observed, Limits, Detail.
  - **Observed:** Core's value with its unit (`0.45`, `25,000 mD`, `10 m`), or its range (`0.602268 – 1`), in the
    table's existing number format. The tooltip is Core's `what`.
  - **Limits:** each of Core's limits as "warn above 0.4", joined by "; " ("warn above 2 m; fail above 10 m").
- **D2, evidence:** the Limits tooltip is Core's `evidence.source` and `basis`.
- **D3:** the value is never compared against the limits, and the status is Core's.
- **D4, blanks:** a finding without the fields ("n/a", descriptive checks, the `np.allclose` checks, a report from
  before agugun/arsnt#529) has empty Observed and Limits cells, with "not recorded by Core". Status colours, row
  order, click-to-locate (#139) and the rollup line are unchanged.
- **D5:** the pinned finding keeps `observed`, `limits` and `evidence` when Core sent them, so a review comment's
  evidence records them.

Other files:
- `tools/record_geo_findings_fields_fixture.py`: opens #139's synthetic 3x2x2 grid and #162's built model in the
  workbench and clicks a finding on each.
- `tests/fixtures/geo-findings-fields.json.gz`: 6 calls from Core 3b98c24, with paths replaced by `<workspace>`.
- `tests/test_geo_findings_fields.py`: 5 replay tests and 1 `real_core` test.

## Commands and observed counts

- **New tests:** `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_findings_fields.py` gave 5 passed and 1
  skipped (`real_core`).
- **Live Core:** `-k live` over the geo test files, with Core 3b98c24 on `PYTHONPATH`, gave 13 passed (M0D.1–M0D.13).
- **Regression,** file by file (`python -m pytest`), every file but `test_review_decision.py`: 764 passed, 21 skipped,
  0 failed, including the new file. `test_review_decision.py` (about 20 minutes) is left to CI; this slice doesn't
  touch the decision panel.

## Observed

- **Status colours:** the theme colours neither "warn" nor "pass", so the findings table's Status cells have no tint
  for those. That was so before this change, and is unchanged.

## Not verified

- **An older report:** the test removes the three fields from Core's answer rather than recording an older Core.

## Next step

ChatGPT reviews independently at the end of the release.
