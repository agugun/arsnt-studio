# Studio #188 — M5.2: schema 27 compatibility

**Owner:** ChatGPT, Studio only, `fix/188-schema-27`.
Base Studio: #184 merged `58de79e455721f3db071b975dde7ccc0a56d18b4`.
Pinned Core main: #525 merged `6b00984d0e672f551d1f0fbbf8f200605bfa9209`;
previous schema-26 Core #494 `351df14f72386a0295d0f51a0ea8b62a465096cd`.
No Core changes; source checkouts, not released wheels. Python 3.12.16,
PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0, Plotly 7.3.0.

## Defect and remedy

Reproduced with fresh Core-generated SQLite database and the actual Core
contract 1: state current, schema 27. Both Studio checks rejected it while
the previous #183 matrix used a schema-26 declaration. Core #496 migration
`res_lab_scal` is additive (nullable column, two new tables, index and
version locks); the read columns and dataset declarations remain compatible.
Support exactly 25/26/27; do not relax other guard conditions. Schema 28
remains unsupported. Update the matrix to use real sanitized CLI output,
add actual pending-upgrade recovery fixture, negative schema mismatch cases,
and synthetic GUI refresh regression. No engineering rules or acceptance
authority changed.

## Executed verification

- Export the exact two Core trees above to isolated directories. Run
  `PYTHONPATH=<Core #525 source>:<Studio checkout> python -u tests/fixtures/verify-schema-27.py <Core #494 source>`.
  **PASS**. Reproducible disposable synthetic workspace (2×2×2 grid,
  minimal fluid/rock/well versions, SWOF rows, deck, a stored FOPR sample,
  synthetic approval rows only to satisfy fixture constraints following
  Core's fixture approach). Fresh schema 27 and actual schema-26 Core
  created/seeded workspace upgraded by Core's `study list` command with
  backup and `res_lab_scal` applied. Before upgrade, matching old Core reads
  fluid/rock plus board unchanged; using newer Core returns upgrade state
  and Studio refuses without writes. After upgrade and in the fresh case,
  all five Studio StudyReader methods execute the actual declared CLI
  commands and parse accepted datasets; board reads successfully; database
  SHA-256 and stored-file digests unchanged. No Flow binary or actual
  engineering approval invoked. Captured current and upgrade contracts in
  fixtures, paths sanitized. All five dataset schemas remain v1.
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_backend.py tests/test_rock_selection.py tests/test_cross_repo_contract.py tests/test_gui.py::test_unsupported_schema_after_connect_marks_snapshot_stale tests/test_gui.py::test_supported_schema_26_after_connect_refreshes_read_only tests/test_gui.py::test_supported_schema_27_after_connect_refreshes_read_only tests/test_fluid*.py tests/test_rock*.py tests/test_well_qc.py tests/test_sim_qc.py tests/test_init_qc.py`:
  **398 passed**, one existing AnyIO pytest deprecation warning. Pytest
  de-duplicates the overlapping rock selection path.
- Full local suite started; exact-head CI and independent review pending.
  Do not claim full-suite success until completed.
- `git diff --check`: clean.

## Next and limitations

No real model, OPM simulation, real acceptance, installed-wheel pair,
native platform or performance/UAT verification. The new code does not
expose lab SCAL observations; that is a separate engineering slice owned
by Claude. Independent review and CI before maintainer merge. With fixed
schema compatibility, continue M5 paired engineering integration audit
(#108), including full real Core and Studio workflow, migration, installed
packages, and user acceptance. Docs impact: Studio user guide compatibility;
protected master guides not edited.
