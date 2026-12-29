# Handover — Issue #284 (M0A: study readiness by engineering component)

Refs: #110 (M0A), agugun/arsnt#660, agugun/arsnt#446. Owner: Claude Code.

## Summary
- **Reader (`arsnt_studio/study_readiness.py`):** `declared`, `parse` (Core's `arsnt.study_readiness` v1, shape-checked),
  the row helpers, `ReadStudyReadiness` (worker) and `StudyReadinessPage`.
- **Backend:** `StudyReader.read_study_readiness(study)` runs only `arsnt study readiness <study> --json`, refused
  when Core doesn't declare it.
- **App (`arsnt_studio/app.py`):**
  - Page 10, `Readiness`: the first node under the study in the Project Tree. A study opens on it.
  - Core is asked when the page is entered, the study changes, or the board snapshot changes; not on every 5 s tick.
  - `show_readiness_evidence`: the initialization QC view for the Reservoir case; for a component, the QC workbench
    with its latest version selected, and the stored fluid, rock or well QC view where there is one.
  - Selecting a Remaster leaves the Readiness page for the Workflow page, where its overview is.
- **Icons (`theme.make_icon`):** `status_not_started` (empty circle), `status_in_progress` (half circle),
  `status_ready_for_review` (circle with a dot), `status_accepted` (check) and `status_needs_attention` (triangle
  with "!"). One colour; the shape tells them apart. A white variant shows on a selected row.

## Decisions as built
- Core decides; Studio shows Core's label, reason and next action and adds no rule (D1). No action runs from the
  page: *Copy command* copies Core's text, *Show evidence* opens an existing page (D3, D4).
- Icons beside the label, no row colour (D5, maintainer's decision). A test checks no cell has a background or
  foreground brush.
- An older Core: "not provided by this Core version"; the Workflow page works as before (D6).
- A failed read is shown, and asked again on the next refresh.

## Tests
- `tests/test_study_readiness.py` (22 tests):
  - the reader and eleven refusals;
  - the backend running only the declared read;
  - the page: rows, icons, no colour, copy, evidence, other states;
  - in Studio: opening on Readiness, no write to the database, no re-read on an unchanged board, re-read on
    entering the page, an older Core, a failed read, and Show evidence's targets.
- Existing tests changed for the new landing page: `tests/test_gui.py` (11 pages), and two `tests/test_overview.py`
  dashboard tests now go to the Workflow page first.

## Not done
- No contract fixture or `docs/COMPATIBILITY.md` change: M5 keeps those in sync.
- The user guide section: planned, with the release's docs review.
