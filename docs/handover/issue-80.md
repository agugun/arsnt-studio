# Handover: #80, Show Remaster comparison results separately from workflow completion

Owner: Antigravity CLI (Agy). Branch `fix/80-remaster-comparison-verdict`, from Studio `main` `e61a284`.
Related: #25, agugun/arsnt#323, agugun/arsnt#393 (Core `01979ac` baseline; Core `60581ad` `fix/393-remaster-initial-time` contract alignment), agugun/arsnt#326.

## Environment & Revisions

- **Studio base commit:** `e61a284` (`main`)
- **Core commit inspected:** `01979ac` (`main`) and `60581ad` (`fix/393-remaster-initial-time`, `docs/studio-contract.md` `comparison` block)
- **Installed packages (test venv):** `PySide6 6.12.1`, `pytest 9.2.0`
- **Installed CLI on PATH:** `arsnt 1.1.0` (tests use synthetic/recorded Core fixtures, never the installed CLI)
- **Workspace fixture:** synthetic schema-25 SQLite workspace (`tests/conftest.py`) paired with `tests/fixtures/contract-1-schema-25-remaster.json` and `tests/fixtures/remaster-status-spe1.json` (no private paths or data)

## What changed

- **Comparison verdict model (`arsnt_studio/remaster_view.py`):**
  - Added `ComparisonVerdict` and `comparison_verdict(r)` to separate Core's engineering comparison outcome from stage execution (`done` / `failed` / `skipped` / `unavailable`).
  - Reads Core's top-level `comparison` block (`verdict`: `match`, `differs`, `incomplete`, `not_run`, `not_recorded`; `checks`; `reason`; `init` `detail.records`; `dynamic` `vectors_compared`/`times_compared`) from agugun/arsnt#393 when present, and falls back to `compare.detail.checks` for records from Core `01979ac` or earlier.
  - Never infers a match from stage completion or from `detail.passed == True` when any level is `skipped`, `unavailable` or unverified (for example, when OPM Flow is missing and only `deck` ran).
  - Surfaces per-level results with icons, clear text, failure details (failed arrays/sections/errors) and Core's skip/unavailable reasons in:
    - `overview_lines(r)` under a dedicated **Comparison** section right below the execution summary (`No stage failed (execution).`);
    - `summary(r)` (top banner);
    - `details(r, g, 'compare')` (Workflow Graph `compare` stage details);
    - `evidence(r, stage)` (AI evidence facts for the Remaster and its `compare` stage).
- **Overview header badge & switching cleanup (`arsnt_studio/app.py`, `arsnt_studio/theme.py`):**
  - Added `overview_verdict` (`QLabel#verdictBadge` with `verdict="ok"|"warn"|"fail"` styling for both light and dark themes) directly next to `overview_progress` in the existing overview header bar, preserving the current layout and stage progress bar.
  - Added `Comparison` row to the Property Editor under `Remaster`.
  - Enabled `ok` foreground tinting in `_show_overview_lines` alongside `warn` and `fail`.
  - `_leave_remaster()` and `show_overview()` explicitly clear and hide `overview_verdict` (and clear `overview_list` when leaving a Remaster) so switching to a Study, another Remaster, or a Remaster whose Core read fails never leaves the previous verdict visible.
  - Preserved **View report** access, manual handover text, read-only Remaster behavior (`board_fresh` stays `False`, Study actions disabled) and separation of same-named Study/Remaster projects.

## Tests & Verification

- **Ruff:** `ruff check arsnt_studio/remaster_view.py arsnt_studio/theme.py tests/test_remaster_projects.py` → `All checks passed!`. (`arsnt_studio/app.py` has only the pre-existing `F841` at line 1397 on `main`.)
- **Targeted tests:** `QT_QPA_PLATFORM=offscreen pytest -q tests/test_remaster_projects.py` → `30 passed` (21 existing + 9 new covering match, mismatch, partial evidence, no rebuild, 3 older-record variants, project-switching verdict clearing, and Core `#393` top-level `comparison` block; also covered inside the full suite run below).
- **Full suite:** `QT_QPA_PLATFORM=offscreen pytest -q` → `326 passed, 8 skipped in 389.09s` (317 passed on `main` + 9 new; the 8 skipped are the opt-in live/integration tests requiring `ARSNT_STUDIO_*` env vars).
- **Screenshots (offscreen Qt, 1400×900, SPE1 `--rebuild` mismatch with failed `init` and skipped `dynamic`):**
  - `docs/handover/issue-80/before-remaster-mismatch.png`
  - `docs/handover/issue-80/after-remaster-mismatch.png`

## What was not verified / Next steps

- Live run against Core `60581ad` (`fix/393-remaster-initial-time`) after it merges to Core `main` (covered here via unit tests matching its `docs/studio-contract.md` schema).
- Independent review by Codex on the PR before maintainer merge.
- Documentation caption updates flagged for agugun/arsnt#326: the Remaster overview now shows a separate comparison verdict badge next to stage progress, `No stage failed (execution).`, and a **Comparison** section listing per-level results (`deck`, `static`, `init`, `dynamic`).
