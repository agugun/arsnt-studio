#!/usr/bin/env bash
# Run the test suite from the unpacked source archive against the installed wheel, away from the checkout (#79).
# The packages are built from `git archive HEAD`, so only tracked files can enter them; uncommitted changes are not
# checked. Needs git, uv and a Qt-capable environment (QT_QPA_PLATFORM=offscreen is set). Usage:
#   tools/check-sdist.sh [python]      # python: the interpreter for the clean venv (default python3)
set -euo pipefail
python=${1:-python3}
repo=$(git -C "$(dirname "$0")/.." rev-parse --show-toplevel)
work=$(mktemp -d "${TMPDIR:-/tmp}/check-sdist.XXXXXX")
[ -n "${KEEP:-}" ] || trap 'rm -rf "$work"' EXIT
git -C "$repo" archive --format=tar --prefix=src/ HEAD | tar -x -C "$work"
uv build --quiet --out-dir "$work/dist" "$work/src"
wheel=$(ls "$work"/dist/*.whl)
sdist=$(ls "$work"/dist/*.tar.gz)
uv venv --quiet --python "$python" "$work/venv"
uv pip install --quiet --python "$work/venv/bin/python" "$wheel[dev]"
"$work/venv/bin/arsnt-studio" --help > /dev/null
echo "wheel installed and starts: $(basename "$wheel")"
mkdir "$work/unpacked"
tar -xzf "$sdist" -C "$work/unpacked"
cd "$work/unpacked"/*/
rm -rf arsnt_studio            # the tests must import the installed wheel, not the archive's copy
QT_QPA_PLATFORM=offscreen "$work/venv/bin/python" -m pytest -q -p no:cacheprovider -rs
