# Studio #222: a restart state cell opened in its geo model (M2 linked cell selection)

**Owner:** Claude Code.
**Decisions:** D1–D6 as approved on the issue. A cell Core lists as active on one side only is offered the link, with a notice quoting Core (maintainer's answer).
**Branch:** `feature/222-linked-cell`, started on #219's branch (5fd80c1) and brought up to date with Studio `main` 8cc30e1 once PR #221 merged.
**Core:** agugun/arsnt#550, PR agugun/arsnt#553 (merged). The fixture was recorded from its branch (ca2d5c8), the same code as merged.

**Environment:** Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

- **`arsnt_studio/sim_state_data.py`:**
  - **`parse_listing`:** also checks Core's `geo` (#550), kept as `geo_link`:
    - the deck, and the geo version's id, name, version and dims;
    - the run's dims, `same_dims` and `geometry`;
    - whole counts, with the listed cells matching the counts up to `listed_up_to`.
    - A null `geo` needs Core's reason. An older Core, with no `geo`, gives `geo_link` None, and the tab says to update Core.
  - **`geo_text`:** the panel's "Geo model" row, as Core gives it, including "geometry not compared" and where ACTNUM came from.
  - **`cell_link(listing, ijk)`:** D3. Whether "Open in geo model" is offered, and its notice, from Core's comparison alone:
    - **Offered:** same dimensions with ACTNUM compared.
    - **With Core's words:** a cell listed as "active in the geo model only" or "active in the run only".
    - **Beyond the list:** a cell not in a capped list says its status is not known.
    - **Not offered:** dimensions differ, ACTNUM not compared, no geo version, or an older Core; with Core's reason.
- **`arsnt_studio/sim_state_view.py`:**
  - **A click pins the slice's cell:** marked with a diamond, and given as `I i  J j  K k   KW value unit` in a "Pinned cell" row.
  - **The offer:** the button and notice follow `cell_link`. The pin belongs to its slice: a new step, keyword, axis or index takes it off. The zoom is kept when the marker is drawn.
  - **The link:** `open_geo_cell(version_id, [I, J, K], "from run #n, step …")` is emitted.
  - **`StateCanvas.cell_at`:** shared by hover and click.
- **`arsnt_studio/workbench.py`:**
  - **`open_geo_cell`:** selects the geo version in the model list and opens it through the normal load path (`_emit_open_selected`), keeping `_pending_cell`. A version not in the list is said in the tab, as for comments.
  - **Once the revision's first view is up** (`_after_session_view`, like `_pending_comment`):
    - the layer map at the cell's layer, Core's default keyword;
    - then the cell pinned (`cell i,j,k from run #n, step …`, IJK only), with the evidence source "ARSNT simulation run restart state, … (Core)".
    - A cell outside the revision's grid is said and not pinned. A revision with no layer map pins it on the view shown, with a notice.
  - **Dropped:** a pending cell is dropped when the stored simulation view moves to another run, or when a comment is opened instead.
  - **Untouched:** `sim_view.py`, `sim_data.py` and their tests.

## Tests and tools

- **`tools/record_sim_state_fixture.py`:** now needs Core at #550. Each case gets its own scratch workspace, with the deck's geo version set up by Core's own `_geo` test helper:
  - **main:** no ACTNUM registered, so cell (2, 2, 1) is active in the geo model only. It holds all of #219's slices, with the same values; only paths and file times changed.
  - **`same`:** the run's ACTNUM registered on the geo version.
  - **`dims`:** a 2 x 2 x 2 geo version.
- **`tests/test_sim_state_link.py` (new):** 17 tests covering:
  - the panel text;
  - refusals;
  - every offer case;
  - the capped list;
  - a real click pinning and marking the cell;
  - the pin leaving with its slice, zoom kept;
  - the workbench opening the geo version at the layer with the cell pinned;
  - a cell outside the grid;
  - a version not in the list;
  - a cell asked from another run dropped.
  - **A stand-in:** the workbench end replays Core's recorded 2 x 2 x 2 geo review (`geo-comments-2x2x2.json.gz`) in place of the run's geo version.
- **`tests/test_sim_state.py`:** paths updated. The `real_core` test now also compares the two extra listings, and skips on a Core older than #550.

## Commands and observed counts

- **`tests/test_sim_state_link.py` + `tests/test_sim_state.py`:** 36 passed, 1 skipped. With Core #550 on `PYTHONPATH`, the `real_core` test passes.
- **Full regression, file by file (`test_review_decision.py` separately):** 928 passed, 24 skipped, 0 failed.

## Not verified

- **The workbench end on the run's own geo version:** Core's synthetic geo version has no grid file a review session could load, so a recorded 2 x 2 x 2 session stands in.
- **Real runs:** OPM Flow with MINPV deactivating cells.

## Next step

Both dependencies have merged (Core PR agugun/arsnt#553, Studio PR #221). ChatGPT reviews at the end of the release.
