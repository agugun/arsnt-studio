# ARSNT Studio — independent desktop workbench

Development preview 0.1.0.dev0. This supersedes the ResInsight-fork plan. Studio is a native PySide6 desktop pre-processing workbench; ARSNT Core remains the engineering backend, external AI clients remain optional orchestrators, OPM Flow performs simulation, and ResInsight performs post-processing. No new REST API, web server, database, or fork is required.

## Features

- Open an existing ARSNT `arsnt.toml` configuration and select a study.
- Read task status, dependencies, notes, recorded results, and the latest 100 events from the existing SQLite study board. The selected board refreshes every five seconds. Use **Refresh study list** to look for new studies.
- Review open and resolved agent requests, recorded feedback threads, and models and deck initial states waiting for human review.
- Use **Data readiness** to read the loaded inventory or check the raw inbox separately. Studio displays the modeler readiness and grouped findings returned by Core. The loaded inventory also includes dataset row counts.
- Browse the selected study directory; explicitly open supported documents or the directory in the default OS application.
- View Core-linked model QC reports, decks, study reports and runs on the **Artifacts** tab. The catalog shows missing files and stale workflow references. Select an artifact and confirm before opening it in the default application.
- Preview and copy a continuation prompt for a configured ARSNT client. The prompt contains recorded identifiers and task states. Review comments, request messages and workspace paths stay in Studio.

The database reader opens SQLite in `mode=ro`, applies `query_only`, and takes a read transaction. Studio supports schema 24 with ARSNT 1.1.0 recorded in the database metadata. Before launching either manual data check, Studio verifies the installed CLI release, workspace paths and migration markers. The raw inbox check uses Core's `data check` command, which may hold a write lock while it evaluates the inbox and rolls back its temporary database changes.

The database schema adapter has been exercised with the ARSNT 1.1.0 release on a disposable SPE1 workspace. See [the baseline](docs/BASELINE.md) and [the S02 handover](docs/handover/S02.md) for compatibility details and the integration test.

## First run on Ubuntu / WSL2

Use the same Linux environment in which ARSNT is installed. On Windows, use WSLg for the first desktop test, rather than native Windows access to the Linux database. Do not edit a live SQLite database over a cross-OS network path.

In your existing ARSNT workspace, confirm the backend and a study exist:

```bash
cd ~/ars-agents
arsnt --version
arsnt study list
arsnt study status MyFirstStudy --json
```

Replace MyFirstStudy with an existing study. If none exists, create a disposable SPE1 study using the official guide: `arsnt samples fetch --for spe1` and `arsnt study init StudioSPE1 --sample spe1`. These commands download data and create study state, so run only if desired.

Clone the independent repository (not the ARSNT Core repository). In a fresh shell:

```bash
git clone https://github.com/agugun/arsnt-studio.git
cd arsnt-studio
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q
arsnt-studio --config ~/ars-agents/arsnt.toml
```

Adjust the config path to your workspace. ARSNT should remain on PATH for the optional CLI inventory. Studio has no dependency on importing ARSNT's package. Both database and file_store in [paths] must resolve to existing absolute paths (tilde expansion supported). The config chooser is available in the UI. If the window fails under WSL, check WSLg and Qt platform dependencies against the current PySide6 installation. Do not install system packages automatically without maintainer approval.

## Validation status

The default test suite covers the adapter and offscreen Qt behavior with synthetic fixtures. The [S05 handover](docs/handover/S05.md) records native collaboration verification, and the [S04 handover](docs/handover/S04.md) covers the opt-in Core data comparisons.

## Next step

Review S05 before starting S06. See [the plan](docs/PLAN.md).
