# Studio #133 — M0D.1 native geo I/J sections, map-to-section navigation and Core cell identity

Claude Code owns this slice. It's the first geology slice under #98 and #106, taken over from ChatGPT's handover (#98 comment 7958678778). Branch `feature/133-geo-sections` from Studio `main` 6cf76e2; commits 9e788e4 and 27d1357, plus this handover. Core reference: agugun/arsnt `main` 3017ccc (1.2.1 plus #496). There's no Core change and no contract change; the existing review API (`/api/meta`, `/api/view`, `/api/locate`) is used as it is.

Environment: Linux container, Python 3.13.18, PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0, `QT_QPA_PLATFORM=offscreen`. Core's venv: arsnt 1.2.1 (editable at 3017ccc), plotly 7.2.0, numpy 2.5.5.

## Found in the audit

Core's figures (plotly 6 and later) carry their arrays as plotly typed arrays (`{"dtype", "bdata", "shape"}`). `NativePlotCanvas` read only plain lists, so a real Core layer map or section drew no cells at all: sampled pixels showed only the background. The existing workbench test used hand-written plain lists, so it never caught this. The canvas now decodes the dtypes plotly writes (i1, u1, i2, u2, i4, u4, f4, f8, little-endian) and the `shape`. An array it can't read clears the plot with a stated error; nothing is guessed.

## What changed

- `arsnt_studio/plot_canvas.py`: `decode_typed_array`, `decode_figure`, `TypedArrayError`. `set_figure` decodes before drawing.
- `arsnt_studio/workbench.py`, section controls:
  - **Through:** Cell (I, J), or Well where the model has wells. Well comes first, as before.
  - **I and J:** bounded 1-based, 1..nx and 1..ny from Core's `meta.grid`, defaulting to Core's own middle column.
  - **Along:** "I (row J fixed)" is Core's `x`; "J (column I fixed)" is `y`.
  - Property and log10 are unchanged.
- Map-to-section navigation:
  - After Core's `/api/locate` names a cell, "Section along I" and "Section along J" open that cell's sections. The property and the pinned anchor are kept.
  - Studio never turns a click into IJK itself.
  - A section whose echoed `cell` or `along` differs from the request isn't drawn, and the mismatch is said.
- Pinned cell line: Core's `describe.cell.ijk`; active or "inactive (ACTNUM 0)" only when Core states it; the property's value, or "not in this revision" when Core lists none. A `describe` of another shape shows Core's anchor alone.
- Basis line: "Physical coordinates (Core areal grid)" or "Grid-index view (i, j: cell indices, not distances)", from `meta.areal`. Core's axis titles are given verbatim. "layers by index: no depths in this model" is added for DB-only sections.
- Revision switching:
  - The last view is offered again on another revision of the same model.
  - A property, cell, layer or well that the revision lacks is named in a notice and dropped to the default, never clamped.
  - The pinned anchor and navigation buttons are cleared.
  - Refresh still keeps zoom and pan. The well view still sends its well.
- Cleared view controls are hidden at once, not left drawn until the deferred delete runs.
- `tools/record_geo_section_fixture.py` builds a synthetic 2×2×2 model in real Core and records Core's own answers. `tests/fixtures/geo-section-2x2x2.json.gz` holds 54 calls from Core 3017ccc:
  - v1: PORO and PERMX, ACTNUM with (2, 2, 2) inactive;
  - v2: PORO only.
- `tests/test_geo_sections.py`: 13 replay tests, plus 1 `real_core` test against Core's live `ReviewApp`.

## Commands and results

- Fixture: `.venv/bin/python tools/record_geo_section_fixture.py tests/fixtures/geo-section-2x2x2.json.gz`, run from Core's venv, recorded 54 calls.
- New tests: `QT_QPA_PLATFORM=offscreen python -m pytest tests/test_geo_sections.py`: 13 passed, 1 skipped (`real_core`).
- Live Core: the same command with Core's checkout and its venv's site-packages on `PYTHONPATH`, `-k live`: 1 passed.
- Regression, file by file with a 300 s limit per file, Studio `main` 6cf76e2 (worktree) against the branch. Results are identical except the new file:
  - Every file passes on both.
  - The skips are the same: 6 in `test_package_readiness` and 2 in `test_spe1_integration`, which need a workspace.
  - `test_review_decision.py` exceeded 300 s on both, so it was run separately with no limit: 66 passed on `main` (912 s) and 66 passed on the branch (934 s).
- Totals: `main` 526 passed, 8 skipped; the branch 539 passed, 9 skipped. The difference is the new file: 13 passed, plus 1 `real_core` skip; that test ran separately against live Core and passed.
  - An earlier branch run had 1 failure (`test_evidence::test_a_plot_pin_keeps_cores_values`): `describe` there has another shape. It's fixed in 27d1357, and `test_evidence.py` plus `test_geo_sections.py` now give 32 passed, 1 skipped.
- A full single-process run wasn't used here: this container's GUI tests take several minutes per file. CI is the full run.

## Not verified, limitations, Core dependencies

- Physical-depth sections and corner-point geometry beyond what Core draws were only reviewed in source, not tested here. The fixture model is DB-only, on grid-index axes.
- Core sends full-array figures: bounded slicing and lazy loading need a future Core geo dataset contract (#98, #106). Review calls are synchronous.
- `describe` gives no units for property values, so none are shown.
- The canvas's ticks on a layer-index axis can be fractional (1.2, 1.4…), a general canvas behaviour not changed here.
- No ResInsight, Windows or WSLg check. No G01–G10 completion is claimed.
- Independent review by another client is pending, then maintainer review and merge.

## Next exact step

Independent review of the PR. Then the next slice under #98, after coordination: linking QC findings to cells, or property statistics, depending on what the Core geo dataset contract scopes.
