# #56: reliable AI client recovery steps and terminal launches

Client: Claude Code. Follow-up to Codex's independent reviews of #50 and #53. Studio `main` `0d697b1`, Core `main`
`4ff3e86`; Codex CLI 0.174.0, Claude Code 2.1.346, tmux 3.6, PySide6 6.12.1, Ubuntu 26.04.1 (GNOME Wayland).

## Findings and what changed

| Finding | Held? | Change |
| --- | --- | --- |
| #49's Codex advice ("answer its trust question") | **Yes**: in a scratch folder outside git, interactive Codex asked no trust question and saved no trust entry | The advice is "git init", or the `[projects."<path>"] trust_level = "trusted"` lines for `~/.codex/config.toml` |
| A failed `startDetached` reads as success | **Yes**: it returns `(False, -1)`, which is truthy | `app.start_detached` reads the boolean, for the sign-in terminal, terminal-mode send and re-attach (that one now logs how to attach) |
| A pane on a sign-in screen can get a prompt | Yes (the screens weren't dialog markers) | Codex's "Press enter to continue", Claude's "Select login method" and its first-run theme screen are dialogs; captured in `tests/fixtures/ai_screens/` |
| The sign-in button follows a workspace switch | Yes | The offer keeps its workspace; connecting elsewhere hides it, and a click elsewhere opens nothing |
| A session left with a shell ignores the client (`new-session -A`) | Yes | `build_sign_in_launch`: no session → a new one running the client; the client already running → attach; otherwise → the client in a new window, then attach |
| Signs matched anywhere in the output | Yes | Each sign is matched only on its own stream (Codex: stderr; Claude: stdout), in the client's last 3 lines |

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 149 passed, 8 skipped (the opt-in integration tests).
- Real tmux, a server of the test's own:
  - the three sign-in launch cases;
  - a stand-in client showing Claude's real sign-in screen received nothing.
- The real `startDetached` failure value is tested, with no stub.
- Live, with Studio offscreen and the real Codex CLI 0.174.0 in an untrusted scratch workspace outside git:
  - the console showed the new advice with the workspace path;
  - Codex's config was unchanged.
- The `git init` remedy: on #24, the same workspace made a git repository passed Codex's trust check.

## Not verified

- The trust-entry remedy, with a fresh entry. Writing one means editing the maintainer's `~/.codex/config.toml`. On
  #24, a trusted folder ran console turns.
- Antigravity's sign-in screen: it couldn't be signed out (#24).
