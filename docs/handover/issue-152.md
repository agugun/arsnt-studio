# Studio #152 — M0D.7 canvas: draw filled rect shapes and annotations

Antigravity CLI owns this slice, the canvas half of M0D.7 (vertical property profiles, agugun/arsnt#509), developed in
parallel with Claude Code's workbench issue (#151). Branch `feature/152-canvas-rects-annotations` from Studio `main`
`acc8406`. Core reference: agugun/arsnt `main` `d9cac95` and PR #511 (`feat/509-geo-vertical-profiles`). No Core change
in this PR; no files outside #152's ownership were touched.

Environment: Linux VM (Ubuntu 24.04), Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Constructed figures used (existing recorded fixtures in `tests/fixtures/*.json.gz` were
audited and none carry `rect` shapes or `layout.annotations` yet).

## What changed

- `arsnt_studio/plot_canvas.py`:
  - Added `_ref_to_px(sp, val, ref, axis)` to resolve Plotly `'paper'`, `'<axis> domain'` (e.g., `'x domain'`,
    `'x2 domain'`), and axis data refs onto `sp.rect` pixel coordinates across linear, reversed, and log axes, scoped
    to the matching subplot.
  - Extended `_draw_shapes(painter, sp, shapes, layer=...)` to render both `rect` and `line` shapes with Plotly
    `layer` ordering (`layer == 'below'` underneath grid and traces; default / `'above'` above traces):
    - `rect` shapes draw `fillcolor` with its parsed `rgba(...)` alpha and explicit `opacity` where given (retaining
      the existing alpha `70` fallback for hex/named fill colours without `opacity`, such as `fluid_special.py` range
      shading), and draw an outline only when `line.width > 0` (`line.width == 0` draws no outline).
  - Added `_draw_annotations(painter, sp, annotations, fg)` clipped to `sp.rect`: draws `layout.annotations` text at
    resolved `xref`/`yref` coordinates with `xanchor`/`yanchor`, `font.color`/`font.size`, `showarrow: False` as plain
    text, and `showarrow: True` (default) with a short leader line (`ax`/`ay`, `arrowcolor`, `arrowwidth`) to the
    target point. Skips out-of-range or malformed entries without raising.
- `tests/test_plot_canvas_rects_annotations.py`: 5 offscreen acceptance tests covering data and paper `rect` shapes
  (fill alpha, explicit opacity, `line.width=0` no outline vs visible outline), `layer` ordering (`above` default vs
  `below` traces), a Core M0D.7 vertical profile figure on log + reversed axes (pixel checks in inactive grey band,
  missing red band, and right-anchored zone-top annotation), `showarrow: True` leader line, and multi-subplot scoping
  plus malformed/out-of-range entries.
- `CHANGELOG.md`: one entry under `## Unreleased` ending with `(#152)`.

## Commands and observed counts

- Focused tests: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_plot_canvas_rects_annotations.py tests/test_plot_canvas_scales.py tests/test_fluid_special.py tests/test_workbench.py`:
  **61 passed, 0 failed** (2.08s; 5 new tests in `tests/test_plot_canvas_rects_annotations.py`).
- Full regression suite across all 36 test files (`QT_QPA_PLATFORM=offscreen python -m pytest -q`, split into parallel
  batches and 4 node subsets for `test_review_decision.py` to stay under the 600s per-command limit):
  - 30 fast files: **430 passed, 14 skipped** (157.36s)
  - `tests/test_gui.py`: **24 passed** (325.17s)
  - `tests/test_evidence.py` + `tests/test_overview.py`: **39 passed** (447.66s)
  - `tests/test_workflow_graph.py`: **25 passed** (409.07s)
  - `tests/test_remaster_projects.py`: **31 passed** (526.38s)
  - `tests/test_review_decision.py`: **66 passed** (17 + 17 + 16 + 16 across 4 node subsets)
  - **Total: 615 passed, 14 skipped, 0 failed** (exact `+5` over `main` `acc8406`'s `610 passed, 14 skipped`; skips
    are 6 in `test_package_readiness.py`, 2 in `test_spe1_integration.py`, and 6 `real_core` geo tests).

## Not verified

- End-to-end rendering of Core PR #511's recorded profile fixture from #151 (not yet merged on `main`).
- Interactive desktop rendering on a physical display (verified offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers and next step

- No blockers.
- Next step: CI `backend-tests`, maintainer approval/merge, and release-end independent review by ChatGPT.
