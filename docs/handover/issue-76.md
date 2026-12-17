# #76: read ARSNT database schema 25

Client: Claude Code. Studio branch `fix/76-schema-25` from `main` `e2b0f9b`; Core `main` `543ef82` (agugun/arsnt#382
merged: schema 25, contract 1). Studio test environment: a fresh venv with `pip install -e '.[dev]'`; PySide6 6.12.1,
pytest 9.2.0, pytest-qt 4.5.0.

## What changed

Core's migration `decks_require_consistent_models` (agugun/arsnt#368) takes the database to schema 25. Studio pinned
schema 24 and refused every upgraded workspace.

- `SCHEMA_VERSION = 25` in `arsnt_studio/backend.py`. Studio still accepts exactly one schema.
- The tests' workspace fixture is at schema 25. The examples of an unsupported schema are now 24 and 26.
- **Two new recordings of Core's real `arsnt contract --json`**, from Core `543ef82`, with the workspace path
  replaced by `{workspace}` as before:
  - `tests/fixtures/contract-1-schema-25.json`: a fresh workspace at schema 25 (exit 0, state `current`). It is the
    tests' default contract now.
  - `tests/fixtures/contract-1-upgrade-schema-25.json`: the same workspace with its database taken back to schema 24
    (the old deck trigger, `user_version` 24). Exit 2, state `upgrade`, pending `decks_require_consistent_models`.
- **The old recordings are kept unchanged** as recordings of older Cores. The tests that use them to stand for a Core
  without `review list` or without #339's options read them through `older_core`, which raises their schema to
  Studio's, so those tests still check the missing command or option, not the schema refusal.

## Checks

- `QT_QPA_PLATFORM=offscreen python -m pytest -q`: 296 passed, 8 skipped (the opt-in integration tests).
- Before the test changes, with only the pin raised: 26 failed, all reading a schema-24 recording.

## Not verified

- Studio against a real upgraded workspace in the GUI; the backend tests cover the schema check with Core's real
  answers.

## Docs

The Google Docs guides: the Core upgrade note (schema 25; Studio must be the matching 1.2.0) is handed over on
agugun/arsnt#326.
