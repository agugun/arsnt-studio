# Handover: Issue #333 — QC pages wider than the default window

- **Client:** Claude Code
- **Issue:** #333 (child of #108)
- **Branch:** `feature/333-run-page-width`

## What changed

- `arsnt_studio/export_menu.py`: `ExportMenuButton`, one menu, available when at least one of its exports is.
- The run page's six exports and the initial state page's nine are in it. Names, wording and the rules for when each is available are unchanged; they are now menu actions, no longer buttons.
- The QC pages share one stack, as wide as its widest page. So the initial state page's row also widened the others.

## Evidence (real desktop, 2027-01-01)

Ubuntu 26.04, GNOME Shell 50.1, 1920 x 1080 at 100%, PySide6 6.12.1 (xcb through XWayland), Core `ab908cd`, real SPE1 and Norne runs.

| Window | Page needs / has, before | After | ResInsight button visible, before | After |
|---|---|---|---|---|
| 1380 x 840 (default) | 1690 / 1064 px | 1064 / 1064 | 0 of 150 px | 150 of 150 |
| Maximised | 1690 / 1604 px | 1604 / 1604 | 72 of 150 px | 150 of 150 |

Full suite, offscreen, in five parallel parts: 1,413 passed, 31 skipped, 0 failed.

## Not verified

Display scaling other than 100%, and a native X11 session. In the default window the plot and the tables still need scrolling down.
