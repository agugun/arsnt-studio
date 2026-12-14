# #57: every Core refusal readable, and logged in full

Client: Claude Code. Follow-up to Codex's independent review of #55. Studio `main` `a80c38d`, Core `main` `4ff3e86`.

| Finding | Held? | Change |
| --- | --- | --- |
| A refusal with only `spoken_summary` still showed raw JSON | **Yes**: Core answers many refusals that way (for example `arsnt/cli.py`, "Study X has no deck yet", and the viewer's and forecast's refusals) | `core_failure_message` shows `message`, else `spoken_summary` |
| The log kept one stream when Core wrote both | Yes (`stderr or stdout`) | `core_output_for_log` logs both, labelled `[stdout]` and `[stderr]` |
| `--config '~nobody/…'` raised before any warning | **Yes**: `expanduser()` raises `RuntimeError` | `config_file_exists` counts it as not found |

## Evidence

- `QT_QPA_PLATFORM=offscreen pytest -q`: 152 passed, 8 skipped. `tests/test_readable_failures.py` covers each finding, with
  Core's answer shape taken from its source.
- Live, with Studio offscreen and Core `main` on the #25 scratch workspace:
  - `Studio('~no-such-user-xyz/arsnt.toml')` showed "ARSNT configuration not found".
  - Running NORNE's simulation before its deck showed "Workflow action refused": "Run the simulation (NORNE): Study
    NORNE has no deck yet: the deck task isn't done.", and the log labelled the stream.

## Not verified

A live refusal with only `spoken_summary` in JSON: the paths giving one (a fluid build missing its tolerance, a
forecast scenario failing) can't be produced on demand here. Core's plain-text refusals were shown as they are, as
before.
