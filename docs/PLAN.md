# Independent ARSNT Studio plan — replaces ResInsight fork plan

## Architecture decision

Python 3.11+ / PySide6 Qt Widgets, local-first, independent repository. ARSNT agents via external clients and MCP, ARSNT Core via supported Python or CLI interfaces, OPM Flow for simulation, ResInsight for post-processing. Studio owns presentation and local user preferences only. Backend remains the source of truth. Initial test target Ubuntu or WSLg; Windows native packaging is deferred. GPL-3.0-or-later proposed, dependency and redistribution review required.

## Tasks and acceptance gates

| ID | Status | Work | Acceptance criteria |
|---|---|---|---|
| S00 | Bootstrap | Establish independent starter and record source baseline | Package files and documented source commit exist; no core changes |
| S01 | Accepted in PR #15 | Real backend compatibility and GUI smoke test | Installed version recorded; Qt opens; disposable SPE1 board matches CLI; board refresh and external document opening work; no unintended DB changes |
| S02 | Accepted in PR #16 | Stable read integration | Schema compatibility check; match study/requests/feedback and readiness to core; fixtures plus real test; old schema fails safely |
| S03 | Accepted in PR #17 | Artifact catalog | Core-linked model QC, deck, report and run artifact references; missing/stale files labeled; paths and URLs validated; no invented artifacts |
| S04 | Accepted in PR #18 | Data requirements | Loaded inventory separated from inbox check; data issues grouped by modeler; clear unknown/not checked state; no engineering rule duplication |
| S05 | Accepted in PR #19 | Human–agent collaboration | Open feedback, pending review and agent requests accurately represented; handover and explicit human-only actions preserve approval checks |
| S06 | Awaiting release review and approval | First read-only release | SPE1 and SPE9 smoke test; empty, invalid and locked workspace handling; version compatibility docs; GUI regression and review |
| S10 | Proposed | Manual data manager | Register/import/check through Core; explicit action; existing provenance and audit preserved |
| S11 | Proposed | Model preparation | Fluid, geo, reservoir and well module forms map to supported specifications; no calculation duplicated; QC and model versions visible |
| S12 | Proposed | Review and deck building | Existing review and initialization gates enforced; exact version provenance, change and rejection tests |
| S13 | Proposed | Run and handoff | Existing simulation commands and run status; launch ResInsight from validated study run; no duplicate solver or post-processing engine |
| S14 | Proposed | History matching and packaging | Reuse core workflow; benchmark and installer verification; platform and license review |

## AI coordination

The rules are in [AGENTS.md](../AGENTS.md) ("Shared development across the three clients"); this section records the original assignment.

Codex: S01, then adapter implementation and tests. Claude: independent core interface audit / future model forms. Antigravity: UI interaction design, accessibility and independent GUI test. Roles interchangeable; one active implementation owner per task. Use separate worktrees and disposable test databases. Do not run parallel writes on shared test studies. Handover records contain task ID, owner, source commit, branch, files, decisions, commands, tests, blockers, next exact step. Each task ends with review by a different AI when practical and maintainer acceptance. Do not publish without permission.

## Release gates

Read-only preview must pass actual UI + ARSNT integration tests first. Approvals and engineering calculations are explicitly excluded from the initial release. Document incompatibilities, data privacy (including HTML report external resources), and license obligations. Never relax ARSNT Core's existing release gates. Reserve separate versioning and compatibility matrix for Studio; release dates and version numbers are proposals.
