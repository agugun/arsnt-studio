# #337 · Open pending Fluid, Geological, Rock and Well QA/QC from Workflow

Codex for #110. Studio 1.2.0 from 47f41f8 with the changes through this branch, paired with Core 1.2.1 ab908cd. Python 3.12.14, offscreen PySide6 6.12.1. Disposable public SPE1CASE1.DATA studies with no AI client, plus synthetic Qt fixtures.

Uses existing pending model IDs and report fingerprints. Multiple pending revisions require selection. Revalidate before and after entering QC. Fluid loads stored PVT directly, the others open the live review workbench. Existing adopted results and Reviews remain available.

QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_workflow_models.py passed 7/7. Separate SPE1 navigation probe reached Fluid approval controls and Geological (9), Rock (1) and Well (3) views. Components pending normal human review, with a separate disposable study using automatic geological setup for Rock and Well. No decision submitted.

See the PR checks for the complete suite and package results. No human decisions, timing or release clearance. User Guide navigation and Test Cases review remain with the maintainer. Independent review pending.
