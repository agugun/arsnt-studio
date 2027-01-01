# Issue #328 — explicit study baseline update

- Owner: ChatGPT. Studio base `a5fa4e4ac1d7d45e3c7e298bc6c913953e3738d8`; Core contract/readiness reviewed at merged `ab908cd0f07fcaa818951ea5da1e577746b2e837` (Core #833). No installed Core or Studio package used locally.
- Branch: `feature/328-guarded-baseline-adoption`. Synthetic in-memory readiness/board and Core response fixtures only; no private workspace/data.
- Local exact commands (Python 3.12): `python -m unittest discover -s tests -p test_adoption_binding.py -v` — 6 passed, 0 skipped; `python -m compileall -q arsnt_studio tests` — passed. Local pytest and PySide6 unavailable; new Qt/adapter tests and full suite await CI.
- Core owns all writes and eligibility; the UI does not predict exact downstream invalidation. No unguarded fallback in the new direct operation. Existing copy/terminal path remains a diagnostic alternative. The guard compares current study/baseline/task status, not ABA history or downstream snapshots. The refreshed board is authoritative.
- No new Flow run, native desktop qualification, human UAT, productivity measurements, guide edit or release acceptance. Docs impact: User Guide, Test Cases and Troubleshooting planned; no master edit.
- Next: independent PR review and green CI before maintainer merge, then exact-pair qualification and #110/#108 human workflow/UAT and remaining release gates. Core #833 has separate historical preservation and concurrency regression evidence.
