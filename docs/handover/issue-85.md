# Issue #85: the opt-in integration tests find the configured Core

**Branch:** `fix/85-opt-in-core`, from Studio `b2358af`. **Core:** agugun/arsnt `main` `e1cf37b` (`arsnt 1.1.1, main, 121 commits after v1.1.1`), contract 1, schema 25. **Implementation:** Claude Code. **Review:** Codex, under #6.

## Cause

`tests/conftest.py`'s autouse `no_installed_core` (#73) makes `shutil.which('arsnt')` return `None` in every test, so that a developer's installed Core never answers the default suite. It also hid Core from the eight tests that are meant to run against it. Those tests skip unless `ARSNT_STUDIO_SPE1_CONFIG` or `ARSNT_STUDIO_PACKAGE_CONFIG` is set:

- the two tests in `tests/test_spe1_integration.py`;
- the six cases of `test_real_readiness_matches_core` in `tests/test_package_readiness.py`.

## Change

- **The marker:** a pytest marker `real_core`, registered in `tests/conftest.py`, goes on those three test functions (eight cases).
- **The guard:** `no_installed_core` returns early for a test carrying the marker, so only such a test finds the `arsnt` on PATH. Every other test is isolated as before. Production CLI discovery is unchanged.

## Workspaces

Built fresh from `S02.md` and `S04.md`, with Core `e1cf37b` on PATH and `ARSNT_SAMPLES` unset, so the default samples folder was used.

- **S02:**
  - `Loaded` and `Empty` from SPE1, with `Loaded` loaded `--complete`;
  - `study build fluid Loaded` gave fluid version 1, `qc_ready`;
  - the S02 review and request fixture writes, run with Core's Python.
- **S04:**
  - `SRC9` from SPE9, then `data export-deck SRC9 out`;
  - PKG: the package plus a stray `notes.txt`;
  - BAD: the package with `res/swof.json` edited;
  - INC: an unreadable `wells.csv` only;
  - the `data load` exit codes were PKG 0, BAD 2 and INC 2, as in `S04.md`.

## Results

The issue's command, `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_spe1_integration.py tests/test_package_readiness.py`:

| Run | Result |
|---|---|
| `main` `b2358af`, both configs, Core on PATH | 8 failed ("ARSNT CLI was not found on PATH"), 9 passed: the issue reproduced |
| this branch, both configs, Core on PATH | **17 passed** |
| this branch, no configs | 9 passed, 8 skipped |

- **The full default suite:** 327 passed, 8 skipped. It gave the same result with Core `e1cf37b` on PATH and no configs, so it stays isolated from an installed Core.
- **`tools/check-sdist.sh` at `0e8568b`:**
  - the wheel installed in a clean environment;
  - `arsnt-studio --help` started;
  - the suite from the unpacked source archive gave 327 passed, 8 skipped.
- **Not run here:** the eight live cases from the installed wheel's environment against these workspaces. The archive check runs the default suite only.
