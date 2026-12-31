# #312 — M5 open-data Flow pair (SPE1/SPE9)

## Scope
Implementation client: ChatGPT; branch `feature/312-real-flow-pair`.
Child of #190 and #108. Core #684's immutable source/policy/Flow comparison and the
Core template builders are reused; Studio's existing synthetic live-pair and
contract fixtures are not replaced. The isolated pair uses public bundled test
cases only. The test templates use their existing **QC report stand-ins and
test-only model approvals**, not engineering decisions. Flow is real, and the
initialization review remains pending. No full production simulation, native
GUI, interactive UAT, QC notebook qualification, or production engineering
acceptance is claimed. No trust-boundary changes.

## Reproduction and checks
Run `SPE1 SPE9 Flow pair` under Actions (manual dispatch after merge); changes to
the driver or workflow also trigger it on a PR. The job is not part of the
normal required matrix. It checks out Core at
`a77aa7a4eba29dfe6d83cf81145aac90afd86bc7`, installs Flow using Core's existing CI installer
(Docker release or PPA fallback), and records both repository HEADs plus the actual
Flow version. It runs the existing Core #684 comparison with verbose case-level
output and the focused Studio adapter checks. Missing Flow or its binary reader
fails the check. The workflow uses no secrets or write permissions.

For an equivalent local run, use Ubuntu 24.04, Java 17, Python 3.12, OPM Flow and
the two clean git checkouts installed editable into a fresh environment:
```sh
python -m pip install -e 'core[dev,geo,opm,resqml]' -e 'studio[dev]'
(cd core && python -m pytest -n 0 -vv -rs tests/test_spe1_spe9_fluid_verification.py)
python studio/tools/verify-spe-flow-pair.py --core core \
  --core-sha a77aa7a4eba29dfe6d83cf81145aac90afd86bc7
```
The driver creates two disposable temporary workspaces, exercises actual Flow
initialization output through Core CLI and Studio's contract / init-data / well /
state / zone / mobile-water parsers and CSV exporters, and compares hashes of
every file before and after reading. It prints one JSON record per successful
case (grid, output-file hashes, CSV row counts, database hash, read-only state,
pending initial-state review). No fixture is persisted.

## Evidence / status as submitted
- Earlier **Core-only**, successful CI:
  [PR #783 pytest job](https://github.com/agugun/arsnt/actions/runs/52918253055/job/163831905668)
  checked out merge commit `9a9d6d599516cfdd3f0711af4b28636e8a2a3b0b`
  (not the current pair pin), installed `flow 2026.10` via Docker, ran
  the SPE9 #684 verification test (28.90 s), reported 2,800 passed, 55 skipped,
  and installed-wheel SPE1 deck/initial-state/Flow-run success. This establishes
  prior real Core Flow execution, not paired Studio qualification.
- Local static validation: Python compile and `--help` passed; the workflow YAML parsed with read-only permissions.
- The new exact-pair job is pending; the implementation environment has no
  `flow` binary. Do not report paired real Flow execution as passed until its
  actual job logs record both cases passing.
- Native GUI and human engineering/UAT remain blocked/not evaluated. The
  release owners must assess those gates separately.
