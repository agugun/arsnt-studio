# Studio #234 — Consolidated fluid review adapter

Owner: ChatGPT. Studio base `ee38815598dfd1b182cd67ce0f6689005ddc350f` (#227), Studio source version 1.2.0. Core source version 1.2.1, PR agugun/arsnt#581 head `61b042fa1b6811a816580490e5c697f17a7c9c1c` (tree `80f39435807a47ee467c062627530f7f7e45500f`); pending at implementation. Tested source directly, no paired installed Core/Studio wheel test. Python 3.12, PySide6 Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0.

## Scope and ownership

- `fluid_review_data.py` feature-detects both exact v1 command declarations, validates strict JSON and canonical inventory digest, revision/review ID, ordered six completed captures, rule and finding identities and references. Evidence reads validate the selected scope, exact original canonical JSON bytes, digest, manifest and every pointer. These checks are transport associations, not engineering evaluation, source authentication or freshness.
- `StudyReader.read_fluid_review_summary` / `read_fluid_review_evidence` use the existing verified CLI and workspace-path checks around the read; no database writes and no new approval operation. Old Core lacks capability: refuse optional new reader, existing PVT/readiness path unchanged. No UI is wired in this PR; future UI must call from independent background workers and discard obsolete responses on target change. No M2 workbench or M5 fixtures touched.
- All draft findings remain Core-provided, `engineering_acceptance=not_evaluated`; do not expose approval based on this read.

## Fixture

Core synthetic fluid revision from Core test helpers `tests.test_fluid_qc_dataset.populate/version` and registry-backed `raw_for/_notebook`; no private path/data. Generated actual summary and every selected-scope evidence response by invoking the Core transport functions in a disposable SQLite/file workspace, not inventing payloads. Generator: `tests/fixtures/generate-fluid-review-fixture.py`. Run from exact reviewed Core checkout, PYTHONPATH=. as documented in script. Gzip fixture SHA-256: `e99eba192a5dbc11bca5209813e727994bcef14275cf28762e8afdc7108c55de`. Actual Core CLI subprocess not independently exercised in Studio; adapter subprocess is mocked against real generated responses and a synthetic declared contract.

## Verification

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_review_adapter.py tests/test_fluid_qc.py tests/test_readiness.py
```

69 passed, one anyio pytest plugin deprecation warning, no failures/skips. Actual six scopes and canonical evidence; negative strict JSON/hash/revision/review/manifest/anchor cases, retained mandatory and material findings and diagnostics, absent/unsupported declarations, stale refusal and exact CLI arguments, unchanged database. Full Studio CI, live CLI/GUI integration, field payload performance and engineering UAT pending.

## Documentation impact

Developer Guide (optional adapter, exact digest and feature-detection) and Test Cases (six-scope fixture and negative test evidence) planned; original Google Docs edits blocked pending owner review. User Guide, Engineering Methods and References, Troubleshooting not affected by this internal adapter until UI integration. No protected originals or Command Reference edited.

Next: build a native fluid review findings and evidence panel, use the verified adapter in workers, preserve existing approval guards and older-Core fallback. Coordinate with M2/M5 owners before editing shared workbench/view infrastructure.
