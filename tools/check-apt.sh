#!/usr/bin/env bash
# The apt package in a clean Ubuntu (as root: a container) (#87): install ARSNT's and Studio's .deb files, built by
# Core's tools/deb/ (agugun/arsnt#402), with apt, then check that every Qt library and platform plugin Studio loads
# resolves (ldd), that it answers --help, and that it starts offscreen on a new ARSNT workspace and keeps running.
#
#   tools/check-apt.sh <folder with arsnt_*.deb and arsnt-studio_*.deb>
set -euo pipefail
DEBS="$(cd "${1:?usage: tools/check-apt.sh <folder with the .deb files>}" && pwd)"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run as root, in a throwaway Ubuntu (a container): it installs system packages"

apt-get update -q >/dev/null
DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends "$DEBS"/arsnt_*.deb "$DEBS"/arsnt-studio_*.deb >/dev/null \
  || die "apt-get install of the two packages"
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

arsnt-studio --help >/dev/null || die "arsnt-studio --help"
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
echo "PASS the apt package on Ubuntu $VERSION_ID"
