# #69: send Core the QC report and submission the decision bar showed

Client: Claude Code, at the maintainer's decision. The independent review is Codex's. Studio `main` `17d8eb0`, Core
`main` `5b5745e` (contract 1, schema 24; Core #336 merged in #337), Ubuntu 26.04.1.

## What changed

**The decision carries what was shown.** Core's workbench returns the version's QC report (`qc_report_file_id`) and
submission time (`qc_ready_at`) in its decision state. Since Core #336 it refuses a decision, in the same transaction
that would record it, when either is no longer the version's.

- **The workbench sends them.** It keeps both from the Core metadata the decision bar was drawn from
  (`_shown_submission`) and sends them with Approve or Reject (`ReviewClient.decide`). A Core that doesn't return them
  gets the old request.
- **Studio's own recheck before sending** compares them too. A version resubmitted after the bar was drawn is
  stopped before anything is sent, even with the same report.
- **When Core refuses**, Studio shows Core's message ("nothing was recorded"), clears the confirmation and reloads the
  version as it is now. It never resends.
- **When Core doesn't answer** (a lost connection, a timeout), Studio doesn't claim nothing was recorded: Core may
  have recorded the decision before the reply was lost. It says it can't tell, reloads the version and the board as
  Core has them, and never resends (`ReviewClientError.refused`).
- **A reload that shows another version state** (a new report, a resubmission, a new blocker) clears the typed
  confirmation, so a confirmation typed for one submission can't approve another. The reason is kept.
- **A board that shows another QC report for the version** than Core's panel disables both decisions. It says
  "Refresh to see what you decide on".

**A version without a QC report allows no decision on either path.** Since Core #336, `arsnt review approve` refuses
it, as the workbench did. The Reviews page showed it only as a note; it now blocks both decisions, like the workbench.
Core's schema already keeps every qc_ready version with a report, so this matters only for an older database.

**Unchanged:** the Reviews page's terminal-command path (`arsnt review approve` decides on the report it prints),
the confirmation words, and who decides.

## Done when

- [x] Studio's decide call carries the report and submission it showed:
  `test_the_decision_carries_the_report_and_submission_shown`, `test_the_client_sends_only_what_it_has`, and
  `test_a_core_without_them_gets_the_old_request` for an older Core.
- [x] A version resubmitted after the decision bar was drawn: nothing is recorded, and Studio says why.
  - Studio's recheck stops it before sending: `test_resubmitted_after_the_panel_was_drawn_is_not_sent`.
  - A change between that recheck and the write: Core refuses, nothing is resent, and the view reloads:
    `test_core_refuses_a_resubmission_after_studios_recheck`, run for both a new report and a new submission.
- [x] The decision bar disables both buttons when the board shows another report:
  `test_the_board_with_another_report_locks_the_decision`.
- [x] From the review: `test_a_reload_after_a_resubmission_asks_for_the_confirmation_again`,
  `test_a_lost_reply_is_not_called_a_refusal`, `test_the_client_tells_a_refusal_from_no_answer`.
- [x] Tests: the stand-in Core server applies Core's rules to the fields, and a resubmission during confirmation is
  refused.

## Checks

- **Suite:** 267 passed, 8 skipped (`QT_QPA_PLATFORM=offscreen`).
- **Each fix removed in turn, and a test fails every time:** the client dropping the report, the client dropping the
  submission, the workbench sending neither, the recheck ignoring the submission, no reload after a refusal, the
  board's report ignored, the board locking Approve only, a reload keeping the typed confirmation, a lost reply
  reported as a refusal, and the client never marking a refusal.
- **Live, against real Core on a scratch copy of the SPE9 workspace** (fluid SPE9_Oil v2, version ID 3):
  - The workbench showed Core's decision state: report 23, submitted 2026-12-14 13:05:51. Studio would send both with
    Approve; the send went to a recorder, so nothing reached Core.
  - The open change comment #3 was answered as the fluid modeler, so Approve could unlock.
  - The fluid modeler took v2 back to draft and resubmitted it with the same report.
  - Approve was then refused by Studio's recheck ("was resubmitted since it was shown"). Nothing was sent. The view
    reloaded with the new submission, and Approve was disabled.
- **Not run live:** Core's own refusal of a decision sent with an old submission. That would mean sending a decision
  as the human reviewer. The stand-in server covers it here, and Core's tests cover it (`tests/test_decision_rules.py`).
- No Core workbench server was left running.

## Limits

- **A submission is identified to the second.** Core stamps `qc_ready_at` to the second. A version taken back to
  draft and resubmitted with the same report within the second it was first submitted has the same report and
  submission, so neither Studio nor Core can tell the two apart. A person can't look at a version that fast, but an
  automated modeler could resubmit that fast. The fix is in Core: a finer submission identity, which needs a schema
  change (proposed in the issue drafted for the review's finding 2).
- **The Reviews page's terminal-command path doesn't see the submission.** Studio runs `arsnt review approve` in a
  hidden terminal and types the confirmation word itself, so the engineer never sees what the command printed. The
  board doesn't read `qc_ready_at`, which isn't among the columns Core's contract lets Studio read. So a resubmission
  with the same report while the dialog is open passes Studio's recheck. The fix needs Core: the command takes the
  report and submission that were shown, and the contract lists `qc_ready_at`. Proposed as follow-up issues (the
  review's finding 2).

## Not done

- Decks keep the #32 behaviour. Studio decides on initial states only through the terminal command, and
  `arsnt review accept-init` decides on the view it prints (Core #336).
