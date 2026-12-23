# Studio #135 — M0D.2 geo review comments and views linked in both directions

Claude Code owns this slice, the second geology slice under #98 and #109, following M0D.1 (#133). Branch `feature/135-geo-review-navigation` from Studio `main` b8fac1f. Core reference: agugun/arsnt `main` 3017ccc (1.2.1 plus #496). There's no Core change and no contract change; the existing review API (`/api/meta`, `/api/comments`, `/api/view`, `/api/locate`) is used as it is.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0, `QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 3017ccc), plotly 7.2.0, numpy 2.5.5.

## Found in the audit

- Core stores each comment with its anchor and the view it was made on, and `/api/comments` returns `anchor`, `view`, `label`, `version` and `version_id`. Selecting a comment in Studio only showed its thread.
- Core draws comment pins (trace role `pins`) on the revision a comment was made on, and `/api/locate` answers a pin click with `{"comment": n}`. Studio ignored that answer.
- `/api/comments` lists the comments on every version of the model, not just the one shown.
- Core's geo QC findings carry `area`, `check`, `status` and `detail`, with no cell, layer or region identity, so a finding can't yet be located in the viewer (a Core dependency, below).

## What changed

- `arsnt_studio/workbench.py`:
  - Under the comments table, a line saying where the selected comment was made, with "Show on view" and, for another revision's comment, "Open v<n>".
  - **Show on view:** restores the comment's stored view through M0D.1's checked selection. A property, cell, layer or well that the revision lacks is named and reset to the default, never clamped. The comment's anchor is pinned with Core's `label`. For a cell, the line shows only IJK (the comment carries no values) and M0D.1's section buttons are offered. A cell outside this revision's grid isn't pinned, and that is said.
  - **Another revision's comment:** marked `n (v<m>)` in the table. Show on view uses this revision's data, with a notice naming both revisions. "Open v<m>" selects that revision in Studio's model list and loads it through the normal load path (Core restarts for it), then shows the comment there. Nothing is re-anchored.
  - **Pin click:** selects the comment and shows its thread, without changing the pinned anchor. A pin whose comment isn't listed says so.
  - **No view:** a comment with no stored view, about a QC finding or free text, or made on a view this revision doesn't offer, says so, and Show on view is disabled. Finding anchors keep today's behaviour.
  - `_checked_selection` takes the notice's lead text, so the comment's notice reads as the comment's.
- `tools/record_geo_comment_fixture.py` reuses M0D.1's 2×2×2 builder, posts three comments on v1 through Core's `ReviewApp` (as Studio posts them) and records Core's answers. `tests/fixtures/geo-comments-2x2x2.json.gz` holds 38 calls from Core 3017ccc:
  - #1, inactive cell (2, 2, 2) PORO, made on the PORO layer-2 map;
  - #2, cell (1, 2, 1) PERMX, made on the PERMX section along J through column I 1;
  - #3, the model in general, with no view.
- `tests/test_geo_comment_navigation.py`: 8 replay tests and 1 `real_core` test. `tests/test_geo_sections.py`'s replay server now takes the fixture path.

## Commands and results

- Fixture, run from Core's venv: `python tools/record_geo_comment_fixture.py tests/fixtures/geo-comments-2x2x2.json.gz` recorded 38 calls (comments [1, 2, 3]). No workspace paths in it (checked on the uncompressed text).
- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_comment_navigation.py`: 8 passed, 1 skipped (`real_core`).
- Live Core: with Core's checkout and its venv's site-packages on `PYTHONPATH`, `-k live` over both geo test files: 2 passed (M0D.1's and M0D.2's).
- Regression, file by file with a 1500 s limit per file: 547 passed, 10 skipped, 0 failed, no timeouts. The baseline is Studio `main` b8fac1f, whose code is exactly the M0D.1 branch run recorded in `docs/handover/issue-133.md` (539 passed, 9 skipped; it wasn't re-run). The difference is the new file: 8 passed, 1 `real_core` skip. `test_review_decision.py` gave 66 passed (998 s). The skips are the same as on `main`: 6 in `test_package_readiness` and 2 in `test_spe1_integration`, which need a workspace, plus the two `real_core` tests.
- A full single-process run wasn't used here; CI is the full run.

## Not verified, limitations, Core dependencies

- Comments on physical-coordinate models, wells and surfaces were reviewed in source only; the fixture model is DB-only, on grid-index axes.
- A restored cell anchor shows no values or active state: a fresh click on the cell gets Core's describe.
- No ResInsight, Windows or WSLg check. No G01–G10 completion is claimed.
- **Core dependency, finding identity:** geo QC findings need structured affected-cell, layer or region identity (owner decision 3) before Studio can locate a finding in the viewer. This belongs with Core #440 and the geo dataset contract, and its owner needs to be agreed.
- **Still open from M0D.1:** full-array figures (no bounded geo dataset contract), no units in `describe`, synchronous review calls.
- Independent review by another client is pending, then maintainer review and merge.

## Next exact step

Independent review of the PR. The next geology slice depends on the finding-identity owner decision: Studio finding-to-cell navigation once Core provides the identity, or G04/G05 statistics on the existing views in the meantime.
