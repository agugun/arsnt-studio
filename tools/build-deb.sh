#!/usr/bin/env bash
# Build arsnt-studio_X.Y.Z_amd64.deb from ARSNT Studio's wheel (#87), as ARSNT's tools/deb/build_deb.sh builds its
# own: Studio with its own Python under /opt/arsnt-studio, so it doesn't depend on Ubuntu's python3. For Ubuntu 24.04
# or newer. Studio's release (.github/workflows/release.yml) publishes it in Studio's own apt repository.
#
#   /opt/arsnt-studio/python/   a standalone CPython (python-build-standalone, installed with uv)
#   /opt/arsnt-studio/          a virtual environment on it, holding arsnt-studio from the wheel and PySide6
#   /usr/bin/arsnt-studio       -> /opt/arsnt-studio/bin/arsnt-studio
#   /usr/share/applications/arsnt-studio.desktop
#
# Studio reads ARSNT's workspaces through its `arsnt` command: the package depends on `arsnt`, any version; Studio
# checks Core's contract when it starts and says when this Core isn't one it supports.
# Qt's system libraries (QT_DEPENDS below) are what PySide6's QtCore, QtGui, QtWidgets and its xcb, Wayland and
# offscreen platform plugins load from Ubuntu; tools/check-apt.sh checks, with ldd in a clean 24.04, that none is
# missing.
#
#   tools/build-deb.sh dist/arsnt_studio-X.Y.Z-py3-none-any.whl [outdir]   (default outdir: dist/)
#   PYTHON_VERSION=3.12   the standalone Python to bundle
#   VERSION_SUFFIX=...    appended to the package version (tests build a second version to upgrade to)
set -euo pipefail

WHEEL="${1:?usage: tools/build-deb.sh <wheel> [outdir]}"
OUT="${2:-dist}"
PYTHON_VERSION="${PYTHON_VERSION:-3.12}"
PREFIX=/opt/arsnt-studio
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }

[ -f "$WHEEL" ] || die "no wheel at $WHEEL"
WHEEL="$(cd "$(dirname "$WHEEL")" && pwd)/$(basename "$WHEEL")"
command -v uv >/dev/null || die "uv is needed (https://docs.astral.sh/uv/): it installs the standalone Python"
command -v dpkg-deb >/dev/null || die "dpkg-deb is needed (sudo apt install dpkg-dev)"
PYVER="$(basename "$WHEEL" | sed -nE 's/^arsnt_studio-([^-]+)-.*/\1/p')"
[ -n "$PYVER" ] || die "$WHEEL isn't an arsnt_studio wheel"
# Python's 1.2.0.dev0 or 1.2.0rc1 sorts before 1.2.0; in Debian's order only with a tilde: 1.2.0~dev0, 1.2.0~rc1
VERSION="$(sed -E 's/\.?(dev|a|b|rc)([0-9]*)$/~\1\2/' <<<"$PYVER")${VERSION_SUFFIX:-}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ROOT="$TMP/root"
STAGE="$ROOT$PREFIX"
mkdir -p "$STAGE" "$ROOT/usr/bin" "$ROOT/usr/share/applications" "$ROOT/DEBIAN"

UV_PYTHON_INSTALL_DIR="$STAGE/python" uv python install --no-bin -q "$PYTHON_VERSION"
PY="$(ls "$STAGE"/python/cpython-"$PYTHON_VERSION"*/bin/python"$PYTHON_VERSION" | head -1)"
[ -x "$PY" ] || die "no standalone Python $PYTHON_VERSION in $STAGE/python"
"$PY" -m venv "$STAGE"
"$STAGE/bin/python" -m pip install -q --no-cache-dir --upgrade pip
"$STAGE/bin/python" -m pip install -q --no-cache-dir "$WHEEL"
PYSIDE_VER="$("$STAGE/bin/python" -c 'import PySide6; print(PySide6.__version__)')"
SHIBOKEN_VER="$("$STAGE/bin/python" -c 'import shiboken6; print(shiboken6.__version__)')"
CPY_VER="$("$PY" -c 'import platform; print(platform.python_version())')"
ok "arsnt-studio $PYVER and PySide6 $PYSIDE_VER on Python $CPY_VER"

# from the scratch folder to /opt/arsnt-studio, as build_deb.sh does
find "$STAGE" -type l | while read -r l; do
  t="$(readlink "$l")"
  case "$t" in "$ROOT"*) ln -sfn "${t#"$ROOT"}" "$l" ;; esac
done
grep -rlI --null -F "$ROOT" "$STAGE/pyvenv.cfg" "$STAGE/bin" | xargs -0 -r sed -i "s#$ROOT##g"
find "$STAGE" -name __pycache__ -type d -prune -exec rm -rf {} +
if grep -rqI -F "$ROOT" "$STAGE/pyvenv.cfg" "$STAGE/bin"; then die "the scratch path is still in the environment"; fi
ln -s "$PREFIX/bin/arsnt-studio" "$ROOT/usr/bin/arsnt-studio"
cat > "$ROOT/usr/share/applications/arsnt-studio.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=ARSNT Studio
Comment=Desktop workbench for ARSNT reservoir studies
Exec=arsnt-studio
Icon=applications-science
Terminal=false
Categories=Science;Education;Qt;
DESKTOP

# Debian copyright (/usr/share/doc/arsnt-studio/copyright is kept even on minimized Ubuntu images)
# and bundled full license texts under /opt/arsnt-studio/licenses/ (#90)
DOC_DIR="$ROOT/usr/share/doc/arsnt-studio"
LIC_DIR="$STAGE/licenses"
mkdir -p "$DOC_DIR" "$LIC_DIR"
[ -s "$REPO_ROOT/LICENSE" ] || die "missing repository LICENSE"
[ -s "$REPO_ROOT/tools/licenses/LGPL-3.0.txt" ] || die "missing tools/licenses/LGPL-3.0.txt"
PY_LIC="$(ls "$STAGE"/python/cpython-"$PYTHON_VERSION"*/lib/python"$PYTHON_VERSION"/LICENSE.txt 2>/dev/null | head -1)"
[ -s "$PY_LIC" ] || die "missing bundled CPython LICENSE.txt"
cp "$REPO_ROOT/LICENSE" "$LIC_DIR/GPL-3.0.txt"
cp "$REPO_ROOT/tools/licenses/LGPL-3.0.txt" "$LIC_DIR/LGPL-3.0.txt"
cp "$PY_LIC" "$LIC_DIR/PYTHON-LICENSE.txt"
cat > "$DOC_DIR/copyright" <<COPYRIGHT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: ARSNT Studio
Source: https://github.com/agugun/arsnt-studio

Files: /opt/arsnt-studio/lib/python${PYTHON_VERSION}/site-packages/arsnt_studio/*
License: GPL-3.0-or-later
 ARSNT Studio is licensed under the GNU General Public License, version 3 or
 (at your option) any later version.
 Full license text: /opt/arsnt-studio/licenses/GPL-3.0.txt
 Corresponding source: https://github.com/agugun/arsnt-studio

Files: /opt/arsnt-studio/python/*
License: PSF-2.0
 This package bundles standalone CPython ${CPY_VER} (python-build-standalone).
 Full license text: /opt/arsnt-studio/licenses/PYTHON-LICENSE.txt
 Upstream source: https://www.python.org/downloads/source/
 Build scripts: https://github.com/astral-sh/python-build-standalone

Files: /opt/arsnt-studio/lib/python${PYTHON_VERSION}/site-packages/PySide6/*
       /opt/arsnt-studio/lib/python${PYTHON_VERSION}/site-packages/shiboken6/*
License: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only
 This package bundles PySide6-Essentials ${PYSIDE_VER} and shiboken6 ${SHIBOKEN_VER}
 (including Qt 6 shared libraries and platform/format plugins under PySide6/Qt/).
 Qt shared libraries and plugins are dynamically linked and may be replaced or
 relinked by the user in accordance with LGPL-3.0.
 Full LGPL-3.0 text: /opt/arsnt-studio/licenses/LGPL-3.0.txt
 Full GPL-3.0 text:  /opt/arsnt-studio/licenses/GPL-3.0.txt
 Corresponding Qt for Python source:
   https://download.qt.io/official_releases/QtForPython/pyside6/
 Corresponding Qt source:
   https://download.qt.io/official_releases/qt/

Files: /opt/arsnt-studio/lib/python${PYTHON_VERSION}/site-packages/pip/*
License: MIT and vendored open-source licenses
 Bundled pip and its vendored library licenses are installed under
 /opt/arsnt-studio/lib/python${PYTHON_VERSION}/site-packages/pip-*/licenses/
 and /opt/arsnt-studio/lib/python${PYTHON_VERSION}/site-packages/pip/_vendor/.
COPYRIGHT
for req in "$DOC_DIR/copyright" "$LIC_DIR/GPL-3.0.txt" "$LIC_DIR/LGPL-3.0.txt" "$LIC_DIR/PYTHON-LICENSE.txt"; do
  [ -s "$req" ] || die "missing or empty required license file: $req"
done
ok "Debian copyright and GPL-3.0 / LGPL-3.0 / PSF license texts bundled"

# Qt's libraries from Ubuntu (24.04's names; t64 alternatives for the renamed ones)
QT_DEPENDS="libstdc++6, libgcc-s1, zlib1g, libzstd1, libgl1, libegl1, libdrm2, libfontconfig1, libfreetype6,
 libdbus-1-3, libglib2.0-0t64 | libglib2.0-0, libxkbcommon0, libxkbcommon-x11-0, libx11-6, libx11-xcb1, libxcb1,
 libxcb-cursor0, libxcb-glx0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render0,
 libxcb-render-util0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-util1, libxcb-xfixes0, libxcb-xkb1,
 libwayland-client0, libwayland-cursor0, libwayland-egl1, libwayland-server0"
size="$(du -sk "$ROOT" | cut -f1)"
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: arsnt-studio
Version: $VERSION
Architecture: amd64
Maintainer: ARSNT <arsnt@users.noreply.github.com>
Installed-Size: $size
Depends: libc6 (>= 2.39), arsnt, $(tr -d '\n' <<<"$QT_DEPENDS")
Recommends: tmux
Section: science
Priority: optional
Homepage: https://github.com/agugun/arsnt-studio
Description: desktop workbench for ARSNT reservoir studies
 ARSNT Studio shows an ARSNT workspace's studies, their data readiness, models,
 reviews and runs, and hands decisions to ARSNT's own commands, which record
 them; it reads ARSNT's database and never writes it. This package holds
 Studio and its own Python in /opt/arsnt-studio.
CONTROL
cat > "$ROOT/DEBIAN/postinst" <<'POSTINST'
#!/bin/sh
set -e
/opt/arsnt-studio/bin/python -m compileall -q -j 0 /opt/arsnt-studio/lib /opt/arsnt-studio/python >/dev/null 2>&1 || true
POSTINST
cat > "$ROOT/DEBIAN/prerm" <<'PRERM'
#!/bin/sh
set -e
find /opt/arsnt-studio -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
PRERM
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm"

DEB="$OUT/arsnt-studio_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group -Zxz -z6 --build "$ROOT" "$DEB" >/dev/null
ok "$DEB ($(du -h "$DEB" | cut -f1), $((size / 1024)) MB installed)"
