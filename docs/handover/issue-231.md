# Studio #231: the geo model's QC findings on the restart state slice (M2 QC masks)

**Owner:** Claude Code.
**Decisions:** D1–D6 as approved on the issue: red for fail and amber for warn, all findings at once (maintainer's answers).
**Branch:** `feature/231-qc-masks`, stacked on #228's `feature/228-region-selector` (PR #235, open), since both change the restart state tab.
**Core:** agugun/arsnt#578, PR agugun/arsnt#579 (branch `feat/578-geo-qc-masks`, open). The fixture is recorded from that branch.

**Environment:** Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

- **`arsnt_studio/sim_state_data.py`:**
  - **`parse_listing`:** also checks Core's `geo.qc`:
    - its file and `findings_total`;
    - each finding warn or fail, naming cells and/or layers;
    - cells in #497's form inside the run's grid, with `count` ≥ listed;
    - layers inside the grid.

    A null needs Core's `qc_reason`, and an older Core gives `qc_given` False.
  - **`qc_off`:** Core's reason, "no geo model", or the older-Core notice.
  - **`qc_text`:** the "Geo QC findings" row: "N of M findings in the geo model's QC summary", then each finding with how many of its listed cells are in this slice, the truncation said ("1 of 1,500 cells listed by the QC: only those are marked") and its layers.
  - **`qc_traces`:** outline squares in the findings' cells, amber warn under red fail, role "skip".
    - **A layer finding:** marks the whole layer slice of that layer, or that K row of a row or column slice.
  - **`qc_at`, `qc_finding_text`:** "fail · geometry: nonpositive bulk volume".
- **`arsnt_studio/sim_state_view.py`:**
  - **The "QC" checkbox:** on by default, and disabled with Core's reason when there are no findings.
  - **Panel rows:** "Geo QC findings", with the summary's path in the "Geo model" row's tooltip.
  - **Drawing order:** marks under the wells and the pin.
  - **Hover and the pinned cell:** add the cell's findings, after the value and before the wells. Unticking QC hides the marks only.
- **`arsnt_studio/plot_canvas.py`:** a `square` symbol, so `square-open` is an outline square.

## Changes of plan

- **A third file:** `plot_canvas.py` changed too (D6 named only the two view files). The canvas drew only circles and diamonds, so D1's outline squares need its `square` case, as #226 added `-open`.

## Tests and tools

- **`tools/record_sim_state_fixture.py`:** the main run's geo version gets Core's own test QC summary (`FINDINGS`, written by Core's `_summary` where the geo QC run writes it). `same` has no summary; `dims` has other dimensions. Earlier answers have the same values.
- **`tests/test_sim_state_qc.py` (new):** 14 tests covering:
  - Core's findings and each reason there are none;
  - six refusals;
  - the panel;
  - the marks on layers, a row and a column, red and amber;
  - a cell's findings;
  - the view's marks, checkbox, order, hover and pin;
  - the panel following the slice;
  - an older Core;
  - the open square in pixels.
- **Older tests:** the hover and pin expectations in `test_sim_state.py`, `test_sim_state_link.py`, `test_sim_state_wells.py` and `test_sim_state_regions.py` now include the cell's findings. The fixture's layer findings cover both layers, so every cell names one.
- **The `real_core` test:** also drops the summary's modification time, and skips on a Core older than #578.

## Commands and observed counts

- **Restart state, contract and canvas tests:** 177 passed, 1 skipped. `tests/test_sim_state_qc.py`: 14 passed, three runs.
- **Live Core:** with Core #578 on `PYTHONPATH`, the `real_core` test passes.
- **Full regression** (file by file, `tests/test_review_decision.py` on its own): 969 passed, 24 skipped, 0 failed, on 70e207b. Then #228's branch with Studio `main` (#230, the M5 release gates) merged in: the M5 gates, restart state, contract and canvas tests, 187 passed, 1 skipped.

## Not verified

- **A real geo QC run's findings on a real run in Studio:** the fixture's findings are Core's test ones.

## Next step

Core PR agugun/arsnt#579 and #228's PR merge first; then this branch is brought up to date with `main`. ChatGPT reviews at the end of the release.
