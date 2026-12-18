# ARSNT Studio

**See what is ready, what is blocked and what needs your decision in a reservoir simulation study.**
Studio is a native desktop workbench for [ARSNT Core](https://github.com/agugun/arsnt).
Select a task to inspect its dependencies, review model evidence and open the corresponding grid or run in ResInsight.

[Video previews](#video-previews) · [Install](#install) · [Try SPE1](#try-spe1) · [Review a model](#review-a-model) · [Use AI](#use-ai) · [Open ResInsight](#open-resinsight) · [Remaster](#remaster)

[![Project Tree and Workflow Graph for MyFirstStudy. Data is complete and the fluid model awaits review.](docs/screens/graph.png)](docs/screens/graph.png)

*The Project Tree selects a view. In Workflow Graph, select a task to see its prerequisites, blockers and available actions. Click any screenshot for full size.*

## Video previews

Start with 01 to connect Studio to a workspace. Choose 02B to see where Remaster keeps recovered data and how to move it into a Study.

**[▶ Watch the series](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01)** · ARSNT 1.2.0 · 9 episodes · 16:11 · English captions, no narration

Select a thumbnail to open the player at that episode. Agent conversations are reconstructed.

| [![Play Install Core, connect Codex and start a Study — 3:11](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/01.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01)<br>[01 · Your first Study](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#01) · 3:11 | [![Play Check the inbox and load the SPE1 deck — 1:48](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/02.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02)<br>[02 · Load the SPE1 deck](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02) · 1:48 | [![Play Remaster SPE1 and copy the recovered package into a new Study — 2:34](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/02b.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b)<br>[02B · Remaster a deck](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#02b) · 2:34 |
| :--- | :--- | :--- |
| [![Play Review the fluid model and gas viscosity — 1:39](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/03.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03)<br>[03 · Fluid model review](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#03) · 1:39 | [![Play Compare permeability across the three grid layers — 1:27](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/04.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04)<br>[04 · Grid permeability](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#04) · 1:27 | [![Play Read relative permeability curves and contact depths — 1:11](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/05.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05)<br>[05 · Rock and fluid contacts](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#05) · 1:11 |
| [![Play Locate the injector and producer completions — 1:12](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/06.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06)<br>[06 · Well completions](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#06) · 1:12 | [![Play Compare gas saturation, oil rate and pressure in OPM Flow — 1:53](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/07.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07)<br>[07 · OPM Flow results](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#07) · 1:53 | [![Play Compare base and infill forecasts for Norne — 1:16](https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/08.jpg)](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08)<br>[08 · Norne forecasts](https://htmlpreview.github.io/?https://raw.githubusercontent.com/agugun/arsnt/fca87671f3cccbcd565219fcded1ed890c367ae2/docs/videos/1.2.0/player/index.html#08) · 1:16 |

Episodes 01–07 use [SPE1 Case 1](https://github.com/OPM/opm-tests/tree/master/spe1) (© 2015 Statoil, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)). Episode 07 shows a separate Flow run of the original deck. Episode 08 uses archived Norne results.

[Watch the earlier Troll West demo with Claude (1:33)](https://github.com/user-attachments/assets/16085eb3-0f7b-47c6-ab9e-38834cb6dfb2)

## Install

| What you have | What to do |
| --- | --- |
| Published Core v1.1.1 or earlier | Keep using the [Core CLI](https://github.com/agugun/arsnt#try-spe1) for that workspace. It lacks the contract required by this Studio preview. |
| A compatible development build | Use Python 3.11+ and a local Linux workspace. Check for contract **1**, database schema **25** and workspace state **current**. |
| A newer or older database | Follow Core's recovery message. Studio does not migrate the database. |

### Ubuntu packages

Studio is optional and has [its own releases](https://github.com/agugun/arsnt-studio/releases)
and [signed apt repository](docs/releasing.md). The package depends on `arsnt` without a version pin.
Check the contract even if apt reports a successful installation.

**Use these steps after Studio publishes its signed apt assets.** On Ubuntu 24.04+ with Core installed
from apt, confirm that `/usr/share/keyrings/arsnt-archive-keyring.gpg` exists, then add Studio’s source.

```bash
printf 'Types: deb\nURIs: https://github.com/agugun/arsnt-studio/releases/latest/download/\nSuites: ./\nSigned-By: /usr/share/keyrings/arsnt-archive-keyring.gpg\n' \
  | sudo tee /etc/apt/sources.list.d/arsnt-studio.sources
sudo apt update && sudo apt install arsnt-studio
```

The package installs Studio and its own Python in `/opt/arsnt-studio` and adds a desktop entry.
Check `arsnt-studio --version`. Use `sudo apt upgrade` for upgrades or `sudo apt remove arsnt-studio` to remove Studio alone.

For a new installation, check [Core installer support](https://github.com/agugun/arsnt/issues/402)
before using `WITH_STUDIO=1 bash get.sh` with an inspected installer. Older installers do not offer Studio.

### Development preview

Use a fresh folder and a disposable workspace. Keep Core and Studio in the same Linux environment.
On Windows, use a Linux desktop session such as WSLg with the database on the Linux filesystem.
The native verification below covers Ubuntu Wayland.

If you already have a compatible Core on PATH, skip the Core installation block.
For a source installation, start with Git, Python 3.11+ with venv support, Java 17 and OPM Flow.

```bash
git clone https://github.com/agugun/arsnt.git
python3 -m venv core-venv
core-venv/bin/python -m pip install './arsnt[geo,opm]'
export PATH="$PWD/core-venv/bin:$PATH"
```

Install Studio separately in the same shell. Keep the Core executable on PATH, including when you return in a new shell.

```bash
git clone https://github.com/agugun/arsnt-studio.git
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
and use its absolute `arsnt.toml` path when opening Studio.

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
