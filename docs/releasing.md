# Releasing ARSNT Studio

Studio is released on its own, independent of ARSNT Core: it is optional, like OPM Flow (agugun/arsnt#402, #87).

1. **On a branch:**
   - set `version` in `pyproject.toml` to `X.Y.Z`;
   - turn `## Unreleased` in `CHANGELOG.md` into `## X.Y.Z`, which becomes the release notes;
   - open a pull request and merge it.
2. **On `main`:** `git tag vX.Y.Z && git push origin vX.Y.Z`.
3. **The release workflow** (`.github/workflows/release.yml`):
   - checks that the tag matches `pyproject.toml`, and runs the tests;
   - builds the wheel, the sdist and `arsnt-studio_X.Y.Z_amd64.deb` (`tools/build-deb.sh`);
   - signs a flat apt repository with ARSNT's key (`tools/make-apt-repo.sh`; the `ARSNT_APT_KEY` secret, the same key as Core's);
   - attaches them all to the GitHub release.

   ARSNT's `get.sh` reads the newest one from `releases/latest/download/`. A failed test, a package that doesn't build, or a missing key refuses the release before anything is published.
4. **Then set `pyproject.toml` back to a development version** (`X.Y.(Z+1).dev0`) on `main`.

**The key:** the `ARSNT_APT_KEY` secret is ARSNT's apt signing key. Its backup is the maintainer's. Never make a new one: users trust this one for both repositories.
