# Baseline and evidence

The starter adapter was based on ARSNT agugun/arsnt commit `9b791192310decf88d4cad3f88166cea3fc97344`. S01 identified and tested the locally installed ARSNT 1.1.0 release wheel against a fresh schema 24 workspace. See [the S01 handover](handover/S01.md) for the exact release commit and runtime evidence.

## Source interfaces

- [CLI](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/cli.py#L760): study list uses text, status supports JSON, data show supports JSON with return code 2 when not all modelers are ready. Results open --study NAME is available for later integration.
- Studio reads study, task, request, event and open feedback records using the field and filtering semantics of the ARSNT 1.1.0 study board. [Core study status](https://github.com/agugun/arsnt/blob/215df661ded4fd048a40a24331542bb1048c085e/arsnt/core/studies.py#L306)
- [Database connection](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/core/db.py): normal connection can migrate old databases; starter uses a separate read-only SQLite connection for board queries.
- [Configuration](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/core/config.py): [paths] database and file_store; studies are in file_store/studies. Starter requires explicit absolute paths and does not implement legacy config discovery.

## Evidence and remaining risks

Before repository bootstrap, seven fixture tests and the compile check passed. S01 subsequently ran the tests and a native desktop smoke test on Ubuntu Wayland. Windows and WSLg compatibility remain unverified.

S02 gates the board on schema 24; for 1.2.0 the Core commands are gated on Core's contract (`arsnt contract --json`, revision 1), no longer on the 1.1.0 version string and `schema_by` metadata. The board uses version-specific SQL. Prefer a supported read facade when one becomes available. The CLI inventory is a separate manual observation. Its compatibility checks run before launch, and Core opens the database again when the command starts. Workspace browsing is scoped to the study directory. [S02 verification](handover/S02.md)

S04 uses Core's `data show` for loaded readiness and `data check` for a separate observation of the raw inbox. Core 1.1.0 evaluates the inbox inside a transaction and rolls it back. [S04 verification](handover/S04.md)

The five existing ARSNT master guides are maintained separately; no edits have been made. Assess guide impact before upstream changes.

## Repository bootstrap

The first repository initialization attempt returned HTTP 403. Following maintainer authorization and a permission update, the Git tree write succeeded. The original GPL license is retained. Source, tests and CI configuration were compared with the local starter by Git blob SHA before bootstrap. Documentation was updated for the repository-based installation and current evidence. Remote CI results and GUI verification are separate gates.
