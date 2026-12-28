# Studio #268 — submission-owned fluid review evidence

Owner: ChatGPT (Codex). Branch: `feature/268-automatic-fluid-review`.

- Studio base: `2602eb0dce40c544ba0cad4e3a195a4f19208bbe` (main).
- Core source/contract reviewed: `d894d46ad14216f8aa2f1fe785e37723366e6fb3`
  (main, with merged #615 discovery and read-only preflight).
- Verification environment: Python 3.12, PySide6-Essentials 6.12.1,
  pytest 9.2.0, pytest-qt 4.5.0. Source and required test fixtures retrieved
  from the GitHub connector at the pinned Studio base; no installed Core or
  Studio distribution. Direct Git clone was unavailable (certificate error).
- The existing synthetic Core-captured fixtures and disposable test SQLite
  workspace supply review and preflight evidence; the new outer auto-review
  discovery envelope is a transport stand-in, not a fresh live capture.

## Behavior

On opening/refreshing Review, the worker discovers the exact current submission's
automatic receipt through the declared read-only Core command. It validates the
complete six-scope summary and receipt identity before displaying them. The
explicit Check review readiness action reuses the discovered receipt via
read-only preflight; a refusal never triggers registration. Missing, stale,
unsupported or refused discovery falls back to live findings with explicit
status and the existing explicit registration action. UI generation, workspace
and draft invalidation continue to guard asynchronous replies. No new policy,
DB writes, eligibility, automatic acceptance or human authorization in Studio.

## Evidence

```
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_auto_review.py tests/test_fluid_review_adapter.py tests/test_fluid_review_workspace.py tests/test_fluid_contextual_preflight.py
66 passed, 1 warning in 1.52s
```

25 new focused tests; 41 existing regression tests. Warning: dependency
deprecation from anyio pytest plugin. Initial partial-source run lacked two
fixture files; fetched exact fixtures and reran successfully. No skipped tests.
`python -m compileall -q arsnt_studio` passed on the edited source subset.

Full Studio CI, independent code review, live paired Core/Studio integration,
desktop UAT and field accuracy are not verified by these tests. No new Core
work or issue required. Next: durable failed/pending/retry QC lifecycle in Core
and actual production-policy acceptance authority before individual/batch
acceptance, explicit accepted-baseline adoption and initialization acceptance.

Docs: User Guide, Developer Guide, Test Cases and Troubleshooting amendments
planned; protected master guides not edited, maintainer review still required.
Engineering Methods and Command Reference unchanged.
