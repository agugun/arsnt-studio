# Issue #87: Studio installs with apt

**Branch:** `feature/87-apt-install`, from Studio `5e04717`. **Core side:** agugun/arsnt#402 (pull request #403), which covers `get.sh WITH_STUDIO=1` and the `arsnt doctor` line. **Implementation:** Claude Code. **Review:** Codex.

**The maintainer's plan:** Studio is optional, like OPM Flow beside Core. It has its own releases and its own apt repository, signed with ARSNT's key, and Core's release never builds, pairs with or waits for it.

## Change

- **The dependency** is `PySide6-Essentials>=6.7,<7`, no longer `PySide6`. Studio imports only QtCore, QtGui and QtWidgets.
- **`arsnt-studio --version`** prints the installed version. `arsnt doctor` reads it.
- **`tools/build-deb.sh <wheel>`** builds `arsnt-studio_X.Y.Z_amd64.deb`:
  - Studio with its own Python in `/opt/arsnt-studio`;
  - `/usr/bin/arsnt-studio` and a desktop entry;
  - **Depends:** `arsnt` (any version: Studio's contract check decides), plus Qt's Ubuntu libraries, read from the NEEDED entries of QtCore, QtGui, QtWidgets and the xcb, Wayland and offscreen plugins;
  - **Recommends:** `tmux`;
  - Python's `.devN`/`rcN` become `~devN`/`~rcN`, so apt orders pre-releases correctly.
- **`tools/make-apt-repo.sh <folder>`** makes a signed flat repository, as Core's `make_repo.sh` does, with Origin "ARSNT Studio".
- **`.github/workflows/release.yml`** runs on `vX.Y.Z`. It:
  - checks the tag against `pyproject.toml` and runs the tests;
  - builds the wheel, the sdist and the package;
  - signs the repository with the `ARSNT_APT_KEY` secret;
  - publishes the GitHub release.

  It refuses before publishing on a failure or a missing key.
- **CI (`tests.yml`):**
  - `apt-package` builds ARSNT's package from agugun/arsnt `main` and Studio's in a repository signed with a throwaway key;
  - `apt-in-ubuntu` runs `tools/check-apt.sh` in `ubuntu:24.04`. It installs ARSNT, then `arsnt-studio` from the signed repository, then checks:
    - `ldd` resolves Qt and the xcb, Wayland and offscreen platforms;
    - `--help` and `--version` work;
    - Studio starts offscreen on a new ARSNT database and is still running after 20 s;
    - `arsnt doctor`'s Studio line says `[ok]` with the version, once that Core has the line;
    - removing Studio leaves ARSNT.
- **Docs:** the README's Install section, `docs/COMPATIBILITY.md`, and `docs/releasing.md` (new).

## Checked locally (Ubuntu 26.04)

- **The package:** 201 MB (787 MB installed) with PySide6, and 77 MB (357 MB installed) with PySide6-Essentials.
- **The repository:** signed with a throwaway key, it lists `Depends: libc6 (>= 2.39), arsnt, …`, and `gpgv` verifies its InRelease.
- **Libraries:** with the package unpacked, `ldd` finds every library for the six Qt files.
- **Start:** Studio ran offscreen for 20 s on a new `init-db` database.
- **Source archive** (`tools/check-sdist.sh`): a clean install with PySide6-Essentials, 327 passed, 8 skipped.
- **Not run here:** the clean 24.04 install, which is this pull request's `apt-in-ubuntu` job.

## For the maintainer

Add ARSNT's apt key as this repository's secret `ARSNT_APT_KEY`, from your backup. Then a `vX.Y.Z` tag publishes Studio's repository. Until the first Studio release, Core's `WITH_STUDIO=1` warns and installs ARSNT alone.
