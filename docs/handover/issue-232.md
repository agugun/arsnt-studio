# Handover: Issue #232 (M5.7 / M5.8)

- **Client:** Antigravity CLI
- **Branch:** `feature/232-m5-live-pair-and-compat`
- **Base `main` commit:** `ee38815`
- **Core `main` commit:** `5c28e12`
- **Packages:** Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0

## Summary of Changes

1. [`tests/test_m5_live_core_pair.py`](../../tests/test_m5_live_core_pair.py) (M5.7):
   - Marked `@pytest.mark.real_core` (skips cleanly in Studio-only CI when `arsnt` is not importable).
   - Creates a disposable schema-27 SQLite workspace via Core's `db.connect`, runs real `python -m arsnt --config ...` for `contract --json`, `well qc-data`, `results qc-data`, and `deck qc-data`, parses and renders all payloads in `NativeWellQCView`, `NativeSimQCView`, and `NativeInitQCView`, verifies all five additive v1 diagnostic CSV exporters, and asserts the database SHA-256 is unchanged.

2. [`docs/COMPATIBILITY.md`](../../docs/COMPATIBILITY.md) (M5.8):
   - Added `## Development pair for 1.3.0 (pre-release, M5 / #108)` recording the tested Core (`5c28e12`) ↔ Studio (`ee38815`) pair and explicit remaining release gates (OPM Flow SPE1/SPE9 runs, desktop/packaging UAT, human engineering sign-off).

3. [`CHANGELOG.md`](../../CHANGELOG.md):
   - Added one entry under `## Unreleased` ending with `(#232)`.

## Verification

```bash
# Live Core (5c28e12) <-> Studio paired run
QT_QPA_PLATFORM=offscreen PYTHONPATH=/home/antigravity/agugun/arsnt python -m pytest -q tests/test_m5_live_core_pair.py
# -> 1 passed in 2.23s

# Studio-only CI mode (without Core installed)
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_m5_live_core_pair.py tests/test_cross_repo_contract.py
# -> 72 passed, 1 skipped in 0.49s
```

## Next Step

- Review and merge PR into `main` (closes `#232`, refs `#108`).
