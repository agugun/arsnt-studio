# Studio #212 — Unified engineering model review dashboard

Owner: ChatGPT/Codex. Branch `feature/212-engineering-review-dashboard`.
Parent Studio #110 / Core agugun/arsnt#446. Studio base:
`49c5a402c364a1e8548fe1a581222a8a506714da` (Studio 1.2.0 source).
Core contract source reviewed at `efd545031570963c3b8985545a4e45c3860c7404`
(Core 1.2.1 source). No Core install or modification.

## Scope

The Overview groups linked revisions by Geological, Fluid, Rock (Core res) and Well.
It reuses the model_versions projection already read for Reviews, with no additional
SQL or CLI invocation, and shows exact revision IDs, recorded status, and report presence.
An empty group says no linked revision; an unavailable projection says unknown.
Recorded approved status is not engineering eligibility or the adopted case baseline;
recorded QC report presence does not establish report integrity, completeness or a pass.
No new acceptance control, automatic QC, case switch, or initialization change.

The #206 one-pending shortcut remains. When multiple revisions are pending each gets
an explicit Open QA/QC action, including different revisions of the same model.
Actions capture the exact study, workspace and revision and recheck the pending
projection before and after switching to the existing QC workbench. A changed or
disappeared target never redirects to another model. Stale and busy boards disable
the controls; unchanged periodic board refreshes keep the table and its buttons.

## Validation

Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0.
Synthetic schema-25 collaboration_workspace fixture (tests/conftest.py); no real
study or Flow. Test adds a second pending fluid revision, compares existing approved
and draft records, tests missing components, chooses both exact targets with a
stub workbench, and verifies no approval writes. Test checks stale/busy and a
revision approved concurrently, and unchanged timer refresh preserves the button.

- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_overview.py -k 'dashboard or direct_review'`:
  10 passed, 20 deselected, 1 dependency deprecation warning (49.33 s).
- `git diff --check`: clean.
- Broader backend/overview regression started; outcome to be recorded on PR when available.
  Full required CI and independent review pending.

No live Core/Flow execution, real reservoir accuracy verification, or full SPE1 UAT.
Protected guides untouched; update Studio user guide after maintainer authorization.

Next: authoritative Core readiness/eligibility and warning evidence displayed in the
same revision context; consolidated acceptance remains blocked until Core atomic
transaction and policy enforcement are implemented and tested.

## CI small-window fix — 2026-12-27

PR #213 source-archive job 161021403820 reported 2 failed, 860 passed,
22 skipped: the two existing small-window tests exceeded the 700-pixel
minimum-height requirement (728 in CI, reproduced locally at 740).
Wrapped the entire Study Overview in a resizable, scrollable viewport
so the dashboard's contents no longer impose the minimum window height on
other tabs. Approval and review state logic unchanged. Added a regression
that constrains the viewport, scrolls to the details and returns to the
review shortcut. Existing small-window tests were not weakened.

`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_review_decision.py tests/test_overview.py -k 'small_window or keeps_the_context or dashboard or direct_review'`:
13 passed, 84 deselected, 1 dependency deprecation warning (98.29 s).
Full CI rerun pending.

## Conflict resolution after #210 / #211

Merged main `8e5bab14275ce91c2ac006c33e646d2e52ce5b5b` into PR head
`f7ceedeccd94b35c52c009183a001db785964a3e`. The only conflict was
CHANGELOG.md; retained #212, #209 and #208. No feature code altered.
`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_review_decision.py tests/test_overview.py -k 'small_window or keeps_the_context or dashboard or direct_review'`:
13 passed, 84 deselected, 1 dependency deprecation warning (112.68 s).
`git diff --cached --check origin/main`: clean. Full CI pending.
