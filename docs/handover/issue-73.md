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

## For the review

- **Matching Core's sentence.** `rd.REMADE` is Core's `init_review.REMADE` text, which the contract doesn't declare.
  If Core rewords it, every deck waiting again is blocked with "make the view again" until Studio is updated. Making
  the view again makes the deck's reason `REMADE`, so the advice stays usable, but a decision on a remade view would
  be blocked. A `next` field (or a reason code) in Core's rows would remove the coupling: a possible Core follow-up.
- **Cache.** A change the fingerprint can't see waits up to 60 s on the board. The recheck before a decision always
  asks Core.

## Done when

- [x] The board lists such a deck and why: `test_a_deck_accepted_no_longer_its_own_waits_again_and_can_be_decided`,
  live below.
- [x] Its decision is offered, and Core records it: offered when the view was made again (same test; the recorder
  stands in for Core's terminal, as in the other decision tests). Blocked with the next step otherwise, as Core refuses
  it: `test_a_deck_whose_files_changed_is_told_to_make_its_view_again_first`. A deck Core no longer lists by the
  recheck gets no decision: `test_a_deck_core_no_longer_lists_gets_no_decision`.
- [x] An older Core's board is unchanged, and so is the board when Core fails:
  `test_an_older_core_or_one_that_fails_leaves_the_board_as_before`, against Core's real contracts before and after
  agugun/arsnt#347 (`tests/fixtures/contract-1-current.json`, `contract-1-review-list.json`).
- [x] Core is asked again only when something it checks may have changed, and at least every 60 s:
  `test_core_is_asked_again_only_when_something_it_checks_may_have_changed`.

## Checks

- Removing each fix in turn: a test failed for all 18 removals.
- Full suite: 286 passed, 8 skipped.
- **Live, against real Core** (`402f968`), through `StudyReader.snapshot` and the decision rules, on scratch
  workspaces:
  - SPE9, deck 2, accepted automatically before #341. As accepted: nothing waiting (0.97 s; a second read reused
    Core's answer, 0.00 s). View changed to other results: deck 2 waiting again, "its initialisation view was made
    again, with other results", decision offered (0.72 s). View restored: nothing waiting.
  - SPE1, a new workspace whose deck Core accepted automatically (approval disabled) after #341. The study's Flow
    options changed: deck 1 waiting again, "its study's Flow options changed (none -> --enable-tuning=true)",
    decision blocked with "make its initialisation view again (`arsnt deck init 1`)…". Restored: nothing waiting.
    Its deck file edited: "its deck file changed", blocked the same way. Restored: nothing waiting.

No human decision was recorded by an AI: the acceptances were Core's automatic ones, and recording a decision was
tested with a stand-in for Core's terminal.

## Docs

None: the guides don't describe the Reviews board's deck list.
