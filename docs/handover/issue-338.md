# #338 · Check five direct Workflow evidence routes and track SPE1 action counts

Codex for #110. Studio 1.2.0 from 47f41f8 with the changes through this branch, paired with Core 1.2.1 ab908cd. Python 3.12.14, offscreen PySide6 6.12.1. Disposable public SPE1CASE1.DATA studies with no AI client, plus synthetic Qt fixtures.

From 23dfdf6, QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_productivity_baseline.py passed 9/9. See docs/productivity/spe1-baseline.md for the three check_workflow.py commands. All five pending targets loaded in one action per selected row. Live inventory was nine geological, one rock and three well views. The normal workspace retained Fluid and Geo at qc_ready. Pending deck had zero initialization decisions. Separate fixture-only automatic approvals allowed real Flow 2026.10 to finish and store 54 vectors.

python tools/productivity/tally.py docs/productivity/spe1-actions-direct.csv gives 61 actions. Against tagged 1.2, administrative actions fall 59 to 41 including setup and operations, 48 to 30 excluding them. Modeled interactions only. No measured time improvement.

See the PR checks for the complete suite and package results. No human decisions, timing or release clearance. User Guide navigation and Test Cases review remain with the maintainer. Independent review pending.
