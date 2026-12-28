# #259 — fluid draft receipt and preflight adapter

Owner: ChatGPT. Scope: M0A / #110; no UI changes. Studio base
`29577e215f841e4f24042d9193bedf886366fafc` (1.2.0), Core
`90dc76f0897a0073caaaffded34f2836b4407bbe` (1.2.1).
Python 3.12; PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0.
Contract 1/schema 27 for the real Core pair. The offline adapter mock uses
the existing schema-25 disposable Studio test workspace, not an upgrade.

## Scope and boundary

- `StudyReader.check_fluid_review_preflight(summary, drafts)` runs after an
  explicit human action, on an independent worker. Both declarations and
  the whole bounded request are validated before the draft registration.
  `fluid review-register` is an explicit Core-owned evidence write, not a
  decision. `fluid review-preflight --request-stdin --json` is read-only;
  only exact saved local draft justifications are sent. No argument or
  temporary-file copy of the text and no stderr/stdout echo on refusal.
- `read_fluid_review_receipt(summary)` is historical and never claims
  freshness. The adapter verifies versions, exact identity, bound warning
  references, canonical intent digest, and preservation of reported Core
  blockers. This is transport consistency, not independent QC or authority.
- No calls are made by merely viewing data. No new approval, migration,
  registry write outside Core, or modification to legacy approval paths.
  Registration may have completed even if a subsequent operation fails;
  an identical fresh retry is safe in Core. Source match is as of capture.
- Next PR: contextual optional "Check review readiness" action in existing
  Fluid Review, showing Core blockers and receipt, discarding superseded
  results on refresh/target/draft change or evidence refusal; no new
  acceptance affordance until later authorized Core policy implementation.

## Fixture provenance and verification

`tests/fixtures/fluid-preflight-v1-synthetic.json.gz` is exported from the
actual Core commit above using the disposable fixture
`tests.test_fluid_review_store.capture` (synthetic PVT data plus synthetic
lab capture). A local pytest exporter called the following via
`python -m arsnt.cli --config <synthetic.toml>`, asserting exit 0:
`contract --json` (only the three new command declarations retained),
`fluid review-data <id> --review-id=<id> --json`,
`fluid review-register <id> --review-id=<id> --inventory-sha256 <sha> --json`,
`fluid review-receipt` with the same arguments, and
`fluid review-preflight --request-stdin --json` with every material-warning
intent and again with no intents. Intent construction mirrors
`tests/test_fluid_preflight_transport.py::_request` and
`tests/test_fluid_warning_intents.py::intent`: synthetic reason
`  Synthetic reason {i}: μo 🛢\n  ` for each enumerated material warning.
All outputs and the request are JSON-serialized (sorted keys, indent 2,
ASCII escapes) and compressed with `gzip -n`; no paths or real data.
The export pytest passed 1, 0 skipped, 1 dependency warning.

A separate temporary Core pytest using the same disposable fixture imported
the actual installed Studio adapter, read the live summary, registered and
preflighted all material warnings with Unicode, looked up its historical
receipt, then repeated the request. It checked all rows of
`approvals`, `review_feedback`, `fluid_model_versions` unchanged across
registration; identical DB and store bytes across an exact fresh retry.
Result: 1 passed, 1 deselected, 1 dependency warning. This is a synthetic
paired transport test, not SPE1/SPE9 or field-model acceptance.

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_fluid_preflight_adapter.py tests/test_fluid_review_adapter.py tests/test_fluid_review_panel.py tests/test_fluid_review_workspace.py
```

77 passed, 0 skipped, 1 dependency deprecation warning (anyio/pytest).
New adapter alone after temporary Core removal: 37 passed, 0 skipped,
1 dependency warning. Full suite with temporary Core installed triggered
unrelated optional live geological tests (missing lasio; isolated geo depth
check skipped for that reason). A clean Studio-only full suite was started
after uninstalling the temporary Core package; full result pending at PR
submission. CI and independent review required before merge. No actual native desktop or field UAT,
UI action, authorization, production policy catalog or engineer acceptance
verified. M0A and M5 remain open. Guide/Command Reference edits not authorized;
Developer Guide (adapter/contract), Troubleshooting (refusal, older Core),
Test Cases impact; User Guide after UI integration. Independent review and
CI pending.
