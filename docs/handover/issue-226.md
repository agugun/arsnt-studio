# Studio #226: well connections on the restart state slice (M2 well overlays)

**Owner:** Claude Code.
**Decisions:** D1–D6 as approved on the issue: open filled, shut hollow, each well named once (maintainer's answer).
**Branch:** `feature/226-well-overlay`, started on #222's branch (7d57099) and brought up to date with Studio `main` dc6e3f3 once PR #223 merged.
**Core:** agugun/arsnt#558, PR agugun/arsnt#563 (open, CI green, including its first real OPM Flow 2026.10 run). The fixture is recorded from its branch (f8f9d55).

**Environment:** Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

- **`arsnt_studio/plot_canvas.py`:** a marker symbol ending in `-open` ("circle-open") is drawn as an outline in the marker's colour, with nothing inside. Other symbols are unchanged.
- **`arsnt_studio/sim_state_data.py`:**
  - **`parse_slice`:** also checks Core's `connections`. Each connection must be in this slice and inside the grid, with an integer `status` and a `status_label` of open or shut. A null `connections` needs Core's `connections_reason`, and `connections_note` must be text. An older Core without `connections` gives `connections_given` False.
  - **`wells_text`:** the "Wells in slice" row: the number of connections and, per well, how many are open and how many shut; or Core's reason; with Core's note appended; or the older-Core notice.
  - **`overlay_traces`:** Core's connections in their cells, as slice columns and rows. Open ones are filled circles, shut ones hollow circles (`#E8590C`), and each well's name is drawn once, beside its first connection in the slice. All have role "skip", so a click still pins the cell (#222).
  - **`connections_at`, `connection_text`:** "PROD connection · open (ICON status 1)".
- **`arsnt_studio/sim_state_view.py`:**
  - **The "Wells" checkbox:** on by default. Unticking it hides the overlay; the panel row and the pin stay.
  - **One picture builder** (`_picture`): the slice, then the overlay, then the pin diamond on top. The zoom is kept on every redraw.
  - **Hover and the "Pinned cell" row:** add each connection in the cell.
- **Untouched:** `sim_view.py`, `sim_data.py` and the workbench.

## Change of plan

- **D4's "None at this step":** not shown. Core's slice answer lists only the connections in that slice. It doesn't say whether the step has wells elsewhere, so the row says "No well connections in this slice" in both cases.

## Tests and tools

- **`tools/record_sim_state_fixture.py`:** the main run's restart file is rewritten with Core's own test wells (`tests/test_results_state.py` `WELLS`), so every slice carries Core's connections. `slices.unread` records Core's reason for a run with no ICON. #219's and #222's answers have the same values; the UNRST is bigger (10,980 bytes).
- **`tests/test_sim_state_wells.py` (new):** 11 tests covering:
  - the panel text per case;
  - refusals;
  - filled, hollow and a name per well, on a layer and a row;
  - the cell's facts;
  - the view's overlay and checkbox;
  - hover and the pin on top;
  - an older Core;
  - the canvas's hollow marker in pixels.
- **`tests/test_sim_state.py`:** the UNRST size updated. The `real_core` test also compares the `unread` slice, and skips on a Core older than #558.
- **`tests/test_sim_state_link.py`:** the pin helper finds the diamond, not any scatter trace.

## Commands and observed counts

- **`tests/test_sim_state_wells.py` + `tests/test_sim_state.py` + `tests/test_sim_state_link.py`:** 47 passed, 1 skipped (three runs). With Core #558 on `PYTHONPATH`, the `real_core` test passes.
- **Full regression, file by file (`test_review_decision.py` separately):** 939 passed, 24 skipped, 0 failed.

## Not verified

- **A real run in Studio:** the fixture's wells are Core's synthetic ones. Core's own CI checked a real OPM Flow run's connections (agugun/arsnt#558).

## Next step

Core PR agugun/arsnt#563 merges first (Studio's tests use recorded answers; the `real_core` test needs Core with #558). ChatGPT reviews at the end of the release.
