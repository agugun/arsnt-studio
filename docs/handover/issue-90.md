# Handover: #90, Include Debian copyright and bundled Qt/Python license notices in the apt package

Owner: Antigravity CLI (Agy). Branch `fix/90-deb-license-notices`, from Studio `main` `74a1cc9`.
Follow-up to #6 and #87/#88.

## Environment & Revisions

- **Studio base commit:** `74a1cc9` (`main`)
- **Core commit:** `9752b37` (`main`, unaffected)
- **Tools:** `uv`, `dpkg-deb`, Ubuntu 26.04.1 LTS (canonical GNU LGPL v3.0 text copied verbatim from `/usr/share/common-licenses/LGPL-3`)

## What changed

- **`tools/licenses/LGPL-3.0.txt`:** Added the verbatim GNU Lesser General Public License v3.0 text (7,652 bytes).
- **`tools/build-deb.sh`:**
  - Captures exact bundled versions of CPython, `PySide6-Essentials`, and `shiboken6`.
  - Bundles `/usr/share/doc/arsnt-studio/copyright` (Debian copyright-format 1.0) covering ARSNT Studio (`GPL-3.0-or-later`), bundled standalone CPython (`PSF-2.0`), bundled Qt 6 / PySide6-Essentials / Shiboken6 (`LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only`, with corresponding-source URLs and LGPL-3.0 dynamic-relinking note), and bundled `pip` / vendored libraries.
  - Bundles full license texts under `/opt/arsnt-studio/licenses/` (outside `/usr/share/doc/*`, which minimized Ubuntu containers exclude via `dpkg.cfg.d/excludes`): `GPL-3.0.txt` (from repo `LICENSE`), `LGPL-3.0.txt` (from `tools/licenses/LGPL-3.0.txt`), and `PYTHON-LICENSE.txt` (from bundled CPython's `LICENSE.txt`).
  - Fails the `.deb` build if any required license/copyright file is missing or empty.
- **`tools/check-apt.sh`:** Verifies `/usr/share/doc/arsnt-studio/copyright` and all three bundled license texts exist and are non-empty after `apt-get install arsnt-studio`.
- **`docs/COMPATIBILITY.md` & `CHANGELOG.md`:** Documented the bundled apt copyright/license files and added the `## Unreleased` entry `(#90)`.

## Verification

- `bash -n tools/build-deb.sh tools/check-apt.sh` → exit 0.
- Local `.deb` build and inspection (`uv build --wheel` + `bash tools/build-deb.sh` + `dpkg-deb -c`): verified `/usr/share/doc/arsnt-studio/copyright` and `/usr/share/doc/arsnt-studio/licenses/{GPL-3.0.txt,LGPL-3.0.txt,PYTHON-LICENSE.txt}` are present and non-empty in the built `.deb`.
- CI runs `tools/check-apt.sh` in a clean Ubuntu 24.04 container on the PR.

## What was not verified / Next steps

- Clean Ubuntu 24.04 container install (`tools/check-apt.sh`) runs in GitHub Actions on the PR.
- No Python application code changed; ready for Codex review and maintainer merge.
