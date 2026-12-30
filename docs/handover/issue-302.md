# Studio #302 — M5.21: Schema 28–29 contract sync, M4/M5 integration & packaging qualification

**Owner:** Antigravity CLI, Studio only (`feature/302-m5-schema-29-contract-sync`).
**Tracking issues:** #302, #108, #190.
**Verified pair:** Studio `adde26c` + `#302` with Core `a58544d` (Contract 1, schema 29, 46 declared commands).

## Summary of Changes
1. **Additive schema 28–29 read-only support (`arsnt_studio/backend.py`):**
   - Core migrations 28 (`fluid_generation_outcomes`, `agugun/arsnt#695`) and 29 (`fluid_generation_preparations`, `agugun/arsnt#701`) add internal append-only tables with no breaking changes to Studio-read tables.
   - Updated `SUPPORTED_SCHEMAS` to `{25, 26, 27, 28, 29}` and updated error text cleanly; schema `30` and above remain strictly refused without modifying the workspace database.
2. **Canonical Contract 1 / schema 29 fixture (`tests/fixtures/contract-1-schema-29.json`):**
   - Recorded directly from live Core `a58544d` (46 commands, including `study readiness`, `study adopt`, `fluid/geo/res/well auto-qc-status` & `retry-auto-qc`, `deck init-state`, and `deck qc-data` additions `saturation_distributions`, `table_coverage`, `completions`).
   - Kept `tests/fixtures/contract-1-schema-27.json` intact for backwards-compatibility schema-27 tests.
3. **Contract, M4/M5 integration & schema tests:**
   - Updated `tests/test_cross_repo_contract.py`, `tests/test_m5_release_gates.py`, `tests/test_m5_live_core_pair.py` (schema 26 → 29 read-only upgrade gate), `tests/test_backend.py`, `tests/test_gui.py`, and `tests/test_rock_selection.py`.
4. **Compatibility documentation & changelog:**
   - Refreshed `docs/COMPATIBILITY.md` and `CHANGELOG.md`.

## Verification Evidence
- **Studio offline M4/M5 & contract matrix:** `123 passed`
- **Live Core–Studio paired read-only suite (`test_m5_live_core_pair.py`):** `3 passed` (byte-identical SQLite SHA-256 across all reads and schema 26 → 29 upgrade gate)
- **Core M4/M5 gates (`test_m5_core_*`, `test_sim_qc_dataset.py`, `test_sim_m4_diagnostics.py`):** `32 passed`
- **Studio backend + packaging readiness (`test_backend.py`, `test_package_readiness.py`, `test_m5_packaging_smoke.py`):** `58 passed, 6 skipped`
- **Full Studio offscreen regression sweep (`QT_QPA_PLATFORM=offscreen pytest -q`):** `1,297 passed, 27 skipped, 0 failed`
- **Installation & packaging qualification:**
  - Core wheel (`arsnt-1.2.1-py3-none-any.whl`, 1.1 MB, 226 `.py` modules, `LICENSE`, 6 console scripts) and sdist (`1.5 MB`, 544 entries) built and verified.
  - Studio wheel (`arsnt_studio-1.2.0-py3-none-any.whl`, 354 KB, 53 `.py` modules, `LICENSE`, `arsnt-studio` console script) and sdist (`1.2 MB`, 249 entries) built and verified.
  - Clean paired venv install of both built wheels verified `arsnt --version`, `arsnt contract --json`, `arsnt-studio --help`, and read-only `StudyReader` connection to a fresh schema-29 workspace with unchanged SQLite SHA-256.
  - Shell syntax (`bash -n`) passed on all Core and Studio installer/packaging scripts (`install.sh`, `get.sh`, `check_wheel.sh`, `upgrade.sh`, `build-deb.sh`, `check-sdist.sh`, `check-apt.sh`, `make-apt-repo.sh`).

## Remaining Manual Release-Candidate Gates
- Full SPE1 / SPE9 end-to-end OPM Flow runs on a host with `flow` installed.
- Native Wayland/X11 desktop GUI session verification and signed `.deb` / wheel packaging UAT.
