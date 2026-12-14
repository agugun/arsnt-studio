# Changelog

## Unreleased

- One set of instructions for Claude Code, Codex CLI and Antigravity CLI: `AGENTS.md` is finalized to match Core's workflow, with rules for issue ownership, handovers and independent review between clients, and `docs/handover/1.2.0-evidence.md` reconciles #1–#6 with their recorded evidence for the 1.2.0 release (#23).
- When Codex refuses an AI Console turn because it doesn't trust the workspace (not a git repository), Studio now says what to do: open Codex once in the workspace and answer its trust question, or make the workspace a git repository. Studio still never bypasses Codex's check (#49).
- Recorded the 1.2.0 check of the collaboration views against Core on SPE1 and SPE9: requests, feedback threads and pending reviews match Core after refresh and study switching, and inspecting them changes no record (#5).
- Recorded the 1.2.0 desktop startup check from a clean installation: PySide6 6.12.1 from PyPI, the suite passing with the installed package, and native Wayland startup on SPE1 and SPE9 with every config source (#1).
- Recorded the 1.2.0 check of the artifact catalog against Core on SPE1 and SPE9: run paths match, missing and stale artifacts show as such, and initial-state and static grids aren't catalogued, a known gap left for a later release (#3).
- Ask AI about Evidence: attach the selected task, review feedback, pinned QC finding or plot point, or artifact; choose Explain, Investigate (read-only) or Propose changes (not applied); preview the exact prompt, edit it, and send it to the selected client through either transport. Attachments that the board contradicts are marked stale and never sent, the study is read again before sending, and the client's sign-in is never assumed. The AI console also closes the client's stdin, so Claude Code no longer waits 3 s for input (#33).
- Open in ResInsight opens only the study's own run, initial state or geo static grid, by its ID: the actions name the record, Studio checks it again against the database just before the launch, and Core is never left to choose a run. Studio reports the process start apart from whether ResInsight is still running 5 seconds later (with its log if not), and each refusal comes with a recovery step (#30).
- Send to AI no longer answers an AI client's folder-trust dialog: before the paste and before Enter, Studio reads the reused terminal's screen and sends nothing while the client shows a dialog, saying to answer it in the terminal first. Before, Enter trusted the folder in Codex and Antigravity, and made Claude Code exit (#42).
- Send to AI no longer pastes into a tmux pane that isn't running the AI client: a pane is used only when it is alive, runs the client in the foreground and is in the workspace; it is checked again before the paste and before Enter, and addressed by its stable pane ID. A session whose client exited gets nothing and an explanation (before, the prompt ran as a shell command). Each send has its own tmux buffer, so simultaneous sends keep their own text (#40).
- Test Data Readiness against Core's real output for a study loaded from a deck-extract package (agugun/arsnt#329), a refused package and an incomplete inbox: every Core finding is shown under its modeler, including the package's provenance and partial coverage, with Core's readiness and nothing added (#4).
- Check ARSNT Core by its contract (`arsnt contract --json`: contract revision 1, schema 24, a current workspace database) instead of the 1.1.0 version string and `schema_by` metadata, which rejected every ARSNT 1.1.1 install; show Core's recovery message otherwise. Read the review workbench link and the ResInsight result from Core's `--json` output instead of its messages. Needs ARSNT 1.2.0 or later (agugun/arsnt#325) (#2).
- Align Studio version with ARSNT Core `1.2.0` (`1.2.0.dev0`); add ResInsight-style Project Tree layout (hiding duplicate tab bars), native PySide6 QC & Core-gated approval workbench, ResInsight launcher, per-item workflow actions, and unified **Send to AI** (`tmux` terminal reuse + top AI Client toolbar) for the three active ARSNT clients: Claude Code, Codex CLI, and Antigravity CLI (#21).
- Add offscreen desktop smoke tests and disable stale-board actions (#1).

- Introduce independent native PySide6 Studio development preview.
- Add read-only ARSNT study board, workspace and requests explorer, optional CLI inventory, and AI handover.
- Add synthetic backend regression tests and GitHub Actions test workflow.

GUI runtime, real ARSNT integration, compatibility and distribution are not yet verified.
