# Studio #276 — automatic fluid QC lifecycle and exact retry

Owner: ChatGPT; branch `feature/276-fluid-auto-qc-retry`. Part of #110, companion
Core agugun/arsnt#624 / PR #625; builds on #273.

- Studio main at final test: `d691adff5fdb23c0b9e72a520ce40a4c9a285360`.
  Rebased changelog and unrelated M4 sources after #275 merged; no M4 edits.
- Core reviewed and used for live synthetic pair: PR #625 commit
  `21a960ab9c3cd399232c826c401c92a4f6b1eea9`, source version 1.2.1.
- Studio source version 1.2.0; Python 3.12, PySide6-Essentials 6.12.1, pytest
  9.2.0, pytest-qt 4.5.0. No installed package claim: source and fixtures
  reconstructed at the pinned commits using the GitHub connector.
- Disposable synthetic SQLite workspaces and existing Core-produced review
  fixtures; status/retry outer envelopes constructed for isolated tests.
  No private study, paths or data used.

## Behavior

Discovery v1 is unchanged and normally supplies captured findings immediately.
If not captured, read the optional declared lifecycle status. Distinguish
pending (unconfirmed, not a running-process claim), failed, older unregistered
capture, stale and not submitted. A capture occurring between reads is only
displayed if the exact receipt and complete discovery inventory agree.
Unsupported/refused lifecycle leaves the existing read-only live review usable.

Show one optional retry action only for compatible Core commands and
retry_allowed status. The exact observed revision ID, report ID and submission
timestamp are passed unchanged. The adapter verifies the returned submission
and opaque receipt identity. No approval or new policy authority. No implicit
registration or retry. The same generation and workspace guards protect the
retry; no duplicate attempt or readiness action while pending. Saved and
unsaved warning drafts block retry; a successful retry refreshes discovery.
Refusal requires explicit refresh because a timed-out operation may already
have committed. Retry remains available with eligible status even if live
findings cannot load.

## Verification

```
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_auto_qc_lifecycle.py tests/test_fluid_auto_review.py tests/test_fluid_review_adapter.py tests/test_fluid_review_workspace.py tests/test_fluid_contextual_preflight.py tests/test_fluid_qc.py
137 passed, 1 warning in 2.79s
```

38 new focused tests; 99 existing regressions, 0 skipped. Warning: anyio pytest
plugin deprecation. Live synthetic adapter probe also passed: construct a
temporary Core schema-27 database using db.init_db, tests.test_fluid_qc_dataset
populate and tests.test_fluid_qc_contract _notebook; submit an imported fluid
revision with models.submit_for_review, simulate a durable failure using
review_registry.record_submission_failure, expose the pinned actual Core CLI
via a temporary `arsnt` wrapper invoking `python -m arsnt.cli` on the Core
source path. Use Studio StudyReader/Connection and _load_review to observe
failed status without DB writes, invoke retry_fluid_auto_qc once, then read
fresh discovery. Verified exact returned receipt, unchanged frozen model
header, read-only discovery DB bytes and no further retry target. This was
a synthetic source-pair CLI probe, not live OPM/field UAT or packaged release.

Core #625 CI/merge, Studio full CI, independent review, packaged pair,
field engineering UAT pending. Next: production acceptance authority and
atomic individual/batch acceptance; no additional approval step introduced.

Docs: User Guide contextual status/retry, Developer Guide adapter/lifecycle,
Test Cases and Troubleshooting amendments planned. Master guide edits and
human review pending owner coordination. Engineering Methods and Command
Reference not affected by Studio changes.
