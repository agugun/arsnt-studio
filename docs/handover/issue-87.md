# Issue #87: Studio installs with apt

**Branch:** `feature/87-apt-install`, from Studio `5e04717`. **Core:** agugun/arsnt#403 (issue #402), which builds the package. **Implementation:** Claude Code. **Review:** Codex.

## Change

- **The dependency** is `PySide6-Essentials>=6.7,<7`, no longer `PySide6`. Studio imports only QtCore, QtGui and QtWidgets, all in Essentials. The whole of PySide6 also brought Addons, PDF and WebEngine.
- **README:** a new Install section, apt first, with pip from a clone for development.
- **`docs/COMPATIBILITY.md`:**
  - the package format now includes the apt package;
  - the bundle's licensing review is marked open for the release.
- **`tools/check-apt.sh <folder>`** runs as root in a clean Ubuntu. It:
  - installs `arsnt_*.deb` and `arsnt-studio_*.deb` with apt, without recommends;
  - `ldd`s QtCore, QtGui, QtWidgets and the xcb, Wayland and offscreen platform plugins;
  - runs `arsnt-studio --help`;
  - starts Studio offscreen on a new ARSNT database and checks it is still running after 20 s, with no traceback.
- **CI (`tests.yml`):**
  - `apt-package` builds Core's wheel from agugun/arsnt `main` and this wheel, then both packages with Core's `tools/deb/`;
  - `apt-in-ubuntu` runs `tools/check-apt.sh` in `ubuntu:24.04`.

## Checked locally (Ubuntu 26.04)

- **Package size:** Core's `build_studio_deb.sh` made a 201 MB package (787 MB installed) with PySide6, and 77 MB (357 MB installed) with PySide6-Essentials.
- **Libraries:** with the package unpacked, `ldd` finds every library for the six files above.
- **Start:** Studio started offscreen on a new `init-db` database and was still running after 20 s (exit 124), with no traceback.
- **Source archive** (`tools/check-sdist.sh` at `99e6672`): installed clean with PySide6-Essentials; 327 passed, 8 skipped.
- **Not run here:** the clean 24.04 install. That is this pull request's `apt-in-ubuntu` job, and Core's `Ubuntu install` run.

## Order

1. Merge agugun/arsnt#403 first: this CI uses its `tools/deb/build_studio_deb.sh` from Core `main`.
2. At release, tag Studio `v1.2.0` with `pyproject.toml` at `1.2.0`, before Core's tag (agugun/arsnt#323).
