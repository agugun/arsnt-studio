# Handover: Issue #320 — Lock Approve when a failed mandatory check blocks it

- **Client:** Claude Code
- **Issue:** #320 (child of #110); on agugun/arsnt#818, after #318
- **Branch:** `feature/320-mandatory-blocks`, on top of `feature/318-justify-and-approve-together`

## What changed

- **`warning_justifications.py`:** a finding Core marks `blocks_approval` keeps Approve locked, and says so. The decision dialog, Approve together and the workbench panel all use this form. Rejecting stays possible.
- **An older Core** marks nothing, and nothing changes. Studio decides nothing from the class alone.

## Evidence (local, 2026-12-31, offscreen)

- `tests/test_justify_and_joint_approval.py`: 28 with stand-ins, and 4 marked `real_core` that passed against the Core branch of agugun/arsnt#818.
- Full suite in six parallel parts, no Core installed: 1386 passed, 31 skipped, 0 failed.

## Not verified

- A native desktop session, and engineer UAT.
