# Handover — Issue #288 (Readiness: what the study uses, "In use")

Refs: #284 (Readiness view), #285 (the click baseline), agugun/arsnt#680 (Core's `adopted` field, PR
agugun/arsnt#687). Owner: Claude Code.

## Summary
- **Reader (`arsnt_studio/study_readiness.py`):**
  - `parse` accepts an optional `adopted` on each component (`version_id`) and on the Reservoir case (`deck_id`,
    `run_id`), each null or an object, with an optional boolean `current`. A wrong shape is refused like the other
    fields.
  - `in_use_text(row)` gives the text and tooltip.
- **The page:** an "In use" column between "Latest approved" and "Next action":
  - a component: `v1 (ID 3)`;
  - the Reservoir case: `deck 7, run 3`;
  - nothing adopted yet: `—`;
  - `current: false`: `(baseline)`, with a tooltip saying the study keeps using it until the new one is adopted;
  - an older Core with no `adopted`: `not reported`.

## Decisions as built
- Readiness only (D1): the model views are unchanged.
- Core decides what is in use; Studio shows it. Core's adopt command, when it is the next action, is copied by *Copy
  command* like any other, and Studio runs nothing.
- `adopted` is optional: the required top-level fields are unchanged, and a Core before agugun/arsnt#680 reads as
  before, with `not reported` in the column.

## Tests
- `tests/test_study_readiness.py`, 8 new tests:
  - the texts, including a baseline and a Reservoir case without a run;
  - an older Core;
  - five refusals of a wrong `adopted`;
  - the column on the page, its tooltip, and copying the adopt command.
- An existing page test's column index moved by one for the new column.
- **Checked against real Core output** from agugun/arsnt#687's branch (Core's test SPE1 study in a scratch folder):
  - before the deck's initial state was accepted: four components in use at v1, the Reservoir case `—`;
  - after it: `deck 1`.
- That check found a Core bug, fixed on agugun/arsnt#687 (e578142): a deck in use with no run yet read as a
  baseline.

## Not done
- No contract fixture or `docs/COMPATIBILITY.md` change: M5 keeps those in sync.
- The user guide's Readiness section: planned, with the release's docs review.
- #285's "after" count: next, with this in place.
