# Handover: Issue #304 — Init QC: regions and fluids in place by zone and by layer

- **Client:** Claude Code
- **Issue:** agugun/arsnt-studio#304 (part of #283, items 2 and 5); Core side agugun/arsnt#757, PR agugun/arsnt#761
- **Branch:** `feature/304-init-zones`
- **Revisions:** Studio `main` `ccf0feb`; Core branch `feat/757-init-zones`, not merged when this was written
- **Environment:** the `s01` worktree's virtual environment, `QT_QPA_PLATFORM=offscreen`

## Changes

- **By Zone / Layer** tab (`init_zones_view`, `init_zones_data`): a bar plot of one quantity, a table of fluids in place, one of region numbers, and a CSV of each. It reads `arsnt deck init-zones` when opened, and starts on zones where there are any.
- An answer of another view than the page shows isn't drawn. A view no longer the deck's is drawn with a notice.
- `backend._ask_core` runs a Core command for this and for the state slices; what those ask Core is unchanged.

## Verification

- **Full suite**, in six parallel parts: 1331 passed, 27 skipped, 0 failed.
- **Real Core output:** `tests/fixtures/init-zones.json.gz` holds Core's declaration and its answers for SPE1 and SPE9 on OPM Flow 2026.04. Its third answer is the same SPE9 view with three made-up zones, since an imported grid has none.
- The tab was rendered offscreen and looked at. Page height is unchanged.

## Not verified

- A real built geo model with zones, Studio calling Core's command line on a real workspace, and an interactive desktop session.

## Next

- Merge agugun/arsnt#761 first, then this.
- The contract fixture doesn't list `deck init-zones`: its refresh is Antigravity's (#108).
