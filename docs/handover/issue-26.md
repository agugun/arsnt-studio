# Studio README review · #26

Codex prepared the README on `feature/26-readme` from Studio 5e04717 (1.2.0.dev0).
The paired Core checkout e1cf37b reports 1.1.1, contract 1 and schema 25.
The v1.1.1 release tag lacks the contract command. See [compatibility](../COMPATIBILITY.md)
and [Core's companion change](https://github.com/agugun/arsnt/pull/404).

## Screens and workspaces

The screenshots use the unmodified Studio application under Qt offscreen.
I created a disposable workspace, fetched the public SPE1 example and followed the README through
`arsnt study build fluid MyFirstStudy`. Version 1 waited for a human decision.
I selected the fluid task, AI Handover and the native QC workbench. No prompt was sent and no decision recorded.
A separate `arsnt remaster run <SPE1CASE1.DATA> --name DemoDeck --rebuild` on Flow 2024.10 matched all four levels.
The ResInsight menu used the synthetic two-study fixture from `tests/test_resinsight_targets.py`.
Its IDs illustrate target selection. See the [separate Wayland launch evidence](https://github.com/agugun/arsnt-studio/issues/25#issuecomment-7801316289).

## Checks

With Core on PATH and the development environment active, I ran the following from the Studio checkout.

```bash
export QT_QPA_PLATFORM=offscreen
unset ARSNT_STUDIO_PACKAGE_CONFIG ARSNT_STUDIO_SPE1_CONFIG
python -m pytest -q tests/test_spe1_integration.py tests/test_package_readiness.py -rs
```

Nine passed and eight live cases skipped as expected. For the next command I set
`ARSNT_STUDIO_SPE1_CONFIG` and `ARSNT_STUDIO_PACKAGE_CONFIG` to the disposable configs from
[S02](S02.md) and [S04](S04.md), using the paired review workspaces described in [#6](https://github.com/agugun/arsnt-studio/issues/6).

```bash
python -m pytest -q tests/test_spe1_integration.py tests/test_package_readiness.py tests/test_resinsight_targets.py tests/test_remaster_projects.py tests/test_evidence.py tests/test_review_decision.py -rs
```

All 151 selected tests passed in 354.52 seconds, including all eight live integration cases.

`uv build --wheel` produced a development wheel with the revised README in its metadata.
Markdown parsing, repository links, shell syntax and `git diff --check` passed.

## Next steps

The User Guide remains under review in [Core #326](https://github.com/agugun/arsnt/issues/326).
Coordinate the install section with #88 and Core #402. Recheck the signed repository, release links and
the desktop entry on the published pair. Add the domain videos when published.
The full release suite, authenticated clients and native desktop installation were not rerun for this documentation change.
An independent client should review the PR before maintainer approval.

## After #88

Updated the draft on top of Studio 0da694d. The independent Studio apt source and keyring
instructions now match #87. The published Core v1.1.1 installer predates the optional Studio path.
Use the contract check for compatibility regardless of the package version.

With the two disposable configurations above, `python -m pytest -q tests/test_version_flag.py tests/test_package_readiness.py tests/test_spe1_integration.py`
passed 18 tests. Checked Markdown links and Bash syntax again. No signed packages were installed or published.
