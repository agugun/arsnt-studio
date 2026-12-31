# Handover: Issue #318 — Justify material warnings, and approve several models together

- **Client:** Claude Code
- **Issue:** #318 (child of #110); on agugun/arsnt#814 and agugun/arsnt#815
- **Branch:** `feature/318-justify-and-approve-together`

## What changed

- **`warning_justifications.py`:** the findings Core lists (`review readiness`, `qc_findings`; the workbench's decision state) and a field for each that Core says needs a justification. Studio classes nothing.
- **Reviews page, Approve:** the form is in the decision dialog. Confirm and Copy stay locked until it is complete. Rejecting asks for none.
- **Reviews page, Approve together…** (`joint_approval.py`): two or more waiting versions, one confirmation. Core records all or none.
- **Workbench decision panel:** the same form; approval is locked when Core can't read the findings.
- **Binding:** each version goes with the QC report and submission shown. The study is read again before recording, and Core checks both once more.
- **Older Core:** a single approval is as before. Approve together says Core needs an update.

## Evidence (local, 2026-12-31, offscreen)

- `tests/test_justify_and_joint_approval.py`: 24 with stand-ins, and 3 marked `real_core` that passed against the Core branch of agugun/arsnt#815: joint approval (refused without a justification, then both recorded), the dialog, and Core's own workbench server.
- Full suite in six parallel parts, no Core installed: 1382 passed, 30 skipped, 0 failed.

## Not verified

- A native desktop session, and engineer UAT.
- `tests/fixtures/contract-1-schema-29.json` is not refreshed: it is recorded from Core's `main`, which doesn't have the two pull requests yet. The tests add the new declarations to it.

## Next

- Refresh the contract fixture and `docs/COMPATIBILITY.md` once both Core pull requests are merged.
- Move the CI Core pins to that commit, so that the three `real_core` tests run there instead of skipping.
