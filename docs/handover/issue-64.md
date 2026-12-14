# #64: ResInsight doesn't inherit Studio's Qt platform

Client: Claude Code. Found during the #58 live check. Studio `main` `50a8e4c`, Core `main` `4ff3e86`, ResInsight at
`~/.local/opt/ResInsight` (Linux build, `xcb` plugin only), Ubuntu 26.04.1 (GNOME Wayland).

## Change

`app.viewer_environment()` gives Core's launch command Studio's environment without `QT_QPA_PLATFORM`. Core then
sets its own default, `xcb` (`arsnt/viewer.py`), for ResInsight. The rest of the environment is passed on unchanged.
Nothing in Core changes.

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 181 passed, 8 skipped.
  - The new test sets `QT_QPA_PLATFORM=wayland` and checks what the launch command receives: no platform variable,
    and the rest of the environment intact.
  - With the fix removed, the test fails because the command receives `wayland`.
- Live, with `QT_QPA_PLATFORM=wayland`, Studio running natively on Wayland and the #30 SPE1/SPE9 workspace:
  - SPE9's run #2 opened, and ResInsight was still running after 5 s;
  - `/proc/<pid>/environ` showed `QT_QPA_PLATFORM=xcb`;
  - ResInsight was then closed by its process ID.
- Before the fix (#58's live check), the same launch exited at once with "Could not find the Qt platform plugin".
