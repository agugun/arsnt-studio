# #336 · Open pending initialization evidence directly from Workflow

Codex for #110. Studio 1.2.0 from 47f41f8 with the changes through this branch, paired with Core 1.2.1 ab908cd. Python 3.12.14, offscreen PySide6 6.12.1. Disposable public SPE1CASE1.DATA studies with no AI client, plus synthetic Qt fixtures.

Workflow uses the existing pending deck projection and checks the study, connection, deck and view digest on refresh and after entering QC. Multiple pending decks require a choice. A distinct adopted deck remains accessible.

QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_workflow_init.py passed 4/4. On SPE1 with fixture components automatically approved and automation disabled before deck build, reopened Studio on the waiting deck. Workflow → deck → Inspect Init & FIP QA/QC opened the bound acceptance dialog, dismissed without submission.

See the PR checks for the complete suite and package results. No human decisions, timing or release clearance. User Guide navigation and Test Cases review remain with the maintainer. Independent review pending.
