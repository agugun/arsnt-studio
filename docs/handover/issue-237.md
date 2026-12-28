# Studio #237 — Native consolidated fluid review panel

Owner: ChatGPT. Studio base `ee38815598dfd1b182cd67ce0f6689005ddc350f`, source 1.2.0. Core synthetic smoke uses Core #581 head `61b042fa1b6811a816580490e5c697f17a7c9c1c`, source 1.2.1, fixture prepared by pending Studio #236 head `5323ff4f9904611fb9e6c1a732fd8a3432151944`. Python 3.12, PySide6 Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0. Source checkouts, no installed paired wheel test.

## Implementation and boundaries

`arsnt_studio.fluid_review_panel.FluidReviewPanel` receives a previously validated summary from a future controller. Native virtualized table, scope/outcome filtering, initial focus on Core-reported blockers, visible totals for mandatory failures, material warnings and not-evaluated findings. When no blockers, display all. Exact rule descriptions, category, severity, outcome, reasons, finding and evidence refs. All text is plain text. Recorded scope count is not a QC pass; engineering acceptance not evaluated remains visible.

Evidence inspection emits immutable `EvidenceRequest` with generation, revision/review/fingerprint, inventory/finding digest, scope, rule and exact references. Future controller validates summary, uses #236 adapter off-thread and prepares selected finding detail as text. `set_evidence_result` accepts only pending exact request; selection/filter/refresh/clear invalidates stale success or error. No Core calls, full evidence parsing, engineering rules, DB writes or approval action inside widget.

Standalone panel only; no existing FluidStoredView, shared workbench, adapter, or compatibility edits. Does not require #236 for unit tests or merging. No production UI activation until worker/controller integration and paired checks.

## Verification

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_review_panel.py tests/test_fluid_qc.py tests/test_readiness.py
```

48 passed, one anyio pytest plugin deprecation warning; no skips/failures on final run. Initial selection-order failures corrected by using selectionChanged plus selectedRows; final suite passed. Presentation-only synthetic payload tests for filter behavior, distinct warnings, exact evidence request IDs, stale success/error, refresh/clear, refused acceptance and read-only evidence. Existing fluid/readiness test suites included.

Additional offscreen screenshot smoke with actual six-scope synthetic Core fixture from #236 (not duplicated in this branch): 74 total findings, initial eight blockers (4 mandatory failures, 4 material warnings), 5 not evaluated. Screenshot `docs/screens/fluid-consolidated-review-synthetic.png` shows standalone native panel, not live paired workspace. No real field data or private paths. Inspected visual rendering. Full CI/live paired CLI and GUI integration/engineering UAT pending.

## Documentation impact

User Guide / fluid review workspace, Developer Guide / native panel and evidence lifecycle, and Test Cases / offscreen focus/selection and stale tests planned; original edits blocked pending owner authorization; no public workflow change prior to integration. Engineering Methods and References and Troubleshooting unchanged at this stage. No Google Docs or protected Command Reference edited.

Next: wire #236 reader into independent background worker/controller with exact request context, bounded prepared evidence text and conditional capability fallback, then mount the native panel in the fluid workspace. Coordinate shared workbench touchpoints with M2 owner.
