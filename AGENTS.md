# ARSNT Studio contributor instructions

These instructions apply to humans and to the authorized AI development clients working in this repository: Claude
Code (`claude`), Codex CLI (`codex`) and Antigravity CLI (`agy`). Codex and Antigravity read this file directly;
Claude Code reads it through `CLAUDE.md`. There are no other instruction files: client-specific notes go here, under
"Client notes", never in a competing copy. These instructions govern development, not the engineering agents'
runtime permissions or a workspace's own instructions.

The maintainer owns decisions, scope, review and release approval. Studio is an independent repository; ARSNT Core
(agugun/arsnt) follows its own [AGENTS.md](https://github.com/agugun/arsnt/blob/main/AGENTS.md), and work spanning
both follows both.

## Repository workflow

- Read the issue with its comments, the current branch and the source before changing anything. The decision is what
  the issue and its comments say. Don't create duplicate issues or competing source-of-truth documents.
- Discuss new work in the conversation first. Draft the issue there, and publish it only on the maintainer's
  go-ahead: the repository is public. An agreed issue goes in the milestone of the release it's planned for (such as
  `1.2.0`); `X.Y.Z-pub` milestones hold the publication work after release X.Y.Z, with no code changes.
- Branch from `main`: `feature/<n>-<slug>` or `fix/<n>-<slug>`. Open a pull request into `main` that says
  `Closes #<n>`, and add a CHANGELOG entry under `## Unreleased` ending with `(#<n>)`. Every pull request closes an
  issue (the `issue` check).
- `main` is protected: no direct or force push, and a pull request merges only with the `issue` and `backend-tests`
  checks passing. Never merge, tag, publish, force-push or change access without specific authorization.
- Before pushing more commits to a pull request's branch, check it is still open (`gh pr view <n> --json state`).
  If it was merged, put the commits on a new branch from `main`.
- Record a change of plan, a split or a decision as a comment on the issue.
- Tests: `QT_QPA_PLATFORM=offscreen pytest -q`. Opt-in integration tests read `ARSNT_STUDIO_*` variables and need a
  disposable workspace. Record the actual outcomes, skipped checks and blockers.
- Each client ends its commit messages with its own `Co-Authored-By:` trailer. Don't rewrite pushed commits to add
  one.

## Engineering boundary

- ARSNT Core owns calculations, validation, workflow state, model versions, data provenance and approvals. Studio
  must not duplicate or bypass engineering logic, fabricate missing inputs, relax tolerances, or write engineering
  state to SQLite directly.
- Studio reads Core through the isolated adapter and Core's declared contract (`arsnt contract --json`). Review the
  exact Core commit and the contract before changing the adapter, and report unsupported versions, schemas and stale
  observations explicitly.
- Any write goes through a supported Core operation, with Core's human review controls. Never give an external AI the
  human approval identity.
- Never change ARSNT Core or ResInsight as a side effect. A Core change is its own issue in agugun/arsnt, made under
  that repository's rules.
- No mandatory AI provider, REST server, database or simulator. ResInsight remains the external post-processing tool.
- Never commit real studies, credentials, private links, restricted data, local configuration or personal details.
  Use public or synthetic fixtures, with workspace paths replaced by placeholders.
- Keep UI and engineering tests separate. UI tests and source review don't establish field-model accuracy.

## Shared development across the three clients

- **One implementation owner per issue.** The client starting work says so on the issue, with its branch. Another
  client picks the work up only after the owner's handover, or when the maintainer reassigns it.
- **Separate working copies.** Each client works in its own branch and worktree, with its own disposable
  workspaces. Never write to another client's scratch workspace, or to a shared test study in parallel.
- **Handover.** Each task records its handover in `docs/handover/`: `S0n.md` for the S-tasks (#1–#6, with a new
  `## <release>: …` section for later checks), and `issue-<n>.md` for other issues. A handover states:
  - the client and the issue;
  - both repository revisions (Studio and Core commits) and the installed package versions;
  - the workspace fixture and how it was built, with no private paths or data;
  - the exact commands and the observed results, including the counts of passed and skipped tests;
  - what was not verified, the blockers, pending approvals and the next exact step.

  The issue gets a short comment linking the handover. An issue that is a check, not a change, may carry the results
  there instead.
- **Independent review.** When practical, a pull request is reviewed by a different client than the one that wrote
  it, before the maintainer merges it. The reviewer records the review on the pull request as a comment naming the
  client and the commit reviewed, the findings, and the verdict: no findings, findings fixed, or findings open. A
  release needs it. Review covers the code; runtime verification is recorded separately, and neither replaces the
  maintainer's approval.
- **Disagreement.** If clients reach conflicting decisions, stop and surface the conflict on the issue. The
  maintainer resolves it.
- **Evidence.** Keep old evidence distinct from new: a result recorded for one release stays labelled with its
  revisions, and is never relabelled as a new result. A release's evidence is collected in
  `docs/handover/<version>-evidence.md`.

## Documentation

Studio's user-visible behavior is documented in ARSNT's five Google Docs guides, governed by Core's
[AGENTS.md](https://github.com/agugun/arsnt/blob/main/AGENTS.md). Record each issue's documentation impact in its
**Docs** field, and each pull request's actual review state. No client edits the guides, or the protected Command
Reference, without the maintainer's authorization.

## Client notes

- **Claude Code:** `CLAUDE.md` only points here.
- **Codex CLI:** in a workspace that isn't a git repository, `codex exec` needs the folder trusted (#49). Never pass
  `--skip-git-repo-check`.
- **Antigravity CLI:** start interactive sessions with `agy -i`; without it, the CLI exits at once.
