# Handover: #30, open the selected grid, initialization or run in ResInsight

Built on Studio `main` at `e9ef8c9` with Core `main` at `f877fc7`, Linux, ResInsight in `~/.local/opt/ResInsight`.

## What changed

- **Targets are the study's own, by ID.** Run Results opens the board's run by `--run <id>`; Studio no longer passes
  `--study`, so Core never picks the run. The actions name their target ("Run Results — run #1", "Initial State —
  deck #1", "Geo Static View — geo version #1"), or say what's missing.
- **Checked again just before the launch** (`StudyReader.viewer_target`). This re-reads the database and confirms:
  - the study on the board is still the selected one;
  - the run, deck or geo version is linked to that study;
  - a run has finished.

  Otherwise nothing opens and the message says why. Core opens any ID it is given, so this check is Studio's.
- **Launch and viewer state are reported separately.**
  - On launch: "ResInsight started (process N) for <target>: <case file>".
  - Five seconds later: "ResInsight is running (process N)…; Studio cannot see its window", or "ResInsight exited
    within 5 s", with the last lines of its log.
  - ResInsight for Windows started from WSL isn't watched: its process ID isn't a Linux process.
- **Every refusal comes with a recovery step**, keyed to Core's own message: ResInsight not found, no display, run
  not finished, no grid file.
- **No session reuse.** Core starts a new ResInsight for each launch, and Studio doesn't try to reuse one: the
  supported interface can't confirm which case an open viewer shows.
- **Navigation and review state are unchanged** by a launch: same tab, same selection.

## Evidence

Tests: `QT_QPA_PLATFORM=offscreen pytest -q`, **119 passed, 8 skipped** (the opt-in integration tests).
`tests/test_resinsight_targets.py` covers two studies whose run, deck and geo IDs interleave:
- each study's own targets, and refusals for the other study's records and for an unfinished run;
- a study switched before the launch;
- each Core refusal with its recovery step;
- a viewer that stays up and one that exits at once, the latter with its log;
- unchanged navigation.

Native, on a scratch workspace built through Core (SPE1 and SPE9 with all four models, the deck and a finished run;
SPE1 owns run, deck and geo #1, SPE9 owns #2), through Studio's code path into real Core and ResInsight:

| Study | Target | Case Core opened | Still running after 5 s |
| --- | --- | --- | --- |
| SPE1 | run #1 | `runs/run1_SPE1/SPE1.EGRID` | yes |
| SPE1 | deck #1 initial state | `init_views/SPE1_deck1/INIT_SPE1.EGRID` | yes |
| SPE1 | geo #1 static grid | `qc/geo_SPE1_Geo_v1/static/STATIC_SPE1_GEO_V1.EGRID` | yes |
| SPE9 | run #2 | `runs/run2_SPE9/SPE9.EGRID` | yes |
| SPE9 | deck #2 initial state | `init_views/SPE9_deck2/INIT_SPE9.EGRID` | yes |
| SPE9 | geo #2 static grid | `qc/geo_SPE9_Geo_v1/static/STATIC_SPE9_GEO_V1.EGRID` | yes |

- SPE1's run #2, SPE9's run #1, SPE1's deck #2 and SPE9's geo #1 were refused as other study's records.
- SPE9's run with its EGRID moved aside: Core said "Nothing to open: run 2 of deck SPE9." (exit 2), shown with the
  grid-file recovery step.
- `resinsight_bin` pointing at a missing file: Core's install hint, with its recovery step.
- Each ResInsight log was empty, and every viewer was closed afterwards.

## Not verified

- What each ResInsight window showed: the check confirms the process, not the view.
- ResInsight for Windows from WSL.
- Screenshots: none attached.
- Core's "Nothing to open: run 2 of deck SPE9." doesn't say the grid file is missing. Studio's recovery step covers
  it; a clearer message would be a Core change.
