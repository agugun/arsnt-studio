# #71: the Reviews page passes the report and submission it showed to the terminal decision

Client: Claude Code, at the maintainer's decision. The independent review is Codex's. Studio `main` `2b65427`, Core
`main` `31013a6` (contract 1, schema 24; agugun/arsnt#339 merged in agugun/arsnt#340), Ubuntu 26.04.1.

## What changed

The Reviews page records a decision by running `arsnt review approve`/`reject` (or `accept-init`/`reject-init`) in a
hidden terminal, typing the confirmation word itself. The engineer never sees what the command printed. Since
agugun/arsnt#339 the command can be told what the engineer was shown, and refuses before asking for the word, and
again where Core records, if it changed.

- **The board reads the submission.** `collaboration.model_versions` reads `qc_ready_at`, which Core's contract now
  lists. It is part of a model version's evidence (`rd.Eligibility.evidence`: report ID, report hash, submission). A
  resubmission with the same report changes the evidence, so Studio's recheck before sending refuses it, and the
  message names a resubmission.
- **The decision carries what was shown.** `rd.shown(eligibility)` gives `--qc-report` and `--submitted` for a model
  version, and `--view-sha256` for a deck, from what the dialog showed. Both "Confirm" and "Copy terminal command"
  pass them (`review_decision_args(shown=...)`).
- **Only declared options are used.** Additions don't bump Core's contract revision, so a Core from before #339
  answers contract 1 as well. Studio adds an option only when the command's `args` in `arsnt contract --json`
  declare it (`backend.declared`, `docs/studio-contract.md` step 3 in Core). Otherwise the command is as before.
  - If the contract can't be read when the command is only being shown for copying, the command is shown as before.
  - An empty value is never passed.
- **When Core refuses**, Studio shows Core's message, refreshes the board and closes the dialog. It never retries.
  `execute_review_decision` returns None, as for its own recheck.

## After the independent review (Codex, PR #72)

Codex's review and the triage are posted on the pull request.
- **The dialog names what it decides on** (finding 1): the QC report file and submission time, or the view's digest
  (`rd.shown_text`). The board can refresh between looking and opening the dialog; now the engineer sees what the
  decision is bound to.
- **No hidden-terminal decision through a Core that can't be told** (finding 2). If the dialog has something to pass
  and the contract doesn't declare it, `review_decision_command` refuses: update Core, or copy the command. In a
  terminal the engineer sees Core's output before typing the word. A target with nothing shown is unchanged.
- **Copy reads Core's contract again** (finding 3): the copied command is rebuilt on copy (`fresh=True`), so a Core
  upgraded while Studio runs gets the options.
- **A refusal is told from an unknown outcome** (finding 7). Core's answer counts as "not recorded" only when Core
  refused before asking for the word, said "nothing was recorded", or printed "Cancelled."
  (`workbench.nothing_recorded`). A timeout, a crash or a killed process after the word says Studio can't tell, and
  asks the engineer to check the refreshed board.
- **The docstring** (finding 5) no longer claims Core checks a deck's view inside its write transaction: it compares
  before, and the run gate is agugun/arsnt#341.
- **Declined:** finding 4 (a copied command whose config is repointed: the engineer runs it, and Core prints the
  target first) and finding 6 (Core doesn't refuse approving a superseded version: a Core rule question, not this
  issue).

## Done when

- [x] The board reads `qc_ready_at`, and Studio's recheck catches a resubmission with the same report during
  confirmation: `test_a_resubmission_with_the_same_report_gets_no_decision`.
- [x] The terminal decision carries the report and submission (or the view) shown, and Core's refusal is shown, not
  retried: `test_the_reviews_page_passes_the_report_and_submission_shown`, `test_cores_refusal_is_shown_and_not_retried`.
- [x] The copied command carries them too: `test_the_copied_command_carries_what_the_dialog_showed`.
- [x] Against Core's real contract before and after #339 (captured in `tests/fixtures/contract-1-decision-shown.json`),
  the options are used only once declared, never empty, and never on the wrong command:
  `test_the_options_are_used_only_once_core_declares_them`,
  `test_the_shown_options_are_never_passed_empty_or_misplaced`.
- [x] A resubmission between the recheck and the write is refused: live, against real Core (below). The test
  workspace's version tables now have `qc_ready_at`, as Core's do.

## Checks

- **Suite:** 281 passed, 8 skipped (after the review's fixes).
- **Each fix removed in turn, and a test fails every time:** the board missing the submission, `shown` dropping the
  submission, the decision passing nothing, the copied command passing nothing, options used though not declared,
  an empty value passed, and a refusal not refreshing the board. After the review: a Core without the options still
  given a hidden decision, the copy using a cached contract or the preview, the dialog not naming the target, an
  unknown outcome called a refusal, a refusal before the prompt not marked, a traceback trusted.
- **Live, against real Core on a scratch copy of the SPE9 workspace** (fluid SPE9_Oil v2, version ID 3):
  - The open change comment #3 was answered as the fluid modeler, so v2 was eligible.
  - Studio built `review approve fluid 3 --qc-report 23 --submitted 2026-12-14 13:05:51`, the options taken from
    Core's real contract. The dialog named "QC report file 23, submitted 2026-12-14 13:05:51 UTC".
  - Positive control: with the submission unchanged, Core's command reached its confirmation prompt; the terminal
    answered "no" and Core said "Cancelled." (exit 0). A change after Core's prompt wasn't tried live: that would mean
    confirming as the reviewer; Core's tests cover it.
  - The fluid modeler took v2 back to draft and resubmitted it with the same report. Core stamped
    `2026-12-15 06:35:00.786420`.
  - Studio's recheck refused the decision.
  - Core's command, as Studio built it, refused before asking for the confirmation word: "was resubmitted since you
    were shown it … nothing was recorded" (exit 1). It ran in a terminal that would have answered "no" to the prompt,
    so nothing could be recorded either way.
  - `arsnt review list` still lists v2 as waiting.
