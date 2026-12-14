# #31: study progress, blockers and next actions above the workflow

Client: Claude Code, at the maintainer's decision; the suggested implementer was Antigravity. The independent review is
Codex's. Studio `main` `88f8b31`, Core `main` `4ff3e86` (contract 1, schema 24), Ubuntu 26.04.1.

## What it shows

A panel at the top of the Workflow page, from the board snapshot (`arsnt_studio/overview.py`, no GUI in it).

- **Progress:**
  - The study, its state, "N of M applicable tasks done", a bar, and the time of the last successful refresh.
  - A line below says what the denominator is: the study's recorded tasks, less any `match` completed as skipped
    (with Core's reason), and less the optional tasks a *complete* study never started.
  - While the study is active, optional tasks still count, because they can still be done. With zero applicable
    tasks the panel says so.
  - OPM Flow's own simulation progress is kept apart: the line says it isn't part of the count.
- **One count everywhere:** the banner, the Project Tree's "Workflow (n/m)" and the Property Editor now use the same
  count.
- **Needs attention.** Each line links to its exact target:
  - human reviews: model versions at QC ready, initial states awaiting a decision, and feedback waiting on the
    reviewer;
  - review comments waiting on the modeler;
  - failed tasks, with Core's note;
  - blocked tasks and open agent requests.
- **Next and waiting:** tasks in progress and ready to start. For each waiting task, the dependencies not yet done
  and their states. When those are all done, Core's note gives the reason instead (a reopen, for example).
- **No board:**
  - Not connected: how to open a config, or create a workspace with `arsnt setup`.
  - Connected with no study: the sample command for this workspace's config, which a click copies, and the other
    samples.
- **Stale board:**
  - The panel says "STALE since", with the reason and the last successful refresh.
  - The last board stays visible, marked as such, and its links are off. The workflow actions were already
    disabled.

The rules are restated from Core (`arsnt/core/studies.py`: dependencies, `OPTIONAL`, completion, the skipped
match). The module explains the board and decides nothing. To give it the pending human reviews on every page, the
snapshot now always includes them (`pending_reviews`, from the existing `read_reviews`).

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 194 passed, 8 skipped before the review (201 after). `tests/test_overview.py` covers:
  - **States:** progress definitions, attention, next steps, an empty workspace, a partial study, failed and
    completed studies, a skipped match in every count, and a study switch;
  - **Links:** every kind of link, each landing on its exact row or thread;
  - **Locked database:** the board goes stale, its links are off, and it recovers. After the refresh the counter
    agrees with the workflow table.
- The base test workspace now has every Core table Studio reads, as a real schema-24 database always does.
- Live, on the SPE1, SPE9 and NORNE workspace from #25:
  - The counts and ready tasks matched Core's `study status`: 6, 6 and 1 of 10, with the same ready lists.
  - SPE9 lists fluid v2 at QC ready and request #3. NORNE lists its rejected fluid's comment, now waiting on the
    modeler, and why each waiting task waits.
  - Empty workspace: the sample guidance.
  - Locked database (a copy, in SQLite's exclusive locking mode): STALE with the reason and the last successful
    refresh, then recovery on unlock.
  - Screenshots: `issue-31/before-SPE9.png`, `issue-31/after-SPE9.png`, `issue-31/after-empty.png`,
    `issue-31/after-stale.png`.

## Codex's independent review

Codex CLI 0.174.0 reviewed `88f8b31..d0cc037` read-only, and the review is posted on the pull request. All eight
findings held, and each is fixed with a test:

1. **A review link whose target was gone kept another review selected, so Approve and Reject acted on it.** A link
   now clears the selection before and after the refresh. A target that's gone leaves nothing selected, and the
   status bar says so.
2. **A reply draft followed a feedback link to another thread.** Opening another thread from the overview clears
   the draft.
3. **A study Core marked complete, then reopened, hid its work.** "Complete" now needs Core's completion condition
   to hold for the current tasks, and only then are untouched optional tasks left out.
4. **Comments on the reservoir model were missing.** Core's status summary covers fluid, geo and well only.
   Comments now come from the Reviews data, which covers all four kinds, and the snapshot carries them.
5. **An empty workspace could show "Refreshed" while unreadable.** The no-study refresh reads the study list and
   goes stale if it fails.
6. **The sample command broke on paths with spaces.** Its paths are quoted.
7. **A blocked task repeated Core's note naming a resolved request.** It names the requests from it that are still
   open, with the note as the fallback.
8. **The tests didn't reach the widget or the Property Editor.** Links are clicked through the widget's signal, and
   the Property Editor's count is checked.

With fixes 1 and 5 removed, their tests fail. The suite gives 201 passed, 8 skipped. A live re-run on the #25
workspace lists the same open comments as Core's `study status` for each study.

## Notes

- **WAL mode:** Core's database runs in WAL mode, so an ordinary write transaction doesn't block Studio's reads. The
  board stays current while Core writes. Only an exclusive lock makes it stale, which is the case tested.
- **Not verified here:**
  - "Graph and counters agree" needs #29's graph. Its counts should come from `overview.progress` too.
  - The integrated walk-through belongs to #25.
- **Possible Core contract field:** Core's own `study status` counts all recorded tasks ("6 of 10"); it has no
  "applicable" count. Studio restates Core's rules to leave out skipped and never-started optional tasks. If Core
  should own that number, it would be a contract field (agugun/arsnt#325 is closed: a new Core issue).
- **Docs:** the overview screenshots and these progress definitions are for agugun/arsnt#326; no guide was edited.
