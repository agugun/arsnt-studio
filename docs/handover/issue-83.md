# Handover: #83, Show Core's recorded initialization days in Remaster comparison details

Owner: Antigravity CLI (Agy). Branch `fix/83-remaster-init-days`, from Studio `main` `f6d7fd5`.
Follow-up to #80 and #25; aligned with Core `2e07f9f` (`arsnt/deck/roundtrip.py` `compare_init` `records`).

## Environment & Revisions

- **Studio base commit:** `f6d7fd5` (`main`)
- **Core commit inspected:** `2e07f9f` (`origin/main`, `arsnt/deck/roundtrip.py`)
- **Installed packages (test venv):** `PySide6 6.12.1`, `pytest 9.2.0`
- **Workspace fixture:** synthetic schema-25 SQLite workspace (`tests/conftest.py`) paired with `tests/fixtures/remaster-status-spe1.json` and Core `2e07f9f`-shaped `comparison` payload (no private paths or data)

## What changed

- **`arsnt_studio/remaster_view.py`:**
  - Added `_record_days(rec)` to read Core's plural `days` (preserving `0` and `0.0` explicitly via `is not None` and rejecting booleans), falling back to legacy singular `day` if `days` is absent or `None`, and returning `None` rather than inventing missing times.
  - Updated `_format_match_detail(detail)` to use `_record_days()` for `original`/`source` and `rebuilt`, keeping provenance (`from`) intact (e.g. `init — ✓ match (day 0.0 vs 0.0; time-zero runs of both decks)`), without changing layout or recomputing verdicts.
- **`tests/test_remaster_projects.py`:**
  - Updated `test_core_393_top_level_comparison_block_is_read` to use a real Core `2e07f9f`-shaped payload (`original`, `rebuilt`, `step`, `days: 0.0`, `from`, `because`) and verify the exact `init` details line across `comparison_verdict()`, `overview_lines()`, and `details()`.
  - Added `test_init_record_days_preserves_zero_legacy_day_and_missing_times` covering integer `0`, legacy `day: 0.0`, `days: None`, and missing `days`.

## Tests & Verification

- **Ruff:** `ruff check arsnt_studio/remaster_view.py tests/test_remaster_projects.py` → `All checks passed!`
- **Targeted suite:** `QT_QPA_PLATFORM=offscreen pytest -q tests/test_remaster_projects.py` → `31 passed in 41.90s` (30 existing + 1 new test function; `test_core_393_top_level_comparison_block_is_read` updated to Core `2e07f9f` `days` payload).

## What was not verified / Next steps

- Full test suite runs in GitHub Actions (`backend-tests` and `sdist` checks) on the PR; only `remaster_view.py` and `tests/test_remaster_projects.py` changed.
- Documentation impact: none — restores the already-documented day-0 comparison details line without changing layout or captions.
- Ready for independent review by Codex before maintainer merge.
