#!/usr/bin/env bash
# ARSNT Studio's signed flat apt repository (#87), as ARSNT's tools/deb/make_repo.sh makes its own, from the .deb
# files in a folder: Packages (and .gz), Release, InRelease and Release.gpg beside the packages, plus the public key,
# arsnt-archive-keyring.gpg. It is signed with ARSNT's key, so a machine that trusts ARSNT's repository trusts this
# one. Studio's release workflow attaches them all to the GitHub release, and apt reads them from
#
#   deb [signed-by=/usr/share/keyrings/arsnt-archive-keyring.gpg] https://github.com/agugun/arsnt-studio/releases/latest/download/ ./
#
# (ARSNT's get.sh adds that source with WITH_STUDIO=1.)
#
#   ARSNT_APT_KEY="$(cat private-key.asc)" tools/make-apt-repo.sh <folder>
#
# ARSNT_APT_KEY is the ASCII-armoured private signing key, without a passphrase (the release workflow has it as the
# repository secret ARSNT_APT_KEY, ARSNT's own). Needs apt-ftparchive (apt-utils) and gpg.
set -euo pipefail

DIR="${1:?usage: tools/make-apt-repo.sh <folder with the .deb files>}"
ok()  { printf '\033[32mok\033[0m   %s\n' "$*"; }
die() { printf '\033[31mFAIL\033[0m %s\n' "$*" >&2; exit 1; }

[ -n "${ARSNT_APT_KEY:-}" ] || die "ARSNT_APT_KEY (the armoured private signing key) is not set"
command -v apt-ftparchive >/dev/null || die "apt-ftparchive is needed (sudo apt install apt-utils)"
ls "$DIR"/*.deb >/dev/null 2>&1 || die "no .deb files in $DIR"

export GNUPGHOME
GNUPGHOME="$(mktemp -d)"
trap 'rm -rf "$GNUPGHOME"' EXIT
printf '%s\n' "$ARSNT_APT_KEY" | gpg --batch --quiet --import
fpr="$(gpg --batch --with-colons --list-secret-keys | awk -F: '/^fpr:/ {print $10; exit}')"
[ -n "$fpr" ] || die "ARSNT_APT_KEY holds no secret key"

cd "$DIR"
rm -f Release InRelease Release.gpg Packages Packages.gz
apt-ftparchive packages . | sed 's#^Filename: \./#Filename: #' > Packages
gzip -9kf Packages
apt-ftparchive \
  -o "APT::FTPArchive::Release::Origin=ARSNT Studio" -o "APT::FTPArchive::Release::Label=ARSNT Studio" \
  -o APT::FTPArchive::Release::Suite=stable -o APT::FTPArchive::Release::Codename=stable \
  -o APT::FTPArchive::Release::Architectures=amd64 \
  -o "APT::FTPArchive::Release::Description=ARSNT Studio, from its GitHub releases" \
  release . > "$GNUPGHOME/Release"          # written outside the folder, so it doesn't list itself
mv "$GNUPGHOME/Release" Release
rm -f InRelease Release.gpg
gpg --batch --yes --local-user "$fpr" --clearsign -o InRelease Release
gpg --batch --yes --local-user "$fpr" --armor --detach-sign -o Release.gpg Release
gpg --batch --export "$fpr" > arsnt-archive-keyring.gpg
ok "signed apt repository in $DIR ($(grep -c '^Package:' Packages) package(s), key ${fpr: -16})"
