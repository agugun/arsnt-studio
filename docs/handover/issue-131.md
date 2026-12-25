# Studio #131 — M0C.6 SCAL table provenance

**Owner:** ChatGPT, Studio only, branch `feature/131-rock-table-origin`.
Studio base merged #130 `6cf76e242ad8b93d26ec41a021bff2efebe3df12`.
Core pinned to merged #492 `8accf1a463b64cc85e629dccb3134e74e3e1a271`.
No Core changes. Source checkouts, not released packages; Python 3.12.16,
PySide6-Essentials 6.12.1, pytest 9.2.0, pytest-qt 4.5.0, plotly 7.2.0.

## Implementation

The native SCAL provenance tab is scoped to the selected SATNUM and lists
the Core-recorded origin and reason, name and source, the ten given/defaulted
Corey parameters and defaults, or table Pc omissions and unmatched spec
coordinates, as applicable. Navigation opens the exact row and relevant SATNUM.
Original values remain intact; explicit table zeros and generated values are
distinct from omitted Pc placeholders. Separate orange diamond marker-only
traces preserve the original zero but never connect it into a supplied Pc
line. Missing/malformed evidence cannot establish provenance; malformed region
entries are refused independently. No new engineering calculations or rules,
regeneration, fit-quality evaluation, acceptance, database writes or migrations;
Core owns the evidence. The loaded snapshot is refreshed explicitly (origin
metadata is not covered by the existing source fingerprint).

![Corey parameters](../screens/rock-origin-corey-synthetic.png)
![Table omissions](../screens/rock-origin-omissions-synthetic.png)
![SWOF capillary pressure](../screens/rock-origin-pc-synthetic.png)

## Verification

- `PYTHONPATH=<Core #492 checkout>:<Studio checkout> QT_QPA_PLATFORM=offscreen python -u tests/fixtures/generate-rock-origin-fixtures.py --studio-smoke`:
  two actual Core CLI-to-native-worker cases passed. Synthetic METRIC mixed
  case uses Core's Corey generators and directly inserted synthetic tabulated
  rows/spec (partial and full parameters, blank/explicit zero Pc, unmatched
  blank, malformed type, unrecorded region). FIELD case has synthetic imported
  metadata, not an actual import. Source links, selected region, exact row and
  marker separation, invalidation, review/server disabled and unchanged
  database/file hashes verified. No proprietary data.
- `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_rock*.py tests/test_fluid*.py tests/test_backend.py tests/test_gui.py::test_unsupported_schema_after_connect_marks_snapshot_stale tests/test_gui.py::test_supported_schema_26_after_connect_refreshes_read_only`:
  **256 passed**, one existing AnyIO warning. Covers old recorded datasets,
  optional declaration gating, malformed evidence isolation and schema 25/26.
- Full suite and exact-head GitHub CI not claimed; independent review pending.
  Existing native legend overlays the chart and can obscure points; zoom or
  use the exact source table to inspect them. No field model/UAT, actual deck
  import or OPM simulation verified.

Docs impact: Studio User Guide QA/QC; protected master guide not edited.
Next: independent review and passing CI before maintainer merge, then
geological QA/QC roadmap (#98) as agreed.
