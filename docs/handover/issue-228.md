# Studio #228: restart state slices within one region (M2 region selection)

**Owner:** Claude Code.
**Decisions:** D1–D6 as approved on the issue: a neutral colour outside the region, one choice per value (maintainer's answers).
**Branch:** `feature/228-region-selector`, from #226's `feature/226-well-overlay` (99c7559), since both change the restart state tab; PR #227 has merged and `main` is merged in.
**Core:** agugun/arsnt#573, PR agugun/arsnt#574, merged. The fixture is recorded from its branch.

**Environment:** Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

- **`arsnt_studio/sim_state_data.py`:**
  - **`parse_listing`:** checks Core's `regions`. Each is a `NUM` keyword with {value, cells}, adding up to the active cells, and a null needs Core's `regions_reason`. An older Core gives `regions_given` False.
  - **`parse_slice(..., region=)`:**
    - **Asked:** checks Core's `region` echo against what was asked, and `stats.outside_region`, with count + non_finite equal to `cells_in_slice`. The nulls add up to inactive + non_finite + outside.
    - **Not asked:** an answer carrying a region is refused.
  - **`region_choices`:** "Whole slice", then one choice per keyword and value with its cells, in Core's order.
  - **`regions_off`:** Core's reason, the older-Core notice, or "no NUM keyword".
  - **`mark_outside`:** finds which nulls of a region slice are outside the region: those with a value in Core's whole slice of the same plane. It checks that both answers are the same slice, with the same values where the region has one and the same inactive cells, and no more outside than Core counts.
  - **`region_text`:** the Slice row's "within FIPNUM 2: 2 cells in this slice, 3 active outside".
  - **`figure`:**
    - **Outside cells:** a heatmap in `#E6DFCF`, apart from the inactive grey.
    - **Legend:** entries for both colours.
    - **Title:** ends "· within FIPNUM 2".
    - **Colour range:** Core's region stats.
- **`arsnt_studio/sim_state_view.py`:**
  - **The "Region" choice:** in the bar. It's kept over step, keyword, axis and index changes, and reset on a new run.
  - **New panel rows:** "Regions" and "INIT".
  - **The worker:** asks Core for the region slice, then the whole slice.
  - **Hover:** "outside FIPNUM 2", with no value.
  - **The pin:** carried over a change of region on the same plane, unpinned with a note if its cell is outside. Other slice changes unpin as before (#222).
  - **A region with no cell in the slice:** the canvas says so, with Core's count.
- **`arsnt_studio/backend.py`:** `read_sim_state(..., region=)` passes `--region NAME=N` and checks the answer against it.

## Changes of plan

- **A third file:** `backend.py` changed too (D6 named only the two view files). The reader builds Core's arguments, so `--region` has to pass through it.
- **Two reads for a region:** Core's region slice gives nulls for both inactive cells and cells outside the region, with only their counts. To draw them apart (D2), Studio also asks Core for the whole slice and compares the two answers cell by cell. Nothing is computed beyond that comparison, which is checked against Core's `outside_region`.
  - **Edge case:** a value that isn't finite and lies outside the region is null in both answers, so it's drawn grey, as an inactive cell or value not finite.
- **Detection:** Core's declared `args` stay unchanged (agugun/arsnt#573, PR agugun/arsnt#574). Studio finds regions from the listing's `regions` field.

## Tests and tools

- **`tools/record_sim_state_fixture.py`:** the main run gets Core's own test INIT file (`write_init`). Ten region slices are recorded, each beside its plane's whole slice: layers, rows, a column with no FIPNUM 2 cell, a step change, SWAT, and Core's refusal of FIPNUM 7.
  - **Other runs:** they have no INIT file, so their listings give Core's reason.
  - **Earlier answers:** the same values.
- **`tests/test_sim_state_regions.py` (new):** 15 tests covering:
  - choices;
  - the off cases;
  - refusals of regions and region slices;
  - `mark_outside` and its checks;
  - the panel text;
  - the figure (outside, inactive, legend, range, title);
  - the view's reads;
  - what stays and what goes;
  - the pin;
  - hover;
  - no cell in the slice;
  - Core's refusal;
  - no INIT file.
- **`tests/test_sim_state.py`:** the `real_core` test checks region slices against what was asked, and skips on a Core older than #573.

## Commands and observed counts

- **Restart state and contract tests:** `tests/test_sim_state_regions.py`, `test_sim_state.py`, `test_sim_state_link.py`, `test_sim_state_wells.py` and `test_cross_repo_contract.py`: 134 passed, 1 skipped (three runs).
- **Live Core:** with Core #573 on `PYTHONPATH`, the `real_core` test passes.
- **Full regression** (file by file, `tests/test_review_decision.py` on its own): 955 passed, 24 skipped, 0 failed, on ac2df5e. Then Studio `main` (#227's merge, no content) merged in: the restart state, contract and canvas tests, 163 passed, 1 skipped.

## Not verified

- **A real run in Studio:** the fixture's regions are Core's synthetic ones. Core's CI checks a real OPM Flow run's INIT regions (agugun/arsnt#573).

## Next step

Both dependencies have merged (Core agugun/arsnt#574, Studio #227) and `main` is merged in. ChatGPT reviews at the end of the release.
