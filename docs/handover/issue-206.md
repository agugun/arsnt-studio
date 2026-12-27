# Studio #206 — direct model QC review navigation (M0A)

Implementation owner: ChatGPT/Codex, `feature/206-direct-model-review`.
Parent: Studio #110, Core agugun/arsnt#446. Studio base
`32dd70371519edd171e5a09ba362483374595b78`; Core source inspected at
`60f00434f94eec69c1654ebb9779edc713cbaf1c` (1.2.1). Studio source version 1.2.0;
Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0.
Core was not installed for this UI test.

## Behavior and evidence

The Study Overview at the top of Workflow shows one explicitly named revision shortcut
when the existing board reports precisely one pending model QC review. Multiple pending models
retain the original explicit list; none is chosen for the engineer. The action refreshes,
checks study and workspace identity, opens the existing QC workbench and selects the exact
revision. It checks again after changing page (which refreshes). It is disabled when stale or
a command is active. Other navigation and initialization review stay unchanged.
This is not a new readiness policy or acceptance control; Core owns the review and decision.
The existing pending projection indicates QC-ready, not engineering acceptance eligibility.

The existing synthetic schema-25 `collaboration_workspace` fixture in tests/conftest.py
has one pending fluid revision ID 102. With a stub of the CLI command and workbench launch,
the test exercises the actual Qt controls: existing route requires two clicks
(overview item, Open QC & Visualization), new route requires one. Both target fluid 102 and
leave its database status QC-ready. No claim of a measured full SPE1 engineering workflow.

## Checks

- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_overview.py -k direct_review`:
  7 passed, 20 deselected (one dependency deprecation warning).
- `git diff --check`: clean.
- Full `QT_QPA_PLATFORM=offscreen python -m pytest -q` started; final outcome to be recorded
  in PR/CI. Real Core integration and Flow execution were not run.

## Next

Independent review and required CI before maintainer merge. Then measure a full engineer-led
SPE1 baseline and iterate on multi-model navigation and consolidated reviews under #110/#446,
without silently accepting components. Protected guides untouched; the Studio user guide should
document the shortcut upon maintainer authorization.

## Conflict resolution — 2026-12-27

Merged Studio main `8c5c055a6a4ea7a622ae11dbeb95e5b77c2693b6` (PR #204) into
the PR head `6979d1b74e1a8419e43b111723e29f14bacf9199`. Only CHANGELOG.md
conflicted; preserved both #206 and #203 entries. No feature code changed in the resolution.
`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_overview.py -k direct_review`:
7 passed, 20 deselected, 1 dependency deprecation warning (11.01 s).
`git diff --cached --check origin/main` passed. Full CI and independent review pending.
