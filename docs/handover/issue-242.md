# Studio #242 — M0A native fluid review integration

Owner: Codex/ChatGPT; branch `feature/242-fluid-review-workspace`.
Studio base: `1180841ce5b9fb51134d172790bd90b2ee659b36` (merged #238).
Core paired revision: `c9c63dbaae93184883063d29d0f0af052a25a563` (includes merged #581).
Python 3.12; Studio 1.2.0 editable, PySide6-Essentials/shiboken6 6.12.1,
pytest 9.2.0, pytest-qt 4.5.0; live Core source via CLI wrapper, Plotly 7.3.0,
mcp 2.4.1, NumPy 2.3.5, SciPy 1.17.0.

## Review workflow

Open a stored fluid revision in the existing native QA/QC workspace, then
select **Review findings**. The summary is loaded on entry, not on every tab
switch. The engineer sees Core-reported blockers first, can filter by scope
and outcome, and can retrieve the exact selected finding evidence. The
review has its own snapshot and refresh action; it does not update the
stored PVT plots, which remain separately refreshable. Identity digests
are in the review context tooltip. Evidence excerpts are bounded at 6000
characters per anchor and explicitly labelled when truncated; the complete
scope evidence remains accessible through the Core CLI.

No extra approvals, writes, rule re-evaluation or AI requirement. Core
owns the engineering decision. Both summary and evidence use independent
background readers; changing revision/workspace or refreshing invalidates
late replies, and changing finding/filter invalidates the pending evidence.
Unsupported Core and refused/stale evidence are explicit.

## Verification

- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_review_workspace.py tests/test_fluid_review_panel.py tests/test_fluid_review_adapter.py tests/test_fluid_qc.py tests/test_fluid_lab.py tests/test_fluid_lab_pressure.py tests/test_fluid_readiness.py tests/test_fluid_special.py`: **122 passed**, no skips, one third-party pytest deprecation warning.
- Live Core smoke: from the pinned Core checkout, create a temporary Config
  and initialize the database using `db.init_db`; create inbox/qc folders;
  use `tests.test_fluid_qc_dataset.version/populate`,
  `tests.test_fluid_qc_contract._notebook/_toml` and
  `tests.test_fluid_lab_policy_preview.raw_for`. With `arsnt` on PATH as a
  wrapper around the pinned Core's `arsnt.cli:main`, run Studio offscreen;
  load revision 1, enter Review findings, wait for summary, inspect the
  first blocker and verify the anchor in the displayed evidence.
  Observed stored PVT rows, 6/6 scopes, 74 findings, 8 blockers (4 mandatory
  failures and 4 material warnings), 5 not evaluated, successful anchored
  evidence. Database and each file-store file SHA-256 unchanged. This is
  synthetic data, not a simulation or field-model accuracy test.
- Full command `QT_QPA_PLATFORM=offscreen python -m pytest -q` started
  locally; still incomplete at handover (no failures reported through
  the initial 145 tests). CI must complete it against the final commit.
  No release/UAT claim.

Docs impact: User Guide (contextual review and refresh); Developer Guide
(worker identity/lifecycle); Test and Troubleshooting Guides (unsupported,
stale response and separate snapshot). No canonical Google Docs edits.
Independent review pending; next step is CI and independent review before
maintainer merge, then implement the Core-owned acceptance/readiness
workflow in a separate issue. SPE1 end-to-end engineer acceptance/UAT and
the release gates remain open.
