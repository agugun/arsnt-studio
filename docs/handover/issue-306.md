# Handover: Issue #306 — Init QC: mobile water above the OWC

- **Client:** Claude Code
- **Issue:** agugun/arsnt-studio#306 (part of #283, item 4); Core side agugun/arsnt#766
- **Branch:** `feature/306-mobile-water`, built on `feature/304-init-zones` (#305)
- **Revisions:** Core branch `feat/766-init-mobile-water`, built on agugun/arsnt#761; neither merged when this was written
- **Environment:** the `s01` worktree's virtual environment, `QT_QPA_PLATFORM=offscreen`

## Changes

- **Mobile Water** tab (`mobile_water_view`, `mobile_water_data`): a plot by depth of the pore volume above the OWC and the part with mobile water, a table with a row per equilibration region, and a CSV of the regions and depth bins. It reads `arsnt deck init-mobile-water` when opened.
- `init_core_tab.InitCoreTab` holds what this tab and By Zone / Layer share: the read, stopping it, and the check that an answer is of the view the page shows.
- `NativeInitQCView.core_tabs` lists the tabs with their own Core command.

## Verification

- **Full suite**, in six parallel parts: 1347 passed, 27 skipped, 0 failed.
- **Real Core output:** `tests/fixtures/init-mobile-water.json.gz` holds Core's declaration and its answers for SPE1 and SPE9 on OPM Flow 2026.04. The tab was rendered offscreen with SPE9 and looked at. Page height is unchanged.

## Not verified

- Studio calling Core's command line on a real workspace, a deck with end-point scaling in Studio, and an interactive desktop session.

## Next

- Merge order: agugun/arsnt#761, #305, Core's pull request for agugun/arsnt#766, then this.
- The contract fixture doesn't list `deck init-mobile-water`: its refresh is Antigravity's (#108).
