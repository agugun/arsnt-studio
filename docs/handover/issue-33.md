# Handover: #33, preview and send selected engineering evidence to an AI client

Built on Studio `main` at `29b5f74`, Linux. Clients: Claude Code 2.1.346, Codex CLI 0.174.0, Antigravity CLI 1.5.30.

## What it does

The **Ask AI about Evidence** dock (View menu; tabbed with the Info and AI Console docks) has these parts:

- **Status line:** client and its path, transport, observed state and current task.
  - The observed state is idle, a console turn running, or the terminal as tmux shows it: running, attached or
    detached, waiting on a dialog, or none.
  - The status always says "Sign-in: not checked": installation says nothing about sign-in, and Studio doesn't guess.
- **Attachments**, each recording the study and the record's IDs and state:
  - the selected workflow task;
  - the selected review feedback;
  - the workbench's pinned QC finding or plot point, with the point as Core's review API describes it (units when
    Core gives them);
  - the selected artifact (path and SHA-256).

  Each one can be ticked or unticked.
- **Request:**
  - Explain: change nothing.
  - Investigate: read-only.
  - Propose changes: not applied; the human decides through Core.

  There is no "act" type; actions stay with the workflow's own commands. Every prompt says that Core's permissions and
  human review gates apply and that its wording is only guidance.
- **Preview:** "Build Preview" writes the exact prompt, which can be edited.
  - Send sends that text, edits included, after one confirmation that names the size, the attachment count, the client
    and the transport.
  - If an attachment, the request or the question changes after the preview was built, Send is disabled until the
    preview is built again.
- **Checks:**
  - A refresh marks any attachment the board contradicts as STALE and unticks it: another study, a task that moved
    on, a closed finding, a version whose status changed, a changed artifact.
  - Send reads the study again first, so stale evidence is never sent.
  - Connecting another workspace clears everything.
- **Transports:** both of #24's.
  - Reuse terminal has the #40/#42 pane checks.
  - The console header names the evidence ("Claude Code · evidence: Task run (done)"), linking the reply to it; the
    board refreshes after the turn.

The console transport now closes the client's stdin after starting it: Claude Code waited 3 s for input and warned
about it.

## Evidence

- Tests: `QT_QPA_PLATFORM=offscreen pytest -q`, **128 passed, 8 skipped** (the opt-in integration tests).
  `tests/test_evidence.py` covers:
  - each source;
  - the prompt;
  - recheck messages;
  - the preview being exactly what is sent, edits included;
  - cancellation;
  - evidence that moved on before Send;
  - study and workspace switches;
  - an unavailable client and a stale board;
  - the console transport with the reply linked and a single confirmation;
  - the pinned plot point.
- Live, offscreen Studio on a scratch SPE1/SPE9 workspace built through Core:
  - Task `run (done)` was sent as an Explain request to the real Claude Code over the console. The reply described run
    #1 from the evidence and said what it had not verified with Core.
  - The board refreshed, and the database was byte-identical before and after.
- Live console ping after the stdin change:
  - Claude Code: `PONG` in 3 s, no stdin warning.
  - Antigravity: `PONG` in 9 s.
  - Codex: refused, see below.

## Not verified, and found

- **Codex refused the console turn:** "Not inside a trusted directory and --skip-git-repo-check was not specified".
  The scratch workspace is neither trusted by Codex nor a git repository. Codex exits 1 (corrected: an earlier note said
  0, which was a `tail` in the check's pipeline), so Studio showed the message and `[finished with code 1]`, without a
  way out. Studio doesn't pass `--skip-git-repo-check`, which would bypass Codex's own check. #49 adds the recovery
  steps (maintainer decision on #24).
- The plot-point attachment was tested with a stand-in pin, not a real click in a live review workbench session.
- No screenshots attached.
