# Studio #149 — Native canvas: paper-referenced rect shapes and layout annotations (M0D.7 canvas half, agugun/arsnt#509)

Antigravity CLI owns this slice, the canvas half of M0D.7 (vertical property profiles, agugun/arsnt#509 / PR #511),
developed in parallel without touching Claude Code's workbench/geo files or Codex's rock files. Branch
`feature/149-canvas-shapes-annotations` from Studio `main` `acc8406`. Core reference: agugun/arsnt `main` `d9cac95`
and open PR #511 (`feat/509-geo-vertical-profiles`). No Core change in this PR.

Environment: Linux VM (Ubuntu 24.04), Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Tests use constructed plotly figure JSON (no live Core workspace needed).

## What changed

- `arsnt_studio/plot_canvas.py`:
  - Added `_ref_to_px(sp, val, ref, axis)` to resolve plotly `'paper'`, `'<axis> domain'` (e.g., `'x domain'`,
    `'x2 domain'`), and axis data refs cleanly onto `sp.rect` pixel coordinates across linear, reversed, and log axes,
    while scoping shapes and annotations to the matching subplot.
  - Added `_draw_rect_shapes` so `type == 'rect'` shapes honour `xref`/`yref` (`'paper'`, `'<axis> domain'`, or axis
    ref) as well as explicit `opacity` and `rgba(...)` fill alpha, keeping the existing alpha `70` fallback for
    hex/named fillcolors without `opacity`.
  - Updated `_draw_shapes` (line shapes) to resolve coordinates through `_ref_to_px`, supporting `'paper'` and
    `'<axis> domain'` cleanly on log/reversed axes and multi-subplot layouts.
  - Added `_draw_annotations` to draw `layout.annotations` text labels at their resolved `xref`/`yref` positions
    within the subplot, honouring `xanchor` (`left`/`center`/`right`), `yanchor` (`top`/`middle`/`bottom`), and
    optional `font.color` / `font.size`, skipping out-of-range or malformed entries without raising.
- `tests/test_plot_canvas_annotations.py`: 6 offscreen pixel and geometry tests covering full-width paper `rect` bands
  on linear and log x-axes with reversed y-axes, explicit `opacity` and `rgba(...)` alpha, `layout.annotations` with
  `xref='paper'` and `xref='x domain'` (matching plotly's `fig.add_hline(..., annotation_text=...)`), and
  multi-subplot scoping plus malformed/out-of-range entries.
- `CHANGELOG.md`: one entry under `## Unreleased` ending with `(#149)`.

## Commands and observed counts

- Pixel-identical baseline check against `main` `acc8406`: SHA-256 of rendered `QImage` bytes for a data-referenced
  `rect` shape + `paper` dashed `line` figure without annotations matched bit-for-bit before and after the change.
- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_plot_canvas_annotations.py`:
  **6 passed, 0 failed** (0.17s).
- Affected canvas, workbench, geo, fluid, and rock suites:
  `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_plot_canvas_annotations.py tests/test_plot_canvas_scales.py tests/test_workbench.py tests/test_geo_*.py tests/test_fluid_*.py tests/test_rock_*.py`:
  **304 passed, 6 skipped (`real_core`), 0 failed** (57.07s).
- Full Studio regression suite (`test_gui.py`, `test_overview.py`, `test_remaster_projects.py`,
  `test_review_decision.py`, `test_workflow_graph.py`) deferred to GitHub Actions CI (`backend-tests`).

## Not verified

- End-to-end rendering against live Core PR #511 vertical profiles (deferred until Core #511 and Studio M0D.7
  workbench slice merge).
- Interactive desktop rendering on a physical display (verified offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers and next step

- No blockers.
- Next step: independent review by ChatGPT on the PR, CI `backend-tests` check, and maintainer approval/merge.
