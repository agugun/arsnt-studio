# Handover: #75, Remaster projects in the selector and workflow graph

Owner: Claude Code. Branch `feature/75-remaster-projects`, from Studio main `a228e90`. Core side: agugun/arsnt#355
(parts 1–3: #386, #388, #390, merged).

## What changed

- **Adapter** (`backend.py`). `StudyReader.remasters()` asks Core `arsnt projects --json`, and `remaster(name)` asks
  `arsnt remaster status <name> --json`. Both follow the `review list` pattern (#73):
  - Core's contract is read again each time Core is asked, and a command is used only once the contract declares it.
  - Core is asked again when a Remaster's `remaster.json` changes, or after a minute.
  - A failure is remembered for 15 s, so Core isn't asked again at once.
  - The answer is checked against `docs/studio-contract.md`: its type, name and id, the stage statuses, and every
    folder inside the Remasters' home.
  - Exit 2 with a record is a run with a failed stage, which is a valid answer.
  - With an older Core (no `projects` declared) or no `arsnt` on PATH, only Studies are listed, as before, and the log
    says why once.
- **Selector.** The existing combo lists Studies, then Remasters labelled `<name> · Remaster`.
  - A Study's item data is still its id, so every existing comparison is unchanged.
  - A Remaster's item data is `remaster:<id>`, which can never equal a Study's. A Study and a Remaster of the same
    name stay apart.
- **A Remaster in the existing pages** (`remaster_view.py`, with no Qt in it: it only words Core's record).
  - Overview: source with SHA, status, failed stages first, each stage with Core's reason, **Open recovered data
    folder**, **View report**, and what is safe to copy. That is the whole package, or each copyable dataset with what
    it needs beside it. PVT, SCAL and completions are named as not copyable alone, with Core's reason. Everything is
    marked as reconstructed from a deck. An older record without datasets offers the package only.
  - Workflow graph: the six stages laid out by Core's `depends_on` (`graph.layout`, split out of `graph.build`).
    `report` stands apart, since it is always written. There is a new `unavailable` state. A stage's details give its
    reason, prerequisites, blockers and evidence files.
  - Tree and properties: `SPE1 · Remaster (done)`, plus the project id, source, updated time and folder.
  - The file tree shows the Remaster's folder, read-only. Study actions stay off: `board_fresh` stays False while a
    Remaster is shown.
  - Studio offers no transfer and loads nothing automatically.
- **Opening outputs.** Only paths inside the Remaster's own folder open. A missing output says so in the overview, and
  nothing opens.
- **Switching project.**
  - Selecting a Remaster clears the Study's board, observations, tables, artifacts and review origin.
  - Going back clears the Remaster.
  - An answer from Core for a Remaster no longer selected is discarded.
  - A Remaster removed and made again under the same name (a new id) marks the board stale.
- **AI previews (#33).**
  - Every preview now names `Workflow: study|remaster` and `Project ID:` (Core's `study-<n>` or `rm-…`).
  - A Remaster, or one of its stages, can be attached as evidence.
  - Before sending, the Remaster is read again through Core. A Remaster run since it was attached is not sent.
  - Evidence from the other kind of project is marked stale on a switch.
  - The AI handover prompt for a Remaster says to read it with `arsnt remaster status`, and to copy, load or remove
    nothing.

## Evidence

- **Tests:** `tests/test_remaster_projects.py`, 21 tests. They use a real `remaster status SPE1 --json` and a real
  contract recording, both from Core `11311c8` (`tests/fixtures/remaster-status-spe1.json`,
  `contract-1-schema-25-remaster.json`). They cover:
  - identical names;
  - caching and asking again;
  - an older Core;
  - no CLI;
  - a failing Core, both the list and the board kept stale;
  - a failed stage against a refusal;
  - four answers out of form;
  - missing outputs and a path outside the folder;
  - a link from another project;
  - a late answer after a switch;
  - the preview's workflow and project id;
  - an unavailable AI client;
  - a Remaster run again since its evidence was attached.
- **The checks catch the bugs they target:** with the late-answer check removed, or the in-folder check, the matching
  test fails.
- **Full suite:** 317 passed, 8 skipped (296 before, plus 21). Ruff gives the same five findings as on main.
- **The real app on real Core `11311c8`:**
  - The workspace had Study `SPE1` (`arsnt study init`, the SPE1 deck in its inbox) and Remaster `SPE1` (`arsnt
    remaster run --name SPE1 SPE1CASE1.DATA`).
  - Before (main `a228e90`): the selector lists `SPE1` only.
  - After: it lists `SPE1` and `SPE1 · Remaster`. The Remaster reads `done · 4 of 6 stages done`, with rebuild and
    compare skipped and Core's reasons. Opening the folder and the report opened `files/remaster/SPE1/raw` and
    `reports/report.md`.
  - Back on the Study, its 10 tasks were as before. The database SHA and the inbox (`SPE1CASE1.DATA`, the same SHA)
    were unchanged after both runs.
  - Screenshots: `issue-75/before-study-overview.png`, `after-study-overview.png`, `after-remaster-overview.png` and
    `after-remaster-graph.png`.
- **SPE9:** not run through Studio. Core's SPE9 Remaster is covered by agugun/arsnt#388 and #390, and Studio reads any
  record of the same form.

## Not done, and why

- The toolbar label still says "Study:". Renaming it to "Project:" changes every page's wording and the guides, so it
  is left to the guide review (agugun/arsnt#326).
- No Remaster actions (run, remove) from Studio. #75 asks for viewing only.

## Documentation impact

The Studio guide should say that the selector also lists Remasters, what the overview and graph show for one, and that
copying is the engineer's step outside Studio. The instructions are sent to agugun/arsnt#326 for Codex.
