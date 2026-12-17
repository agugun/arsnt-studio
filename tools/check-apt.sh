#!/usr/bin/env bash
# The apt package in a clean Ubuntu (as root: a container) (#87): ARSNT from its .deb (built by ARSNT's
# tools/deb/build_deb.sh), then arsnt-studio from Studio's signed apt repository (tools/make-apt-repo.sh), as a user
# gets it; every Qt library and platform plugin Studio loads resolves (ldd); --version; it starts offscreen on a new
# ARSNT database and keeps running; arsnt doctor reports it (when that ARSNT has the line, agugun/arsnt#402);
# removing it leaves ARSNT.
#
#   tools/check-apt.sh <folder with arsnt_*.deb> <Studio's signed repository>
set -euo pipefail
DEBS="$(cd "${1:?usage: tools/check-apt.sh <folder with arsnt_*.deb> <Studio repository>}" && pwd)"
REPO="$(cd "${2:?usage: tools/check-apt.sh <folder with arsnt_*.deb> <Studio repository>}" && pwd)"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run as root, in a throwaway Ubuntu (a container): it installs system packages"

apt-get update -q >/dev/null
DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends "$DEBS"/arsnt_*.deb >/dev/null \
  || die "apt-get install of ARSNT's package"
cp "$REPO/arsnt-archive-keyring.gpg" /usr/share/keyrings/arsnt-archive-keyring.gpg
printf 'Types: deb\nURIs: file://%s/\nSuites: ./\nSigned-By: /usr/share/keyrings/arsnt-archive-keyring.gpg\n' "$REPO" \
  > /etc/apt/sources.list.d/arsnt-studio.sources
apt-get update -q >/dev/null || die "apt-get update with Studio's signed repository"
DEBIAN_FRONTEND=noninteractive apt-get install -yq arsnt-studio >/dev/null || die "apt-get install arsnt-studio"
. /etc/os-release
ok "Ubuntu $VERSION_ID: arsnt $(dpkg-query -W -f '${Version}' arsnt), arsnt-studio $(dpkg-query -W -f '${Version}' arsnt-studio)"

qt="$(echo /opt/arsnt-studio/lib/python3*/site-packages/PySide6)"
missing=""
for f in "$qt"/Qt{Core,Gui,Widgets}.abi3.so "$qt"/Qt/plugins/platforms/lib{qxcb,qwayland,qoffscreen}.so; do
  [ -f "$f" ] || die "no $f in the package"
  m="$(ldd "$f" | grep "not found" || true)"
  [ -z "$m" ] || missing="$missing\n$(basename "$f"): $m"
done
[ -z "$missing" ] || die "Studio's Qt needs libraries its package doesn't depend on:$(printf '%b' "$missing")"
ok "Qt's libraries and the xcb, Wayland and offscreen platforms resolve"

for lic in /usr/share/doc/arsnt-studio/copyright \
           /usr/share/doc/arsnt-studio/licenses/GPL-3.0.txt \
           /usr/share/doc/arsnt-studio/licenses/LGPL-3.0.txt \
           /usr/share/doc/arsnt-studio/licenses/PYTHON-LICENSE.txt; do
  [ -s "$lic" ] || die "missing or empty $lic in the package"
done
ok "copyright and bundled GPL-3.0 / LGPL-3.0 / PSF license texts present"

arsnt-studio --help >/dev/null || die "arsnt-studio --help"
v="$(arsnt-studio --version)" || die "arsnt-studio --version"
[ "$v" = "arsnt-studio $(dpkg-query -W -f '${Version}' arsnt-studio | sed 's/~/./')" ] \
  || printf 'note --version says %s, the package %s\n' "$v" "$(dpkg-query -W -f '${Version}' arsnt-studio)"
ok "$v"
export HOME="$(mktemp -d)"
mkdir -p "$HOME/ws"                  # a new ARSNT database, as Studio's S02 workspace is made
printf '[paths]\ndatabase = "%s/arsnt.db"\nfile_store = "%s/files"\n' "$HOME/ws" "$HOME/ws" >"$HOME/ws/arsnt.toml"
arsnt --config "$HOME/ws/arsnt.toml" init-db >/dev/null || die "arsnt init-db"
set +e
QT_QPA_PLATFORM=offscreen timeout 20 arsnt-studio --config "$HOME/ws/arsnt.toml" >"$HOME/studio.out" 2>&1
rc=$?
set -e
[ "$rc" -eq 124 ] || die "arsnt-studio stopped (exit $rc) instead of running: $(tail -20 "$HOME/studio.out")"
! grep -q Traceback "$HOME/studio.out" || die "arsnt-studio: $(cat "$HOME/studio.out")"
ok "arsnt-studio starts offscreen on a new ARSNT database and keeps running"
d="$(arsnt --config "$HOME/ws/arsnt.toml" doctor 2>&1 || true)"
if grep -q "ARSNT Studio:" <<<"$d"; then
  grep -q "^\[ok\]   ARSNT Studio: $v" <<<"$d" || die "arsnt doctor: $(grep "ARSNT Studio" <<<"$d")"
  ok "arsnt doctor: $(grep "ARSNT Studio" <<<"$d")"
else
  printf 'note this ARSNT'"'"'s doctor has no Studio line yet (agugun/arsnt#402)\n'
fi
DEBIAN_FRONTEND=noninteractive apt-get remove -yq arsnt-studio >/dev/null
[ ! -e /usr/bin/arsnt-studio ] || die "/usr/bin/arsnt-studio is still there after apt-get remove"
arsnt --version >/dev/null || die "removing arsnt-studio removed ARSNT"
ok "apt-get remove arsnt-studio: Studio gone, ARSNT kept"
echo "PASS the apt package on Ubuntu $VERSION_ID"
