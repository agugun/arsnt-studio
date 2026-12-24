# Studio #144 — Native canvas: list colour scales, colour-bar ticks and axis tick labels (M0D.5 canvas half, #143)

Antigravity CLI owns this slice, the canvas half of M0D.5 (#143, G07/G08 under #98 and roadmap #109), developed in
parallel with Claude Code's workbench slice (#143). Branch `feature/144-canvas-scales-ticks` from Studio `main`
`7263cdd`. Core figure format reference: agugun/arsnt `main` `067d24f` (agugun/arsnt#504 merged in agugun/arsnt#505).
No Core change in this PR; no files outside #144's ownership were touched.

Environment: Linux VM (Ubuntu 24.04), Python 3.12.16, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0,
`QT_QPA_PLATFORM=offscreen`. Tests use constructed plotly figure JSON (no live Core workspace needed).

## What changed

- `arsnt_studio/plot_canvas.py`:
  - **List colour scales:** added `_parse_rgb`, `_parse_colorscale_stops`, `_sample_stops`, and `_resolve_colorscale`.
    Heatmap `colorscale` given as `[[position, colour], ...]` (positions in `0..1` in non-decreasing order; colours as
    `#rrggbb`, `#rgb`, `rgb(r, g, b)`, `rgba(r, g, b, a)`, or Qt colour names) maps `(z - zmin) / (zmax - zmin)`
    linearly between distinct stop positions and with a hard step where two stops share a position, applied identically
    to heatmap cells (`_draw_heatmap`) and the colour bar (`_draw_colorbar`). Named scales (`Viridis`, `RdBu`, etc.)
    keep their existing 256-entry LUT path unchanged. Malformed lists (fewer than two stops, unordered or out-of-range
    positions, unreadable colours, non-list/non-string values) fall back to the default (`Viridis`) without raising.
  - **Colour-bar ticks:** replaced the `_colorbar` tuple with `_Colorbar` and added `_colorbar_ticks()`. When
    `colorbar.tickvals` is given, only in-range values between `zmin` and `zmax` are labelled at their positions, using
    `colorbar.ticktext` when its length matches (and formatted values otherwise). Without `tickvals`, the existing
    three-value labels (`zmax`, midpoint, `zmin`) are unchanged.
  - **Axis ticks:** added `_parse_explicit_ticks()` and `_axis_ticks()`. When a non-category axis in the layout sets
    `tickvals`, gridlines and tick labels are drawn at those in-range values (with `ticktext` when its length matches;
    on log axes `tickvals` are positive data values placed on the log scale) instead of `_nice_ticks`. Category axes
    and axes without `tickvals` are unchanged.
- `tests/test_plot_canvas_scales.py`: 20 offscreen acceptance tests covering Core's two-region stepped scale (sampled
  pixel colours and no blending across cells or colour bar), an 11-region cycling scale (ID 11 matches ID 1),
  continuous `#rrggbb` and `rgb(...)` list scales (mid-grey within ±1 per channel), explicit and default colour-bar
  ticks (including pixel verification that no midpoint label is drawn and out-of-range ticks are omitted), volume-style
  bars with `tickvals`/`ticktext` and unchanged `_bar_rects` geometry, log axes, category axes, plotly typed arrays,
  named scales (`Viridis`/`RdBu`), and 11 malformed scale cases falling back pixel-identically to default.
- `CHANGELOG.md`: one entry under `## Unreleased` ending with `(#144)`.

## Commands and observed counts

- Pixel-identical baseline check against `main` `7263cdd`: SHA-256 of rendered `QImage` bytes for a named `Viridis`
  heatmap with default colorbar and a bar chart without `tickvals` matched bit-for-bit before and after the change.
- New tests: `QT_QPA_PLATFORM=offscreen pytest -q tests/test_plot_canvas_scales.py`: **20 passed, 0 failed** (0.38s).
- Full regression suite, file by file across all 33 test files (`QT_QPA_PLATFORM=offscreen`): **588 passed, 12 skipped,
  0 failed**, vs. `main` `7263cdd` baseline of `568 passed, 12 skipped` (+20 from `tests/test_plot_canvas_scales.py`,
  same 12 skips: 6 in `test_package_readiness.py`, 2 in `test_spe1_integration.py`, 4 `real_core` tests in
  `test_geo_*.py`).
  - Note: `tests/test_readable_failures.py` imports `tests.test_gui` and was run with `python -m pytest -q` (6 passed).
  - Note: `tests/test_review_decision.py` (66 tests) exceeded the 600s per-command limit as a single run and was run
    across five node subsets (22 + 11 + 11 + 11 + 11 = 66 passed, 0 failed).

- Merge with `origin/main` `9cb62b7` (PR #145 / #143) resolved a single `CHANGELOG.md` conflict; re-ran
  `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_plot_canvas_scales.py tests/test_geo_region_volumes.py`:
  **30 passed, 1 skipped (`real_core`), 0 failed** (7.53s). Combined across all 34 test files: **598 passed,
  13 skipped, 0 failed** (vs. 578 passed, 13 skipped on `main` `9cb62b7`).

## Not verified

- End-to-end rendering against live ARSNT Core (`real_core` test in `test_geo_region_volumes.py`; no Core venv in this
  workspace).
- Interactive desktop rendering on a physical display (verified offscreen via `QT_QPA_PLATFORM=offscreen`).

## Blockers and next step

- No blockers.
- Next step: independent review by ChatGPT on the PR, then maintainer approval and merge. Once #144 is merged, #143's
  live-Core test checks the drawn region map and volume axis end to end.
