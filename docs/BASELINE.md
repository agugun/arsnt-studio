# Baseline and evidence

The starter adapter was based on ARSNT agugun/arsnt commit `9b791192310decf88d4cad3f88166cea3fc97344`. S01 identified and tested the locally installed ARSNT 1.1.0 release wheel against a fresh schema 24 workspace. See [the S01 handover](handover/S01.md) for the exact release commit and runtime evidence.

## Source interfaces

- [CLI](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/cli.py#L760): study list uses text, status supports JSON, data show supports JSON with return code 2 when not all modelers are ready. Results open --study NAME is available for later integration.
- [Study board](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/core/studies.py): study/tasks/requests/events, open feedback and next tasks. The starter does not yet expose open review feedback or core-calculated next tasks.
- [Database connection](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/core/db.py): normal connection can migrate old databases; starter uses a separate read-only SQLite connection for board queries.
- [Configuration](https://github.com/agugun/arsnt/blob/9b791192310decf88d4cad3f88166cea3fc97344/arsnt/core/config.py): [paths] database and file_store; studies are in file_store/studies. Starter requires explicit absolute paths and does not implement legacy config discovery.

## Evidence and remaining risks

Before repository bootstrap, seven fixture tests and the compile check passed. S01 subsequently ran the tests and a native desktop smoke test on Ubuntu Wayland. Windows and WSLg compatibility remain unverified.

The board reader uses SQL derived from the current ARSNT source, not a promised public schema. It is isolated intentionally. Add a version/schema compatibility check and prefer a supported read facade when available. The prototype does not display review approvals, external file-store artifacts, URLs in a dedicated catalog, simulation log tails, or raw inbox completeness. Workspace browsing is limited to the study root; the document opener checks containment. The data inventory is a manual snapshot, not continuously refreshed. Study changes can occur concurrently with CLI inventory; treat these views as observations, not one transactional engineering decision.

The five existing ARSNT master guides are maintained separately; no edits have been made. Assess guide impact before upstream changes.

## Repository bootstrap

The first repository initialization attempt returned HTTP 403. Following maintainer authorization and a permission update, the Git tree write succeeded. The original GPL license is retained. Source, tests and CI configuration were compared with the local starter by Git blob SHA before bootstrap. Documentation was updated for the repository-based installation and current evidence. Remote CI results and GUI verification are separate gates.
