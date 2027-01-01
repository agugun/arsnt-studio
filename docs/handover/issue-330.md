# Handover: Issue #330 — exact pair qualification after guarded adoption

- Client: ChatGPT; issue #330, parent #108, companions #110 and #190.
- Studio base: `84ab4300e41e15254f9bd7d6fd62a05ea6bceafb`; branch `feature/330-guarded-adoption-pair-refresh`.
- Core pin: `ab908cd0f07fcaa818951ea5da1e577746b2e837` (merged #833). Prior qualification pin `81cc7c33` applies only to its own run.
- The Core comparison since the fixture's original recording `541eb81` changes the documented options and refusal text for `study adopt` only in contract.py. The canonical fixture retains the historical version_line and sanitized workspace paths, with that declaration source-aligned to #833; the new live CLI probe will compare all stable declaration fields and canonical fresh workspace states, not variable paths/metadata.
- No production app or engine changes, no revised thresholds or test-only approval semantics. Test fixtures are the existing public SPE1/SPE9, with stand-in QC and test-only decisions, and a disposable Core-initialized workspace. The probe uses read-only contract and byte comparison. The existing live tests explicitly exercise fresh/upgrade and missing/failed run read-only behavior; CI asserts all three executed.

## Execution (new results pending)

On Ubuntu 24.04, the workflow checks out both exact revisions and installs the paired editable packages with dev/Flow dependencies. It records actual versions/commits and executes:
- `python studio/tools/verify-pair-contract.py --core core --core-sha "$CORE_SHA"`
- In Studio: `python -m pytest -q -rs -m real_core tests/test_m5_live_core_pair.py --junitxml="$RUNNER_TEMP/live-pair.xml"` (require 3 executed, no skips)
- In Core: `python -m pytest -n 0 -vv -rs tests/test_spe1_spe9_fluid_verification.py`
- `python studio/tools/verify-spe-flow-pair.py --core core --core-sha "$CORE_SHA"`
- `python studio/tools/verify-spe-run-pair.py --core core --core-sha "$CORE_SHA"`

Historical CI evidence: #329 tested tree equals merged Studio base; 1,410 passed, 31 skipped, 26 subtests passed; APT build used exact Core pin, fresh Ubuntu offscreen install passed with dev package versions 1.2.1/1.2.0 and throwaway key. Core main tests 3,008 passed, 55 skipped, 644 subtests; upgrades 11, wheel smoke 110, pipx and UID lab passed. See #190/#108 for logs. Neither these counts nor the previous Flow success are new results from this PR.

Local validation: Python 3.12.16: `python -m py_compile tools/verify-pair-contract.py` passed; 12 static fixture-parity assertions (accept variable metadata; refuse missing stable keys, wrong workspace values and missing guard flags) passed; PyYAML 6.0.3 parsed workflow and verified exact pin/11 steps. Live Core/Qt/Flow and full test suite were not run locally; paired CI pending.

## Remaining

Review new CI logs for exact pair, actual Flow output, contract/upgrade test counts; do not merge before green checks and independent review. No human UAT or productivity claims; no native desktop/ResInsight, production signing or guide publication. Test Cases and Developer Guide updates planned after evidence; no protected guide edits. #108/#110/#190 remain open.
