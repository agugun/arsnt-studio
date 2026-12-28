# #262 — contextual fluid review readiness

Owner: ChatGPT. M0A / #110; depends on merged #261. Studio base
`cebccf3` (1.2.0); reference Core `8ad880b` (1.2.1, additive contract
gates after #605). Python 3.12, PySide6-Essentials 6.12.1, pytest 9.2.0,
pytest-qt 4.5.0.

## Engineer-facing behavior

In the existing stored Fluid Review workspace, select **Check review
readiness**. No extra screen or required review-queue visit. This is an
explicit optional action: it registers an immutable *draft* evidence
receipt through Core, then reads Core preflight using only saved drafts.
Merely opening, browsing, selecting evidence or saving a local warning
draft does not invoke registration. Unsaved justification edits disable
the action until saved or discarded. All blockers stay unresolved,
including a material warning with a saved draft. The separate existing
legacy guard and receipt identity are visible. The status says engineering
acceptance is not evaluated; no new approval, policy, direct DB writer,
automatic registration from browsing or change to legacy acceptance.

Worker results are bound to a review generation, saved draft state and
workspace; refresh, clear, a target change, saved/unsaved draft changes
and current evidence refusal discard obsolete findings. An already
started registration can finish even if its result is discarded; the
receipt may remain a valid historical draft. No second explicit preflight
starts while the first is pending. Failed or unsupported operations retain
the existing review workspace and saved drafts; refresh before retry.
A repointed workspace invalidates the view. Core still owns all evidence,
policy, calculations and engineering decisions. The visible engineering
descriptions are looked up only by exact Core scope/rule/finding identity
from the displayed inventory.

## Verification

Synthetic Qt lifecycle tests use the actual Core fixture from #259 and
the actual summary/evidence fixture from #234, with a presentation-only
stub of the verified adapter bound to the displayed review identity.
No live simulator or actual approval is exercised by those tests.

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_contextual_preflight.py tests/test_fluid_review_workspace.py tests/test_fluid_review_panel.py tests/test_fluid_preflight_adapter.py tests/test_fluid_review_adapter.py
```

**87 passed, 0 skipped, 1 dependency deprecation warning** (anyio/pytest).
10 new contextual tests. The offscreen 1120x800 Qt layout was inspected
using the actual captured no-intents Core response: primary action and
status visible, blocker list scrolls, evidence and findings remain in the
existing workspace. No live native desktop/field-model UAT claim.

Full Studio suite started; CI and independent review required before
merge. The #259 actual Core–Studio synthetic transport smoke remains
previous-commit evidence; it was not repeated here. No production policy
catalog, automatic structured QC, individual/batch acceptance, baseline
adoption or initialization reuse implemented. M0A and release gates open.

Docs planned: User Guide (optional contextual readiness and no approval),
Developer Guide (worker freshness and exact drafts), Troubleshooting
(unsupported Core, stale evidence/refusal), Test Cases (Qt synthetic
workflow). No original guide or protected Command Reference edits.
