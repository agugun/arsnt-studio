# Studio #308 — M5.22: Schema-29 contract refresh (`deck init-zones`, `deck init-mobile-water`) & release-acceptance check

**Owner:** Antigravity CLI, Studio only (`feature/308-m5-contract-refresh-init-zones-mobile-water`).
**Tracking issues:** #308, #108, #190.
**Verified pair:** Studio `2f8cc65` + `#308` with Core `7d68841` (Contract 1, schema 29, 48 declared commands).

## Changes
1. Refreshed `tests/fixtures/contract-1-schema-29.json` from live Core `7d68841` to include `deck init-zones` (`agugun/arsnt#761` / Studio `#304`) and `deck init-mobile-water` (`agugun/arsnt#766` / Studio `#306`).
2. Added `test_deck_init_auxiliary_commands_declared_and_optional_for_older_core` in `tests/test_cross_repo_contract.py` verifying canonical declaration and graceful `NotDeclared` degradation on older Core for `deck init-state`, `deck init-zones`, and `deck init-mobile-water`.
3. Refreshed `docs/COMPATIBILITY.md` and `CHANGELOG.md`.

## Verification
- Studio offline M4/M5 & contract matrix: **126 passed** (**161 passed** with `test_init_zones_view.py` + `test_mobile_water_view.py`)
- Live Core–Studio paired read-only suite (`test_m5_live_core_pair.py`): **3 passed**
- Core pure-stdlib M4/M5 gates: **32 passed**
- Paired RC wheel build & clean-venv install (`arsnt-1.2.1` 1,106 KB / 229 `.py` + `arsnt_studio-1.2.0` 368 KB / 58 `.py`): **passed**, Contract 1 / schema 29 / 48 commands verified read-only with unchanged SQLite SHA-256.
