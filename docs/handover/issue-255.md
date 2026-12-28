# Studio #255 — Contextual draft warning justifications

Owner: ChatGPT/Codex; branch `feature/255-warning-justification-drafts`.
Studio base `24421f936c249605face4f9b6ff0d0906e76d2bc` (merged #254);
Core main at review `9ea657ef7362636b393a4d500596dcc65e971c92` (merged
#598); Core #601 is independent and pending. No new Core/Studio contract
or Core code; uses the existing synthetic Core #581 summary/evidence fixture
from Studio #234, not a fresh live paired capture. Python 3.12,
Studio 1.2.0 editable, PySide6-Essentials 6.12.1, pytest 9.2.0,
pytest-qt 4.5.0.

## Engineering workflow

Select a Core-reported unacknowledged material warning under Review findings,
Inspect evidence, read the raw or curve evidence, then use the Warning
justification tab. The field stays disabled until the exact current
request succeeds through the existing validated evidence worker. Enter a
nonblank rationale and Save draft justification. That action explicitly
confirms a local draft intent only (the warning remains unresolved). The
exact entered text is retained, including surrounding whitespace as captured
by the native editor. One draft per exact scope/finding; saved drafts can
be edited (inspect evidence again following selection changes) or removed.
A saved column and count show the current selection. Unsaved text is
discarded when changing findings; the previously saved rationale remains.
No duplicate save for unchanged text.

The local immutable record binds the exact revision, review, revision and
inventory digests, rule/finding identity and verified evidence references.
Filter/selection changes retain saved drafts only within this one loaded
review; refresh (including the same revision), workspace/target change,
clear or any current evidence refusal clears them. A refusal locks the
draft editor until refresh, conservatively even for transient errors.
Superseded success/error responses cannot enable editing or clear a newer
review. The UI shows that the drafts are not submitted and refresh loses
them. No mandatory warning acknowledgment screen, actor assertion, local
DB/file write, new approval gate, severity recomputation, or change to
existing approvals. `warning_drafts()` is a local immutable tuple only,
not an adapter operation or transport API.

## Verification

Synthetic fixture in `tests/fixtures/fluid-review-v1-synthetic.json.gz`.
Native panel tests cover eligibility affordances (no mandatory, advisory,
pass, missing evidence, incomplete or acknowledged warning), explicit
nonblank save, unchanged text, edit/remove, exact digest/ref binding,
selection/filter lifecycle, stale replies, current refusal and refresh.
A native workspace lifecycle test uses the actual Core-produced fixture
through the validated parser, exercises the worker, and asserts unchanged
SQLite/file-store bytes. Legacy approval/readiness and plot tests are
unmodified except for the expected additional local buttons. No field data.

Offscreen 1240×800 screenshot of actual synthetic material warning: raw/
curve/justification tabs, visible draft column/count, unresolved outcome
and blocker, explanatory note, editable justification and save/remove
actions; inspected locally. No private screenshot committed. Focused run:
`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_review_panel.py
tests/test_fluid_review_workspace.py tests/test_fluid_review_curve.py
tests/test_fluid_review_adapter.py`: 54 passed, 1 dependency deprecation
warning (before final unsaved/unchanged save polish).

Final regression:
`QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid*.py
tests/test_m5_provenance_and_review_gates.py tests/test_review_decision.py
tests/test_readiness.py`: **220 passed, 1 dependency deprecation warning**
in 40.37 seconds, no skips/failures. Broader full local suite and live
paired Core CLI not rerun.

Docs impact: User Guide (contextual review/draft lifecycle), Developer
Guide (identity, worker lifecycle), Test Cases, Troubleshooting (refresh
after refusal), all planned. No original Google Guides/Command Reference
edits. Next: expose Core-owned registered evidence/preflight and authorized
decision transport through separately scoped Core API; only then connect
actual acknowledgment/acceptance. Not a release gate pass; independent
review, full CI and paired engineering UAT remain pending.
