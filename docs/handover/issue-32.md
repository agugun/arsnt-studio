# #32: model review around evidence, blockers and the human decision

Client: Claude Code, at the maintainer's decision; the suggested implementer was Antigravity. The independent review is
Codex's. Studio `main` `3208f6e`, Core `main` `4ff3e86` (contract 1, schema 24), Ubuntu 26.04.1.

## What changed

**The decision rules in one place** (`arsnt_studio/review_decision.py`, no GUI). `eligibility(snapshot, target)` says
whether approval or rejection can be recorded on a model version or a deck's initial state, with the specific
blockers and notes. `changed(before, after, action)` says what moved between what the engineer saw and a fresh read.

- **Core's refusals, restated so they show before the confirmation is typed:**
  - a version that is not qc_ready;
  - a rejection without a reason;
  - a deck whose initial state is already decided.
- **The review workbench's rule, applied on both paths:** open "change" comments block approval, and each one is
  named with its text. Rejection stays possible.
- **Studio's guards against the wrong target:**
  - a stale or disconnected board allows no decision;
  - a target that is no longer on the board allows none either;
  - a version superseded by a newer qc_ready or approved version of the same model can't be approved, but can still
    be rejected. A newer draft or rejected version is only a note.
- **A missing QC report is a note.** `arsnt review approve` records a decision without one, while the review
  workbench refuses it.

**The Reviews page:**
- A persistent decision bar under the lists shows the selected target, whether it can be decided, every blocker and
  note, and the confirmation word.
- Approve and Reject are enabled only as the rules allow. The dialog lists the same blockers.
- **Before recording**, Studio reads the study again. If the target or anything shown about it changed (a newer
  version, a new change comment, a decision made elsewhere), nothing is recorded. The engineer is told why, and the
  board refreshes.
- The confirmation words are unchanged, typed by the engineer and passed to Core's prompt.

**The QC & Visualization workbench:**
- **The context stays in sight:** study, model, version and version ID, status, QC finding counts ("no findings
  recorded" when Core has none), and open and change comment counts.
- **The decision bar is persistent.** It is under the plot, findings and comments, out of the scroll area, and its
  header names the exact version ID. The plot/findings and comments areas stay resizable.
- **Approval is disabled when the board is stale or disconnected** (the workbench's own Approve ignored that before),
  when the version is superseded, or when Core reports blockers. Studio's guards show beside Core's.
- **Before recording, two checks.** Studio reads the study again, and Core's state for the version (status,
  confirmation text, blockers) must be what was drawn. Otherwise nothing is recorded and the panel is redrawn.
- **The loaded version is the target.** Browsing another version in the selector doesn't move the decision.
- **A reload keeps the view.** After a comment or a reply, the view, its controls (layer, property and so on) and the
  zoom and pan are kept. Comments, replies and the history are unchanged.
- **Ask AI…** adds the pinned finding or point, or else the version under review, to the evidence (a new
  `model_version` evidence item, rechecked like the others). **Open 3D in ResInsight** opens the geo version under
  review, not the one in the selector.
- **Neither tool is needed to review:** deciding never goes through them.

**Going back to the task:**
- A review or feedback link from the Workflow Graph (#29) or the Workflow table remembers the task.
- "Back to <task> in the Workflow Graph" appears on the Reviews page and in the workbench. The graph keeps its
  selection and viewport.
- Switching study clears it.

**Small windows:**
- The Reviews page and the workbench split their wide button rows. Their lists and views scroll while the decision
  bars stay, and the evidence dock scrolls.
- The review pages now need 91 and 325 pixels of width (they needed 889 and 1050). The window's smallest height is
  668 pixels, down from 1140, so it fits a 768-pixel laptop screen.
- The window's smallest width is about 840 pixels. That is set by the Workspace & outputs (769) and AI handover (724)
  pages, which are outside this issue (for #25).

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: **249 passed, 8 skipped**. `tests/test_review_decision.py` covers:
  - the rules: an eligible version, a change comment, superseded or draft newer versions, a decided, missing or
    unreported version, stale or disconnected, initial states, and `changed`;
  - the Reviews page: the decision bar with blockers and stale; a version changing during confirmation (a newer
    version, or decided elsewhere) records nothing; an unchanged target is recorded on exactly that target; a small
    window;
  - the workbench, against a stand-in Core review server:
    - context and decision in sight at the window's smallest;
    - stale locks the decision, and an inactive workbench decides nothing;
    - Core or the board changing during confirmation records nothing;
    - the decision goes to the loaded version, not the selected one;
    - reload keeps controls and zoom;
    - Ask AI, ResInsight on the geo version under review, and reviewing with neither tool;
  - back to the task in the graph with its selection and viewport, and nothing kept across a study switch.
- With each guard removed in turn, its test fails: the workbench's active check, its recheck (two tests), the
  restored controls, the restored zoom, and the Reviews page's recheck.
- **Live, against real Core**, on a scratch copy of the #25 workspace (SPE9, fluid SPE9_Oil v2, version ID 3):
  - On the copy as made, open change comment #3 blocks approval. Core's workbench agrees: "open "change" comment(s)
    #3".
  - After answering #3 on the copy (Core's `review.answer`, as the modeler), v2 was eligible and Approve unlocked
    with the confirmation text.
  - Then `arsnt review comment fluid 3 … --severity change` recorded comment #5 from another process. Clicking
    Approve recorded nothing ("Open change comment #5 …"), the panel showed Core's blocker, and `arsnt review list`
    still showed v2 waiting.
  - Studio's decide calls were replaced by a recorder for this check, so nothing could reach Core even if a guard
    failed, and none was sent. **No approval or rejection was recorded live:** an AI doesn't act as the human
    approver.
  - At the window's smallest (838 × 687) the decision bar and buttons were in sight. A stale board disabled the
    confirmation and both decisions.
  - The Core workbench servers the run started were all stopped.
- Screenshots:
  - `issue-32/before-reviews.png`: `main`, with Approve enabled despite open change comment #3;
  - `issue-32/after-reviews.png`: the decision bar naming comment #5, with approval blocked;
  - `issue-32/before-workbench.png` and `issue-32/after-workbench-blocked.png`;
  - `issue-32/after-small.png` and `issue-32/after-stale.png`.

  The "Workspace unavailable" badge comes from the scratch copy: its study folders lie outside it.

## Notes

- **For agugun/arsnt#325:** Core's two decision paths disagree. The review workbench (`review_app.decide_version`)
  refuses approval with open change comments and any decision without a QC report. `arsnt review approve`/`reject`
  (`cli.py`) checks neither, and records `qc_report_file_id` NULL. Studio applies the change-comment rule to both
  paths. A Core field or rule saying which is authoritative would let Studio stop restating it.
- **Superseded is Studio's own guard,** not a Core rule. Core would approve an older qc_ready version.
- **Not verified:** a screen reader, and a real ResInsight launch from the workbench, which uses the same call as #58.
- **Docs:** the human review walkthrough and blocker recovery in the User Guide are agugun/arsnt#326's. No guide was
  edited.
