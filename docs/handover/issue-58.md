# #58: the ResInsight target, checked again at launch

Client: Claude Code. Follow-up to Codex's independent review of #44. Studio `main` `a80c38d`, Core `main` `4ff3e86`,
ResInsight at `~/.local/opt/ResInsight`, Ubuntu 26.04.1 (GNOME Wayland).

| Finding | Held? | Change |
| --- | --- | --- |
| The board can open a run Core has since replaced | Yes | A launch from the board (workflow actions, toolbar) passes what the board showed its task recording; `viewer_target` refuses if Core now records something else ("The board is out of date: …"). A run picked from a list (artifacts, a review) is unaffected. |
| A deck two studies use lends one the other's run | **Possible**: Core decks have no study, and a deck task accepts any validated deck | `artifacts.study_runs`: a run is the study's when the study records it (run task, scenarios, history-match confirmation runs), or when it is on the study's own deck (by name, as Core's `deck_flow_options` decides, or recorded by its deck task) and no other study records it. The catalog and the launch check both use it. |
| A run folder symlinked outside the workspace | Yes | A run's folder, and a deck's file, must resolve inside the file store before Core runs. |
| WSL leaves "checking" for good | Yes | A Windows launch, or one with no process ID, gets a final status saying Studio can't check it. |
| A zombie passes the 5-second check | Possible in principle: Core starts ResInsight and exits, so it is reaped elsewhere | `/proc/<pid>/stat` state `Z` counts as exited. |
| Tests could pass with a broken handoff | Yes | A test opens the initial state with its `--deck` ID; the new cases each have a test. |

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 155 passed, 8 skipped.
- Live, with real Core data on the #30 SPE1/SPE9 workspace:
  - **Targets:** all six targets were accepted under the new rules, and each study's run was refused for the other.
    Each catalog lists only its own run.
  - **Reopen:** Core's `study task SPE1 run reopen` keeps the run's ID in the result, so the board's run #1 stayed
    current and opened. A replaced run is covered by the test.
  - **Native launch:** on Wayland, SPE9's run opened and was still running after 5 s. ResInsight was then closed by
    its process ID.
  - **Copied workspace:** the database still pointed at the original's run folders. Studio refused them as outside
    this file store.
  - The workspace was restored from its backup afterwards.

## Found, not fixed here

ResInsight inherits Studio's environment through Core. Started with `QT_QPA_PLATFORM` set to a plugin ResInsight
lacks (it has only `xcb`), for example `offscreen` or `wayland`, ResInsight exits at once. Studio reports that, with
ResInsight's log. Leaving `QT_QPA_PLATFORM` out of the launch's environment would avoid it; that needs its own issue.
