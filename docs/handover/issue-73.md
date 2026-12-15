# #73: a deck whose acceptance is no longer its own waits again on the board

Client: Claude Code, at the maintainer's decision. The independent review is Codex's. Studio `main` `d8c1acc`, Core
`main` `402f968` (contract 1; `arsnt review list --json` from agugun/arsnt#347, merged in agugun/arsnt#348),
Ubuntu 26.04.1.

## What changed

Studio's board read `init_reviews` itself and listed only decks with no initial-state decision. Since agugun/arsnt#341
Core's run gate refuses a deck whose acceptance is no longer its own: its view made again with other results, its
files or Flow options changed, its view gone. The board still showed such a deck as accepted, and Studio's
decision rules blocked a new decision because one existed.

- **Core is asked.** Only Core can tell whether an acceptance is still the deck's: it hashes the deck's files and
  compares the view's record of what it was made from. `collaboration.read_reviews` now also returns the study's
  `accepted_decks` (latest decision `accepted`). `StudyReader.waiting_again` runs `arsnt review list --json` and keeps
  the decks it lists with a `since`. Those decks join `pending_decks` with `since` (why) and `was` (who accepted).
- **Only once declared.** Studio asks only when Core's contract declares `review list` with `--json`
  (`backend.declared`). An older Core, or one that fails or times out, leaves the board as before #73. The error is
  kept in `StudyReader.waiting_error`, and the board is not marked stale for it.
- **Not on every refresh.** The command takes 0.6 to 0.9 s on a workspace with two studies. Studio reuses Core's last
  answer while a fingerprint is unchanged and for at most `WAITING_TTL` (60 s). The fingerprint covers the accepted
  decks' latest decisions, their main files, every study's spec (Flow options), and the size and time of each file in
  their deck folders and view folders. It reads only tables the contract lets Studio read (`decks`, `files`,
  `studies`), not `deck_files`, so a file registered for a deck outside its main file's folder is seen only after
  the TTL. The fingerprint decides only when to ask; whether a deck waits is always Core's answer.
- **Fresh before a decision.** The recheck before recording (`_recheck_decision`) passes `fresh_core=True`: Core's
  contract and its list are read again, whatever the cache says.
- **The board says why and what next.** The Reviews table shows "Waiting again". The overview says who accepted the
  deck, what changed since, and the next step. The deck's links on the workflow graph say what changed.
- **The decision follows Core's rule.** Core records a new decision only on a view that is the deck's
  (`init_review._ready`): when the only change is that the view was made again (Core's `REMADE` reason), the
  decision is offered. For any other reason it is blocked with Core's next step: make the view again
  (`arsnt deck init N`), look at it, then accept.

## After the independent review (Codex, PR #74)

Codex's review and the triage are posted on the pull request.
- **No wording match** (findings 1, 8). Studio no longer compares Core's reason with `REMADE`: that reason didn't
  establish that Core would record a decision (a view made again, then the Flow options changed, is still `REMADE`
  and still refused). Core's rows will say so (`decidable`, `next`: agugun/arsnt#349, which also closes the window
  between `_ready` and `_record`, finding 4). Studio blocks the decision with Core's `next` when `decidable` is false.
  An earlier Core doesn't say, so the decision is offered and Core's refusal, if any, is shown, with nothing recorded.
  The next step names both cases.
- **A failure is shown, not hidden** (finding 2). When Core runs and fails, times out or answers without `decks`, the
  snapshot raises: the board keeps what it showed and is marked stale with the reason. Core isn't asked again for
  `WAITING_RETRY` (15 s), unless a decision is being recorded. No `arsnt` on PATH, or a contract that can't be read, is
  treated as an older Core: Studio reads the board without Core's program.
- **Only this workspace** (finding 3). Before asking, Studio checks the config still points at the workspace it
  connected to (as `_verified_cli` does), and runs the `arsnt` that `_verified_cli` checked.
- **Only declared columns** (finding 5). Of `init_reviews`, only `deck_id` is read: Studio asks about the study's
  validated decks with any decision, and the fingerprint counts each deck's decisions.
- **Fingerprint** (finding 6). Symlinked folders are followed, a folder reached twice is walked once.
  `deck_files` isn't in the contract's reads, so a run file registered outside the main file's folder is seen only
  after `WAITING_TTL`.
- **Refresh cost** (finding 7). The scan stops after `WAITING_SCAN` (5000) files; past it, `WAITING_TTL` decides. The
  command's timeout is 30 s, and a failure waits `WAITING_RETRY`. Running the command off the screen's thread is left
  out.
- **Test claim** (finding 9). Recording is tested with a stand-in for Core's terminal: Studio sends the decision with
  the view's digest. That Core records it is Core's tests' (agugun/arsnt#341, #346). Recording a real acceptance live
  would be an AI making a human decision.

## After the follow-up review (Codex, PR #74)

Codex reviewed the fixes and found eight more. The review and the triage are posted on the pull request.
- **Core's contract is read again each time Core is asked** (finding 2), so a Core upgraded in place isn't run before
  its contract is checked. That is only when Core's last answer is out of date. An older Core's answer (not declared)
  is kept like any other, so its contract isn't read on every refresh.
- **Only no `arsnt` on PATH means a read-only board** (finding 3). A contract that fails or can't be read marks the
  board stale, like any failure.
- **Every row needs an `id` and a `since` key** (finding 4), or the answer is a failure.
- **The config is checked again after Core answers** (finding 5), and the answer is discarded if it changed. Core's
  contract check refuses a config repointed before. Studio's own earlier check was redundant and is gone.
- **The retry wait is timed from the failure** (finding 6), not from the ask, so a timeout doesn't use it up.
- **A symlinked main deck file** (finding 7): the real file's folder is scanned too.
- **The scan cap counts every folder and entry** (finding 8). One very large folder is still listed whole before the
  count is checked.
- **Core's race** (finding 1): a concurrent rejection can be overwritten between `_ready` and `_record`; added to
  agugun/arsnt#349.
- **Tests**: the developer's installed `arsnt` never answers a test (`no_installed_core` in `tests/conftest.py`): a
  test that wants Core gives its own stand-in.

## Done when

- [x] The board lists such a deck and why: `test_a_deck_accepted_no_longer_its_own_waits_again_and_can_be_decided`,
  live below.
- [x] Its decision is offered, and sent to Core with the view shown (same test). Blocked with Core's next step when
  Core says it refuses: `test_a_deck_core_says_it_refuses_shows_cores_next_step_and_gets_no_decision`. A deck Core no
  longer lists by the recheck gets no decision: `test_a_deck_core_no_longer_lists_gets_no_decision`.
- [x] An older Core's board, or one read without Core's program, is unchanged:
  `test_an_older_core_or_none_leaves_the_board_as_before`, against Core's real contracts before and after
  agugun/arsnt#347 (`tests/fixtures/contract-1-current.json`, `contract-1-review-list.json`).
- [x] Core failing keeps the board it showed, marked stale:
  `test_core_failing_keeps_the_board_it_showed_and_marks_it_stale`; a repointed config isn't asked:
  `test_a_repointed_config_is_not_asked_about_this_workspace`; only `init_reviews.deck_id` is read:
  `test_studio_reads_only_the_init_reviews_column_the_contract_declares`.
- [x] Core is asked again only when something it checks may have changed, and at least every 60 s:
  `test_core_is_asked_again_only_when_something_it_checks_may_have_changed`,
  `test_the_fingerprint_follows_symlinked_includes_and_stops_at_its_cap`,
  `test_the_fingerprint_follows_a_symlinked_main_file_and_counts_every_entry`; a config repointed while Core runs
  discards its answer: `test_a_config_repointed_while_core_runs_discards_its_answer`.

## Checks

- Removing each fix in turn: a test failed for all 18 removals, all 24 after the review, and all 11 after the follow-up.
- Full suite: 296 passed, 8 skipped.
- **Live, against real Core** (`402f968`), through `StudyReader.snapshot` and the decision rules, on scratch
  workspaces:
  - SPE9, deck 2, accepted automatically before #341. As accepted: nothing waiting (0.97 s; a second read reused
    Core's answer, 0.00 s). View changed to other results: deck 2 waiting again, "its initialisation view was made
    again, with other results", decision offered (0.72 s). View restored: nothing waiting.
  - SPE1, a new workspace whose deck Core accepted automatically (approval disabled) after #341. The study's Flow
    options changed: deck 1 waiting again, "its study's Flow options changed (none -> --enable-tuning=true)". Its deck
    file edited: "its deck file changed". Each restore cleared it. (Before the review the decision was blocked here
    by Studio's wording match; it is now offered, and Core refuses it until agugun/arsnt#349 says so first.)

No human decision was recorded by an AI: the acceptances were Core's automatic ones, and recording a decision was
tested with a stand-in for Core's terminal.

## Docs

None: the guides don't describe the Reviews board's deck list.
