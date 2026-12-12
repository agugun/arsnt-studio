# ARSNT Studio — independent desktop workbench

Development preview 0.1.0.dev0. This supersedes the ResInsight-fork plan. Studio is a native PySide6 desktop pre-processing workbench; ARSNT Core remains the engineering backend, external AI clients remain optional orchestrators, OPM Flow performs simulation, and ResInsight performs post-processing. No new REST API, web server, database, or fork is required.

## Implemented in this starter

- Open an existing ARSNT `arsnt.toml` configuration and select a study.
- Read task status, dependencies, notes, recorded results, open agent requests and the latest 100 events from the existing SQLite study board. Refresh the selected board every five seconds; refresh the study list manually.
- Read the loaded-data inventory through the existing `arsnt data show STUDY --json` command, with explicit confirmation; display model readiness, issues and dataset row counts.
- Browse the selected study directory; explicitly open supported documents or the directory in the default OS application.
- Copy an external AI continuation prompt based on the recorded board. It is not sent to an AI provider automatically.

The database reader opens SQLite in `mode=ro`, applies `query_only`, and takes a read transaction. No engineering writes, approvals, or model builds are implemented. The optional CLI inventory action is different: ARSNT's own connection can automatically migrate an old database (with its normal backup process). Studio warns before invoking it. Inventory is loaded-data readiness, not a live check of the raw inbox.

The database schema adapter is provisional and must be verified against the exact installed ARSNT version. It is based on source review at commit `9b791192310decf88d4cad3f88166cea3fc97344`, not a real study execution. See docs/BASELINE.md.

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

Seven backend tests passed against a synthetic SQLite fixture, and Python compilation passed, before repository initialization. PySide6 was unavailable in the generation environment, so the GUI has not been launched and no actual SPE1 or other real study was tested. CI and real integration evidence must be verified separately. This is not a production release.

## Next step

Read AGENTS.md, docs/PLAN.md, and docs/BASELINE.md. Use docs/NEXT_PROMPT.md with whichever local AI client has quota. Complete a real read-only smoke test and review the adapter before writing new features. The maintainer should approve architecture and any upstream core interface changes.
