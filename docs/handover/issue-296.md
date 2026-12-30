# Handover: Issue #296 — Init QC: Rs and Rv depth profiles, and saturation histograms

- **Client:** Claude Code
- **Issue:** agugun/arsnt-studio#296 (part of #283, item 3); Core side agugun/arsnt#743, PR agugun/arsnt#744
- **Branch:** `feature/296-rs-rv-saturation-histograms`
- **Revisions:** Studio `main` `4458a9d`; Core branch `feat/743-rs-rv-saturation-histograms`, not merged when this was written
- **Environment:** the `s01` worktree's virtual environment, `QT_QPA_PLATFORM=offscreen`

## Changes

- **Rs and Rv by Depth** tab: Core's `depth_profiles` ratios, each on its own axis with Core's unit and the stored datum, OWC and GOC.
- **Saturation Histograms** tab: Core's `saturation_distributions` bins, by cell count or pore volume, with its own CSV export. Values Core counted outside the bins are stated beside the plot.
- The depth bins table and CSV gain the Rs and Rv columns.
- The EQLNUM region chosen on one tab is now the region of all four tabs that have one. Before, *Depth Profiles* and *Pore Volume by Depth* were chosen separately.
- The contact lines of the depth figures come from one helper, `_depth_axis`.

## Verification

- **Full suite**, in four parallel parts on the final code: 1272 passed, 27 skipped, 0 failed.
- **SPE1 and SPE9 on real OPM Flow:** the complete `deck qc-data` datasets from Core's `tests/test_m3_gate.py`, on Core's branch, were read and drawn. Rs is 1.27 Mscf/stb in SPE1 and 1.388 to 1.39 in SPE9's shallowest bins, and both say Flow wrote no Rv. Each histogram adds up to the region's cells. The two tabs were rendered offscreen for SPE1 and looked at.
- The existing depth and pore volume figures are identical to `main`'s on that SPE1 output.

## Not verified

- An interactive desktop session.
- A real deck with Rv: only synthetic data covers it.

## Next

- Merge agugun/arsnt#744 first, then this.
- `tests/fixtures/contract-1-schema-27.json` doesn't list `saturation_distributions`: its refresh is Antigravity's (#108).
