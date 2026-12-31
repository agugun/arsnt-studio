# #310 — M5.23 pinned compatibility checkpoint and release gaps

Audit owner: ChatGPT. 2026-12-31; parent #190 / #108, milestone v1.3.0.
Audit only; no change to Core/Studio production features, acceptance policy,
CLI, database schema, fixture baseline, or original guide masters.

## Audited pair and evidence boundaries

| Component | Exact merged revision captured at audit start | Source version |
| --- | --- | --- |
| Core | [34b8ad6aa0c03a2607de742f28dc0ffe9bc240a0](https://github.com/agugun/arsnt/commit/34b8ad6aa0c03a2607de742f28dc0ffe9bc240a0) (merge #781) | 1.2.1 |
| Studio | [403f55e2c73f146826bfb587c7ab1ce184c6fcac](https://github.com/agugun/arsnt-studio/commit/403f55e2c73f146826bfb587c7ab1ce184c6fcac) (merge #309) | 1.2.0 |

The pinned Core `arsnt/contract.py`, `arsnt/core/db.py`,
`schema.sql`, and `schema_base.sql` have identical git blob IDs to
the prior M5.22 Core baseline `7d68841`. That is source comparison,
not a new release or a complete compatibility guarantee.

This checkpoint used a separate ephemeral source subset of each revision
(66 Core files and 16 Studio files, all checked with `git hash-object`
against GitHub's pinned trees). Actual source imports and live subprocesses
were run with system CPython 3.13.5. Neither package was wheel-installed in
this audit. The environment did not have pytest, PySide6, OPM Flow or
ResInsight, and no native graphical session was present. The full paired
pytest suite, Qt views, full-simulator tests, packaging and human engineering
actions were **not run**. Do not re-label the older M5.22 126/161, 3, 32,
1297/27 and wheel qualification results in COMPATIBILITY.md as new results.

CI check metadata inspected directly at these exact commit SHAs:

- Core [tests](https://github.com/agugun/arsnt/actions/runs/52913802734):
  `pytest`, `pipx-in-a-container` success.
  [UID lab](https://github.com/agugun/arsnt/actions/runs/52913802730):
  `disposable-ubuntu-uid` success.
- Studio [tests](https://github.com/agugun/arsnt-studio/actions/runs/52889235612):
  `backend-tests (3.11)`, `backend-tests (3.12)`, `source-archive`,
  `apt-package`, and `apt-in-ubuntu` success.

These are CI outcomes, not independently rerun counts or engineering UAT.

## Executed bounded read-only integration driver

The [driver](issue-310-probe.py) calls actual Core CLI subprocesses and
actual Studio parsers, with no stubs or replacement evaluator. It reuses
only the exact `_seed_disposable_workspace` function from pinned Studio
`tests/test_m5_live_core_pair.py` (isolated AST extraction avoids importing
the test's unavailable Qt/pytest dependencies). The synthetic fixtures use
legacy approval rows strictly as test setup; they confer no real engineering
authority. The separate schema fixture is initialized as historical schema 26
using Core's migration list; explicit Core upgrade is confined to that
disposable database. No user workspace is opened.

To repeat, use a disposable directory with sibling source checkouts
`arsnt` and `arsnt-studio` at the exact SHAs above and their
runtime dependencies available. Copy this versioned probe to that parent
directory as `probe.py` (the Studio revision under test predates the audit);
do not change the pinned source files. Example commands from that parent:

```sh
git -C arsnt rev-parse HEAD
git -C arsnt-studio rev-parse HEAD
# Verify the two SHAs against the table above before executing.
mkdir -p audit_home
XDG_DATA_HOME="$PWD/audit_home" PYTHONPATH="$PWD/arsnt:$PWD/arsnt-studio" python -u probe.py
```

The audit ran the command with `/usr/bin/python3` and captured exit 0.
The driver uses `TemporaryDirectory`; the migration backup is retained
only in the isolated `audit_home`, not a real workspace. No Qt simulation
or fallback production code changes were made.

| Actual check (new run) | Outcome |
| --- | --- |
| Core `contract --json` exit 0 and Studio `parse_contract` | Contract 1, schema 29; the fixture and live `arsnt`, `contract`, `schema`, `commands`, `reads`, `review_api` equal (48 commands, 22 read tables, 8 review endpoints). Environment-dependent version line and workspace path deliberately not compared. |
| Actual Studio declaration functions | 10 invocations passed (five QC readers, Fluid review, result-state, deck init-state, init-zones, mobile-water). |
| Older optional command omissions | Each of three independent synthetic contract mutations (`init-state`, `init-zones`, `init-mobile-water`) refused explicitly with NotDeclared; five QC declaration checks still passed each time. |
| Unsupported schema 30 / wrong database identity | Two synthetic transport mutations explicitly refused. |
| Actual `well qc-data`, `results qc-data`, `deck qc-data` | Three live Core CLI exit-0 responses parsed by exact corresponding Studio v1 readers, using synthetic stored data. No view widgets or external engine executed. |
| Missing run/deck | Two live Core nonzero responses explicitly refused by Studio parsers. |
| Failed run | Actual Core stored failed-run payload parsed with status `failed` (synthetic failure log; not a real solver failure). |
| Fresh workspace read paths | SQLite SHA-256 byte-identical before/after suite, including missing records; failed-run read byte-identical after fixture insert. |
| Historical schema 26 | Core exit 2 `upgrade`; Studio refused; SQLite SHA-256 byte-identical prior to explicit migration. |
| Explicit Core upgrade 26→29 | Backup made in isolated audit data home; migration completed; subsequent live contract accepted, SQLite SHA-256 byte-identical across post-upgrade read. |

**Driver conclusion:** all assertions passed; process exit 0.
This is not a pytest count or a field-modeled numerical verification.

## Release gap register at this checkpoint

Studio domain issues #97–#102, shared plots #105, spatial viewer #106 and
background lifecycle #107 are closed. Issue closure indicates delivered
scope, not engineering UAT or accepted scientific validity. #110 (M0A),
#108 (M5), and #190 (paired audit) remain open. Core #446 (M0A) and
#439 (M1) remain open. The listed open Core prototypes and policy work
are excluded from this merged pair.

| Gate / owner issue | Remaining action and status |
| --- | --- |
| D1–D4 engineering workflow: Core #446 / Studio #110 | **Open.** Real protected confirmation and atomic acceptance, mandatory/material/advisory engineering rule classification, baseline adoption and independent initialization acceptance/approved execution: requalify on merged candidate with actual owner-approved human path, no bypass or AI-assigned identity. |
| M1 Core #439 | **Open.** Source inventories and recorded outcome scope are not independent engineering correctness; finalize owner-reviewed applicability and severity, immutable policy/evidence linkage, warning handling and eligibility. |
| D5 visualization and engineering view gates, #97–#102/#105/#106/#107 | **Partial evidence for this pair.** Source contract/read-only parsing is green in this bounded run; all native views, lazy large-model bounds, selection/stale response, complete read-only API and ResInsight handoff remain candidate-pair tests. |
| M3/M4 engineering physics, Core #441/#442; Studio #99/#102 | **Open release evidence.** Run SPE1 and SPE9 end-to-end on an actual Flow host with accepted component revisions, separate initialization acceptance, numerical/engineering reconciliation and real failed/cancelled-run handling. Synthetic stored data cannot substitute. |
| D6 usability and productivity, #108/#190 | **Open.** Actual no-AI native desktop workflow, engineer acceptance, same-hardware before/after clicks/time/tasks and review of proposed productivity targets; benchmark large-model latency and verify no regression in Remaster and ResInsight handoffs. |
| Packaging and platform, #108 | **Open.** Repeat clean-install wheel/sdist and signed .deb / apt UAT on designated candidate pair. Verify Python versions, Ubuntu native Wayland/X11, publish/sign workflow under maintainer authority; no version bump/tag/publish here. |
| Five-guide release review, Core #445 / Studio #108 | **Open.** Check real master revisions against actual release sources and evidence, resolve review comments, validate generated snapshot and obtain owner approval. Developer Guide integration/release and Test Cases evidence **planned**; Troubleshooting compatibility/recovery **planned**; User Guide and Engineering Methods **not affected** by this audit-only delta. Final release review of all five still required. No edits to originals/Command Reference. |

**Next exact step:** after the separately reviewed M0A/M1 PRs merge,
pin the new pair, re-run this driver and the existing full Qt and live
Core integration suites, then collect actual SPE1/SPE9 Flow, native owner
UAT/productivity, signed package and documentation evidence on the release
candidate. Do not close #190 or #108 from this bounded checkpoint.
