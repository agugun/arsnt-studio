# Handover: Issue #322 — M5: Studio rechecked against Core main with the 1.3.0 approval rules

- **Client:** Claude Code
- **Issue:** #322 (child of #108); on agugun/arsnt#814, agugun/arsnt#815, agugun/arsnt#818 and agugun/arsnt#821
- **Branch:** `feature/322-pair-refresh`

## What changed

- **`tests/fixtures/contract-1-schema-29.json`:** recorded from Core `541eb81` in a new workspace. One new command
  (`review approve-together`); `review readiness` adds `qc_findings`; `review approve` adds `--justify`.
- **`tests/test_justify_and_joint_approval.py`:** the fixture has these now, so the helper removes them to stand for an
  older Core, where it added them before.
- **`SPE1 SPE9 Flow pair` job:** Core pin moves from `9c3d29a` to `541eb81`.
- **`tools/verify-spe-flow-pair.py`, `snapshot`** (used by both pair scripts): closes the connections Core's test
  templates left open in the check's own process, and ignores an **empty** `opm.db-wal`. CI failed once on that file: when
  no other connection is open, SQLite leaves an empty one after a read-only read. The database was identical. A WAL with
  content, the database and every other file are compared as before.
- No change to the app.

## Evidence (local, 2026-12-31, OPM Flow 2026.04, offscreen)

- `tools/verify-spe-flow-pair.py` and `tools/verify-spe-run-pair.py`: exit 0. Studio's reads changed no file.
- Core's `tests/test_spe1_spe9_fluid_verification.py`: 2 passed.
- `real_core` tests: 23 passed, 8 skipped (they need workspaces from the S02 and S04 handovers). Core and Studio both
  have a `tests` folder, so run them file by file with `pytest`; `test_justify_and_joint_approval.py` needs
  `python -m pytest`, and `test_geo_revisions.py` needs Core's checkout on `PYTHONPATH`.
- Full suite without them, in six parallel parts: 1,386 passed, 0 failed.

## Found

- `arsnt runs stop` fails with `AttributeError: module 'os' has no attribute 'pidfd_open'` on uv's standalone Python
  3.12.13. System Python 3.14 and the packaged 3.12.16 have the function. This is Core's to handle.

## Not verified

- A native desktop session, ResInsight, signed packages, engineer UAT and the timing comparison.
