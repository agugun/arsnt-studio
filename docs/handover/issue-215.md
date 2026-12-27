# Studio #215 — Exact component readiness inspection

Owner: ChatGPT/Codex; branch `feature/215-core-review-readiness`. Parent #110 /
agugun/arsnt#446. Studio base `63f769e1496a0c7c015f3857d87c720ca1ada877`
(1.2.0 source), Core contract inspected at
`79b1dc57c3d43713d20c3f752f0436c1f93b14e8` (1.2.1 source).
Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0.
Core not installed locally; contract and CLI source reviewed.

## Scope

An optional Check action on each pending engineering revision invokes the declared
read-only Core `review readiness` command on a background worker using an isolated
StudyReader. Report ID and submission are passed when recorded and declared.
Response identity, registered report hash and open change comment IDs must match
the observed revision. A failed guard is valid data, not a transport failure.
Separate status/message for existing guards and engineering acceptance; Core
currently says not evaluated for the latter. Missing command, malformed JSON,
refusal or timeout produce unavailable rather than a fabricated pass.
No approval action or eligibility rule added or changed; no baseline or initialization
changes. Existing one-click QA/QC navigation stays available while checking.

Result is a point-in-time observation, not live file validity: the board is re-read
on completion; study, config scope, report/submission and recorded comments must
still match. Generation and stale-board checks suppress late results. No polling
of readiness on each refresh. Only one current check is active at a time.
Core will revalidate on any actual decision.

## Tests

Synthetic schema-25 collaboration_workspace fixture; mocked Core response and CLI
transport, no private data or Flow.

- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_readiness.py tests/test_overview.py -k readiness`:
  12 passed, 31 deselected, 1 dependency deprecation warning (6.95s).
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_review_decision.py tests/test_overview.py -k 'small_window or keeps_the_context'`:
  3 passed, 96 deselected, 1 dependency deprecation warning (11.85s).
- `python -m compileall -q arsnt_studio` and `git diff --check`: clean.
- Full CI and independent review pending; no live Core/Flow or full SPE1 UAT.

Docs: Studio user guide should document the optional inspection after maintainer
authorization. Protected guides untouched.
Next: Core-owned versioned engineering acceptance eligibility and warning evidence
under #439/#446, followed by atomic acceptance and explicit baseline adoption.

## Merge conflict resolution

Merged Studio main `2674bb4412eb73fdee94354bd0eb6bc091ae16d9` (#217) into
PR head `5507dc0cf0ed64ec5bb35f3164b8a5e7353b7e82`. Only CHANGELOG.md
conflicted; retained both #215 and #216 entries. No feature code changed.
Post-merge checks:
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_readiness.py tests/test_overview.py tests/test_review_decision.py -k 'readiness or small_window or keeps_the_context'`: 15 passed, 94 deselected (16.82s).
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_cross_repo_contract.py`: 71 passed (0.65s).
- One dependency deprecation warning per run; diff check against main clean.
Full CI pending.
