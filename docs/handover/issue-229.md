# Handover: Issue #229 (M5.6)

- **Client:** Antigravity CLI
- **Branch:** `feature/229-m5-release-gates`
- **Base `main` commit:** `a32925c`
- **Core `main` commit:** `1e66e75`
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`tests/test_m5_release_gates.py`](../../tests/test_m5_release_gates.py):
   - **Schema 25/26/27 negotiation & refusal:** Verifies `parse_contract` accepts schemas 25, 26, and 27 when `state == 'current'`, and refuses schemas 24, 28, 99, Core-vs-workspace schema mismatches, and `state == 'upgrade'`.
   - **Remaster & ResInsight handoff preservation:** Asserts `results open`, `remaster run/status/list/remove`, and `projects` remain declared in `tests/fixtures/contract-1-schema-27.json`.
   - **Approval/failed-run/stale-acceptance isolation:** Verifies `NativeSimQCView`, `NativeInitQCView`, and `NativeWellQCView` preserve execution-vs-QC separation, `STALE ACCEPTANCE` banner, and human approval notices.
   - **Packaging & dependency hygiene:** Verifies `GPL-3.0-or-later` metadata, `LICENSE` presence, absence of retired Troll West assets, and clean stdlib import of all six native QC data modules.

2. [`CHANGELOG.md`](../../CHANGELOG.md):
   - Added one entry under `## Unreleased` ending with `(#229)`.

## Verification

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_m5_release_gates.py tests/test_cross_repo_contract.py tests/test_backend.py
```

- **Observed:** `128 passed` in 11.27s (10 new M5 release-gate tests in `tests/test_m5_release_gates.py`).

## Next Step

- Review and merge PR into `main` (closes `#229`, refs `#108`).
