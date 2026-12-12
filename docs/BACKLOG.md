# Development backlog — issue map

Create these issues in agugun/arsnt-studio after the initial source is committed. Do not duplicate an existing issue. The first six tasks are the read-only foundation milestone, not a published release. All later implementation requires maintainer review of the preceding integration gates.

| ID | Title | Dependency | Acceptance criteria |
|---|---|---|---|
| S01 | Verify desktop startup and real ARSNT compatibility | Initial source | Record installed versions and OS; run tests; launch Qt; compare disposable SPE1 study with CLI; verify refresh does not change engineering state; test missing/stale data and workspace access; record blockers. |
| S02 | Stabilize the read-only integration adapter | S01 | Version/schema compatibility checks; safe unsupported-schema failure; consistent task, request and feedback views; compare core inventory and readiness; fixture and real tests. |
| S03 | Add engineering artifact catalog | S02 | Catalog core-linked QC reports, decks, reports and run references; show missing/stale outputs; verify path containment and explicit link opening. |
| S04 | Expose dynamic data requirements and QC findings | S02 | Distinguish loaded data and raw inbox completeness; group actual core findings by modeler; show unknown and not-checked states; no invented requirements. |
| S05 | Expose persistent human–agent collaboration | S02 | Display requests, feedback and pending review accurately; safe continuation prompt; no AI approval impersonation or engineering-state writes in MVP. |
| S06 | Verify read-only foundation release candidate | S03, S04, S05 | SPE1/SPE9 smoke tests; empty/invalid/locked DB cases; GUI regression; compatibility and license review; maintainer approval. |
| S10 | Add interactive data manager | S06 | Import/register/check through supported core operations; explicit actions; preserve audit and provenance. |
| S11 | Add engineering model preparation modules | S10 | Fluid, geological, reservoir and well forms map to existing specifications; QC and versions visible; no duplicated physics. Split into individual modeler issues when scoped. |
| S12 | Add model approval and deck building | S11 | Preserve human approval and initialization gates; version-specific audit and rejection tests. |
| S13 | Add simulation monitoring and ResInsight handoff | S12 | Existing OPM Flow run controls, job state and logs; validated results launch using existing ARSNT interface. |
| S14 | Extend history matching and packaging | S13 | Existing core history-match workflow; platform/installer tests; benchmark verification; dependency/license review. |

## Governance

Use issue-linked branches and pull requests; one AI implementation owner per task. Record actual commands, test results, compatibility and unresolved findings. Do not push to main after bootstrap without explicit maintainer authorization. No changes to ARSNT Core or ResInsight without separate authorization. The proposed CI currently runs backend tests and compilation, not GUI or actual SPE1 integration. Branch protection and a release gate must be configured separately by the maintainer.
