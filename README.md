# ARSNT Studio

**ARSNT Studio is the desktop workbench for [ARSNT Core](https://github.com/agugun/arsnt).**

Follow a reservoir simulation study from inputs to results. Core coordinates the tools and enforces review rules.
OPM Flow runs simulations, NeqSim supports fluid calculations and ResInsight displays grids and results.
You can ask an AI agent to investigate findings or work directly with Core. Engineering decisions stay with you.

[Video previews](#video-previews) · [Install](#install) · [Try SPE1](#try-spe1) · [Review a model](#review-a-model) · [Use AI](#use-ai) · [Open ResInsight](#open-resinsight) · [Remaster](#remaster)

[![Project Tree and Workflow Graph for MyFirstStudy. Data is complete and the fluid model awaits review.](docs/screens/graph.png)](docs/screens/graph.png)

*The Project Tree selects a view. In Workflow Graph, select a task to see its prerequisites, blockers and available actions. Click any screenshot for full size.*

| In Studio | What to check |
| --- | --- |
| Workflow Graph | Which task is ready and what blocks the next one? |
| Data Readiness | Which files are in the inbox and which inputs has Core loaded? |
| Reviews | Which model version and QC findings need a decision? |
| AI Handover | Which evidence will the selected client receive? |
| Open in ResInsight | Are you inspecting the grid, initial state or simulation run? |
| Remaster | Which comparison levels matched and what can you copy into a Study? |

## Video previews

Start with 01 to connect Studio to a workspace. Choose 02B to see where Remaster keeps recovered data and how to move it into a Study.

**[▶ Watch the series](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01)** · ARSNT 1.2.0 · 9 episodes · 16:11 · English captions, no narration

Select a thumbnail to open the player at that episode. Agent conversations are reconstructed.

| [![Play Install Core, connect Codex and start a Study — 3:11](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/01.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01)<br>[01 · Your first Study](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01) · 3:11 | [![Play Check the inbox and load the SPE1 deck — 1:48](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/02.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02)<br>[02 · Load the SPE1 deck](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02) · 1:48 | [![Play Remaster SPE1 and copy the recovered package into a new Study — 2:34](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/02b.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b)<br>[02B · Remaster a deck](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b) · 2:34 |
| :--- | :--- | :--- |
| [![Play Review the fluid model and gas viscosity — 1:39](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/03.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03)<br>[03 · Fluid model review](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03) · 1:39 | [![Play Compare permeability across the three grid layers — 1:27](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/04.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04)<br>[04 · Grid permeability](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04) · 1:27 | [![Play Read relative permeability curves and contact depths — 1:11](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/05.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05)<br>[05 · Rock and fluid contacts](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05) · 1:11 |
| [![Play Locate the injector and producer completions — 1:12](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/06.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06)<br>[06 · Well completions](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06) · 1:12 | [![Play Compare gas saturation, oil rate and pressure in OPM Flow — 1:53](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/07.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07)<br>[07 · OPM Flow results](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07) · 1:53 | [![Play Compare base and infill forecasts for Norne — 1:16](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/08.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08)<br>[08 · Norne forecasts](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08) · 1:16 |

Episodes 01–07 use [SPE1 Case 1](https://github.com/OPM/opm-tests/tree/master/spe1) (© 2015 Statoil, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)). Episode 07 shows a separate Flow run of the original deck. Episode 08 uses archived Norne results.

## Install

### Core and Studio on Ubuntu 24.04 or newer

For a new workspace, download and inspect the Core 1.2.0 installer. Press `q` to leave the viewer.
Installation may request elevated privileges.

```bash
curl -fL https://github.com/agugun/arsnt/releases/download/v1.2.0/get.sh -o get.sh
less get.sh
WITH_STUDIO=1 bash get.sh
arsnt --version
arsnt-studio --version
```

| Component | Compatible setup for this walkthrough |
| --- | --- |
| Released pair | [Core 1.2.0](https://github.com/agugun/arsnt/releases/tag/v1.2.0) and [Studio 1.2.0](https://github.com/agugun/arsnt-studio/releases/tag/v1.2.0) |
| Core workspace | Contract **1**, schema **25**, workspace state **current** |
| Optional AI clients verified with Core | Claude Code, Codex CLI and Antigravity CLI |

Core 1.1.1 and earlier lack `arsnt contract`. Back up the workspace and [upgrade Core](https://github.com/agugun/arsnt#upgrading) before connecting Studio. Studio does not migrate databases.

### Add Studio to an existing Core apt installation

Studio is optional and has [its own releases](https://github.com/agugun/arsnt-studio/releases)
and [signed apt repository](docs/releasing.md). The package depends on `arsnt` without a version pin.
Check the contract even if apt reports a successful installation.

On Ubuntu 24.04+ with Core installed
from apt, confirm that `/usr/share/keyrings/arsnt-archive-keyring.gpg` exists, then add Studio’s source.

```bash
printf 'Types: deb\nURIs: https://github.com/agugun/arsnt-studio/releases/latest/download/\nSuites: ./\nSigned-By: /usr/share/keyrings/arsnt-archive-keyring.gpg\n' \
  | sudo tee /etc/apt/sources.list.d/arsnt-studio.sources
sudo apt update && sudo apt install arsnt-studio
```

The package installs Studio and its own Python in `/opt/arsnt-studio` and adds a desktop entry.
Check `arsnt-studio --version`. Use `sudo apt upgrade` for upgrades or `sudo apt remove arsnt-studio` to remove Studio alone.

### Install from source

Use a fresh folder and a disposable workspace. Keep Core and Studio in the same Linux environment.
On Windows, use a Linux desktop session such as WSLg with the database on the Linux filesystem.
The native verification below covers Ubuntu Wayland.

If you already have a compatible Core on PATH, skip the Core installation block.
For a source installation, start with Git, Python 3.11+ with venv support, Java 17 and OPM Flow.

```bash
git clone --branch v1.2.0 https://github.com/agugun/arsnt.git
python3 -m venv core-venv
core-venv/bin/python -m pip install './arsnt[geo,opm]'
export PATH="$PWD/core-venv/bin:$PATH"
```

Install Studio separately in the same shell. Keep the Core executable on PATH, including when you return in a new shell.

```bash
git clone --branch v1.2.0 https://github.com/agugun/arsnt-studio.git
python3 -m venv studio-venv
studio-venv/bin/python -m pip install ./arsnt-studio
export PATH="$PWD/studio-venv/bin:$PATH"
command -v arsnt
arsnt --version
arsnt-studio --help
```

If `command -v arsnt` points to an older system installation, put the intended Core environment's
`bin` folder first on PATH before starting Studio. A development checkout can report the previous
release number. Verify the [workspace contract](docs/COMPATIBILITY.md) as well.

## Try SPE1

Choose a new folder for the sample. If you already have a compatible workspace, skip creation
and change into that workspace before running `arsnt contract --json`. If you already built the SPE1 fluid model in the Core walkthrough, skip directly to `arsnt-studio --config "$PWD/arsnt.toml"`.

```bash
arsnt workspace create ~/arsnt-demo --no-default --no-arsws --no-approve-servers
cd ~/arsnt-demo
arsnt contract --json
```

Check `contract`, `schema` and `workspace.state` against the table above before continuing.
The sample needs no AI login. The workspace setup may ask which client configurations to prepare.

```bash
arsnt samples fetch --for spe1
arsnt study init MyFirstStudy --sample spe1
arsnt data from-deck MyFirstStudy SPE1CASE1.DATA --complete
arsnt study build fluid MyFirstStudy
arsnt-studio --config "$PWD/arsnt.toml"
```

Select **MyFirstStudy**. Under **Data Readiness**, compare **Loaded inventory** with **Raw inbox**.
The first describes data already loaded. The second asks Core to check the files currently in the inbox.
A raw check can briefly take a write lock and rolls back its temporary database changes.

## Review a model

1. Open **Reviews** and select the pending fluid version.
2. Choose **Open QC & Visualization**. Check the model, version, units, assumptions and findings.
3. Leave a comment if more work is needed. Before a decision, verify the target and read any blockers.
   Core checks the submission again when you confirm. Review the assembled deck's initial state separately.

[![Fluid model QC, assumptions, comment form and human decision controls for SPE1](docs/screens/qc.png)](docs/screens/qc.png)

Studio reads the board through a read-only SQLite connection. **Core records changes**, including review
comments and approval or rejection decisions. A stale board calls for a refresh before acting.
OPM Flow performs the simulation. See the [User Guide](https://github.com/agugun/arsnt/wiki/User-Guide)
for the published workflow and [Core's development README](https://github.com/agugun/arsnt) for upcoming features.

## Use AI

Claude Code (`claude`), Codex CLI (`codex`) and Antigravity CLI (`agy`) are optional.
Select the client and mode. For terminal reuse, check the workspace and target session in tmux.
Inspect the prompt in **AI Handover** before using **Send to AI**.

[![AI Handover showing the selected client, terminal mode and the continuation prompt before sending](docs/screens/ai.png)](docs/screens/ai.png)

The continuation prompt summarizes recorded identifiers and task states. **Selected evidence can also include
review comments, observations and file paths.** Read the exact preview before confirming a send.
An external client can transmit data to its provider under your account and workspace permissions.
Keep human reviewer credentials separate from agent sessions.

## Open ResInsight

Use **Open in ResInsight** to select the geological grid, the deck's initial state or the simulation results.
Check the version, deck or run ID. A target requires the corresponding output in the selected Study.
Core starts the external viewer. Confirm the case, property and date in ResInsight itself.

![Studio's ResInsight target menu with example run, deck and geological model IDs](docs/screens/targets.png)

*The menu uses synthetic IDs. The [native verification record](https://github.com/agugun/arsnt-studio/issues/25#issuecomment-7801316289)
covers SPE1 grid, initial state and run launches plus a Norne grid launch on Ubuntu Wayland.*

## Remaster

[Run Remaster in Core](https://github.com/agugun/arsnt#remaster) to reconstruct inputs from an existing deck.
Refresh the project list and select the entry ending in **· Remaster**. A Study can share its name.
Check the project ID and source deck before opening the recovered data.

[![Remaster overview showing stage progress and a separate comparison verdict for the SPE1 deck](docs/screens/remaster.png)](docs/screens/remaster.png)

Read the **Comparison** badge separately from progress. **View report** explains differences,
unavailable levels and the number of vectors and shared times compared. A skipped comparison gives no evidence of a match.

To continue, **manually copy** the intact package or a supported dataset with its dependencies into a Study inbox.
Check and load it through Core. Studio does not move files or approve the Study on your behalf.

## Verification and support

- [Compatibility and historical results](docs/COMPATIBILITY.md) · [Integration test setup](docs/handover/issue-85.md)
- [Core wiki](https://github.com/agugun/arsnt/wiki) · [Changelog](CHANGELOG.md) · [Report an issue](https://github.com/agugun/arsnt-studio/issues)
- [GPL-3.0-or-later](LICENSE) · [OPM sample data terms](https://github.com/agugun/arsnt/blob/main/docs/data-and-licensing.md)
