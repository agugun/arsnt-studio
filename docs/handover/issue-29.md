# #29: the workflow as a dependency graph

Client: Claude Code, at the maintainer's decision; the suggested implementer was Antigravity. The independent review is
Codex's. Studio `main` `09f64a2`, Core `main` `4ff3e86` (contract 1, schema 24), Ubuntu 26.04.1.

## What it shows

A **Workflow Graph** page, below Workflow in the Project Tree (`arsnt_studio/graph.py` for the model, with no GUI;
`arsnt_studio/graph_view.py` for the page).

- **Edges come only from each task's recorded `depends_on`.** The fixed task order only places the nodes of a column
  in a stable order. A test draws a study whose dependencies differ from the usual chain.
  - Columns are each task's longest chain of prerequisites, so forks and joins show as recorded: `data` splits into
    fluid, geo and well, and they join at `deck`.
  - An edge that skips a column goes around the tasks in between, so it never reads as passing through one. Each
    edge has its own lane in the gaps, so two unrelated edges never share a stretch of line that would look like a
    junction. A cycle's edges back run below the graph. Tests check that no edge crosses a task box other than its
    own two ends, with and without a cycle, and that no two edges share a lane.
- **States, in icon and words as well as colour:**
  - ✓ complete, ⤼ skipped (a match done with a `skipped` result), ▶ running, ○ ready, … waiting, ■ blocked and
    ✕ failed;
  - ? not recorded, and "unknown state: <as Core wrote it>" for a state Studio doesn't know;
  - a pending human review is a mark beside the recorded state, never in its place: ◆ next to the name and
    "· ◆ review waiting" after the state, as in "blocked · ◆ review waiting";
  - a legend above the graph.
- **Problems in Core's record are explicit:**
  - A dependency on a task the board doesn't have becomes a dashed "not recorded" node.
  - Only the tasks that form a cycle (a strongly connected set, or a task depending on itself) are dashed, marked
    "cycle" and named in the status line. They share a column; the tasks after them are drawn after them, waiting.
- **Selecting a task**, in the graph or in the accessible list, shows:
  - its state and Core's note;
  - its prerequisites, with their states;
  - its blockers, by Core's rules (`arsnt/core/studies.py`):
    - a waiting task waits for its prerequisites that are not done, not recorded or failed;
    - a blocked task waits for its own open requests; when they are resolved, Core makes it ready whatever its
      prerequisites, so they are not listed;
    - a ready or running task can't complete while requests addressed to it are open, so those are listed;
    - a cycle, and a failure with Core's note; a finished task has none;
  - links to its pending reviews and review comments; the exact run, deck or QC report its result records (none for
    a skipped match); and "Open in the workflow table". The links use the overview's handler, so they check the study
    and the board's freshness. They open with Enter as well as a click, here and in the overview.
- **Keyboard, zoom and the accessible list:**
  - Arrows move between tasks: left and right follow the columns, up and down move within one.
  - Enter opens the task in the workflow table; on a task that isn't recorded it does nothing. `+` and `-` zoom, and `0` fits; Ctrl+wheel and the buttons zoom too.
  - The list beside the graph names every task with its state and prerequisites, and has an accessible name.
- **Refresh:** the same study keeps its selection, zoom and centre, without scrolling back to the selection. Another study starts afresh, and the previous
  study's graph is cleared as soon as the switch starts.
- **Stale board:** the last graph stays, with "STALE" and the reason, and its links are off.

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 226 passed, 8 skipped. `tests/test_workflow_graph.py` covers:
  - the fork and join, a non-standard dependency set, every state, a missing dependency and a cycle;
  - the details, and a finished task with a waiting review;
  - keyboard moves and Enter, zoom and fit;
  - list selection and a link to its exact review;
  - selection and viewport kept across a refresh;
  - a locked board with its links off, and recovery;
  - switching SPE1 to SPE9 with no SPE1 node, selection or link left working;
  - no edge behind a task it doesn't join. Without the detour, that test fails;
  - after Codex's review: Core's blocker rules, the review mark beside the state, tasks after a cycle, exact artifact
    links, no shared lanes, a cycle's edges, Enter on a missing task, links by keyboard, and a panned view kept across
    a refresh. With the fix removed, the blocker, lane and viewport tests fail.
- Live, on the #25 workspace (SPE1, SPE9, NORNE):
  - NORNE: the fork and join, with fluid and geo running, well ready, and deck waiting on all four.
  - SPE9: fluid is "complete · ◆ review waiting", data is reopened, and fluid lists data as a prerequisite but no
    blocker.
  - SPE1: the reopened data lists request #1 from fluid as what it must resolve before completing; run links to
    run #1 in Artifacts.
  - SPE9 to SPE1: nothing kept.
  - A copy locked in SQLite's exclusive mode went stale and recovered, with the same selection and zoom.
  - Screenshots: `issue-29/before-NORNE.png` (the Workflow page), `issue-29/after-NORNE.png`,
    `issue-29/after-SPE9.png`, `issue-29/after-stale.png`.

## Independent review

Codex CLI reviewed `09f64a2..70cfcae` (read-only) and found nine issues, all fixed on this branch: the review and
triage are on the pull request.

## Notes

- **Agreement with the counter:** the graph and #31's overview read the same snapshot. The counter is
  `overview.progress`, and the graph shows those same task states.
- **Review mark on a node:** model reviews are matched to the task of the same name (fluid, geo, res, well), and
  initial-state reviews to `deck`. That follows Core's model tasks. A study with several decks pending shows ◆ on
  `deck` for any of them; the details list each one.
- **No Core contract field was missing:** everything comes from `study_tasks.depends_on` and the existing review
  reads.
- **Not verified here:** a screen reader. The list and the graph have accessible names, and the list is ordinary
  keyboard-navigable text.
- **Docs:** tracing a blocked task in the User Guide is agugun/arsnt#326's; no guide was edited.
