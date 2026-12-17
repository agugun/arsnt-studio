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

The database reader opens SQLite in `mode=ro`, applies `query_only`, and takes a read transaction. Studio reads schema 24. Before running any Core command, Studio checks the workspace paths and asks Core for its contract (`arsnt contract --json`, read only): a supported contract revision, schema 24, the same database, and a current one. Otherwise it stops and shows Core's recovery message. The database's `schema_by` metadata is shown by Core, never compared. The raw inbox check uses Core's `data check` command, which may hold a write lock while it evaluates the inbox and rolls back its temporary database changes.

The database adapter has been exercised with ARSNT 1.1.0 on disposable SPE1 and SPE9 workspaces, and the contract check with an ARSNT 1.2.0 development checkout on SPE1. Studio's Core commands need ARSNT 1.2.0 or later. See the [compatibility and distribution review](docs/COMPATIBILITY.md) for tested versions and release scope.

## Install

Studio is optional, like OPM Flow beside ARSNT Core. It has its own releases and its own signed apt repository on Ubuntu 24.04 or newer, signed with ARSNT's key. Core's installer adds that repository and installs Studio when asked:

```bash
curl -fsSL https://github.com/agugun/arsnt/releases/latest/download/get.sh | WITH_STUDIO=1 bash
```

Run without `WITH_STUDIO`, it asks at the terminal. With Core already installed from apt, add the source by hand:

```bash
printf 'Types: deb\nURIs: https://github.com/agugun/arsnt-studio/releases/latest/download/\nSuites: ./\nSigned-By: /usr/share/keyrings/arsnt-archive-keyring.gpg\n' \
  | sudo tee /etc/apt/sources.list.d/arsnt-studio.sources
sudo apt update && sudo apt install arsnt-studio
```

The package holds Studio and its own Python in `/opt/arsnt-studio`, and adds a desktop entry (ARSNT Studio). It depends on ARSNT and on the Qt libraries it needs from Ubuntu. When Studio starts, it checks that Core is one it supports. `arsnt doctor` reports Studio's version. `sudo apt upgrade` upgrades it, and `sudo apt remove arsnt-studio` removes Studio alone.

For development, install from a clone with pip, as below.

## First run on Ubuntu / WSL2

Use the same Linux environment in which ARSNT is installed. On Windows, use WSLg for the first desktop test, rather than native Windows access to the Linux database. Do not edit a live SQLite database over a cross-OS network path.

Check the installed Core and the workspace before opening it. Studio needs contract 1 and a `current` database.

```bash
arsnt --config /path/to/arsnt.toml contract
```

For a trial, use a disposable ARSNT workspace. In that workspace, `arsnt samples fetch --for spe1` fetches the public sample when needed and `arsnt study init StudioSPE1 --sample spe1` creates a study.

Clone the independent repository (not the ARSNT Core repository). In a fresh shell:

```bash
git clone https://github.com/agugun/arsnt-studio.git
cd arsnt-studio
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
QT_QPA_PLATFORM=offscreen python -m pytest -q
arsnt-studio --config ~/ars-agents/arsnt.toml
```

Adjust the config path to your workspace. ARSNT should remain on PATH for the optional CLI inventory. Studio has no dependency on importing ARSNT's package. Both database and file_store in [paths] must resolve to existing absolute paths (tilde expansion supported). The config chooser is available in the UI. If the window fails under WSL, check WSLg and Qt platform dependencies against the current PySide6 installation. Do not install system packages automatically without maintainer approval.

## Validation status

The default test suite covers the adapter and offscreen Qt behavior with synthetic fixtures. The [release-candidate verification](https://github.com/agugun/arsnt-studio/blob/main/docs/handover/S06.md) records the native SPE1 and SPE9 results.

## Next step

The read-only preview awaits independent review and maintainer approval.
