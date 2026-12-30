# Handover: Issue #298 — Init QC: maps and cross-sections of the initial state

- **Client:** Claude Code
- **Issue:** agugun/arsnt-studio#298 (part of #283, item 3); Core side agugun/arsnt#747, PR agugun/arsnt#748
- **Branch:** `feature/298-initial-state-slices`
- **Revisions:** Studio `main` `2ed39c2`; Core branch `feat/747-init-state-slices`, not merged when this was written
- **Environment:** the `s01` worktree's virtual environment, `QT_QPA_PLATFORM=offscreen`

## Changes

- **Initial State** tab (`init_state_view.NativeInitStateView`), a subclass of the run's restart state view. It reads `arsnt deck init-state` when the tab is opened. No step choice and no wells.
- `sim_state_view`, `sim_state_data` and `backend` take the owner of the state, a run or a deck. What Studio asks Core for a run is unchanged.
- Every answer's `view_sha256` must be the one the page shows. Otherwise nothing is drawn and the tab asks for a refresh.
- A cell opened in the geo model from here is recorded as coming from the initialization, not a simulation run. That also corrects the label for cells opened from the well connections (#291).
- The tab asks for no height of its own: the workbench scrolls its pages at the tallest one's preferred height, so a taller tab stretched the geo model's canvas too.

## Verification

- **Full suite**, in six parallel parts: 1289 passed, 27 skipped, 0 failed.
- **Real Core answers:** 2 listings and 18 slices for SPE1 and SPE9, recorded from Core's `tests/test_init_state.py` on real OPM Flow, were accepted and drawn. Core's declared contract was checked too. The page was rendered offscreen and looked at.

## Not verified

- Studio calling Core's command line on a real workspace, and an interactive desktop session.

## Next

- Merge agugun/arsnt#748 first, then this.
- `tests/fixtures/contract-1-schema-27.json` doesn't list `deck init-state`: its refresh is Antigravity's (#108).
