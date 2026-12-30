# Handover: Issue #300 — Init QC: density, bubble point and hydrostatic profile plots

- **Client:** Claude Code
- **Issue:** agugun/arsnt-studio#300 (part of #283, items 1 and 3); Core side agugun/arsnt#751, PR agugun/arsnt#752
- **Branch:** `feature/300-hydrostatic-plots`
- **Revisions:** Studio `main` `adde26c`; Core branch `feat/751-hydrostatic-profile`, not merged when this was written
- **Environment:** the `s01` worktree's virtual environment, `QT_QPA_PLATFORM=offscreen`

## Changes

- **Densities** and **Hydrostatic Difference** tabs, sharing the region choice with the other tabs by depth.
- **Depth Profiles:** Core's hydrostatic profile, and bubble and dew point, on the pressure axis.
- **Depth bins CSV and table:** the new values, where Core gives them.
- A missing item shows Core's reason. With an older Core, the existing figures, notes and CSV are as before.
- The Initial State tab needed no change for the new arrays.

## Verification

- **Full suite**, in six parallel parts: 1304 passed, 27 skipped, 0 failed.
- **Real Core output:** `tests/fixtures/init-hydrostatic.json.gz` holds the `depth_profiles` of SPE1 and SPE9 from Core's branch on OPM Flow 2026.04. The plots were rendered offscreen and looked at.
- **Page height:** the same as `main`'s with the same datasets.

## Not verified

- An interactive desktop session, a remade view in a real workspace, and a real deck with Rv (dew point) in Studio.

## Next

- Merge agugun/arsnt#752 first, then this.
- `tests/fixtures/contract-1-schema-27.json` needs no change for this: Core's declaration is the same.
