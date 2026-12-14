# #59: evidence is sent exactly, to a session without reviewer tools

Client: Claude Code. Follow-up to Codex's independent review of #45. Studio `main` `2f9fa40`, Core `main` `4ff3e86`,
Codex CLI 0.174.0, Claude Code 2.1.346, Antigravity CLI 1.5.30, Ubuntu 26.04.1.

| Finding | Change |
| --- | --- |
| A client whose own config has Core's reviewer server gets the evidence (maintainer's option 1) | `ai_dispatch.reviewer_server_config` reads the configs the client takes MCP servers from: user (`~/.claude.json` with its local scope for this workspace, `$CODEX_HOME`/`~/.codex/config.toml`, `~/.gemini/config/mcp_config.json`, `~/.gemini/antigravity-cli/settings.json`, `~/.gemini/settings.json`) and workspace. A server named `opm-reviewer`, or any started with `--profile reviewer`, blocks every send and launch: evidence, plain prompts in both modes, and the sign-in terminal. The refusal names the file. |
| Evidence goes stale while the confirmation is open | After Yes, the blocker, client, ticked evidence and preview are compared again, and the study is read again. |
| Recheck misses a changed note, a resubmitted QC report, an already-stale artifact | The task's note is compared, and for feedback, QC findings and plot points so is the version's QC report (file ID and SHA-256, from Core's `files`). A stale-reference artifact is refused, because its task is being redone. |
| Switching workspace keeps the question | It is cleared with the evidence. |
| Plot pins drop Core's values | The pin keeps Core's `describe` as `values` next to its label, through the real click handler. |
| Two terminals of the client: Studio picks one | Two qualifying panes, in Studio's own session or among the others, are refused with their names. Studio's own single session is still preferred. |
| Two configs in one folder | The prompt names the config and asks the client to say so if its tools read another one. |
| Exact-preview tests stop before the transports | The builders and the tmux paste no longer trim. The preview has no trailing newline. Tests follow the text into the console client's argv and into a real tmux pane. |

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 177 passed, 8 skipped. Every test now has its own home folder
  (`conftest.own_home`), so the developer's client configs never decide a result.
- Live: a copy of the SPE1/SPE9/NORNE workspace, set up with `arsnt setup --client codex,antigravity` and a
  scratch home.
  - The reviewer server was added the way Core tells a reviewer to: `claude mcp add-json -s user`,
    `codex mcp add`, and Core's `reviewer-mcp.json` copied to Antigravity's user file.
  - Studio refused all three clients, in both terminal and console mode, naming each file. Nothing was started, no
    process or terminal, and no confirmation was asked.
  - After `codex mcp remove opm-reviewer`, Codex was ready to send again.
  - The real `~/.claude.json` and `~/.codex/config.toml` were checked afterwards: neither has the reviewer server.

## Not done

- Studio checks the files the clients document. A server added some other way, such as a client's command-line flag
  or an enterprise policy file, is not seen. Core's permissions remain the enforcement.
- The User Guide's AI section is agugun/arsnt#326's.
