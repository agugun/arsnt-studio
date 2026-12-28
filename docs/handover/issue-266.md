# Handover — Issue #266 (M4.15 / #107: Activity Timeline Filtering & Provenance)

Refs: `agugun/arsnt-studio#107`, `agugun/arsnt-studio#38`, `agugun/arsnt-studio#102`, `agugun/arsnt#442`.

## Summary
- Added `arsnt_studio/activity_view.py` (`ActivityTimelinePanel` and `classify_event_origin`) wrapping Studio's existing `self.events` (`QTreeWidget`) on the Activity tab:
  - Filters recorded `study_events` by **Task**, **Actor**, **Origin** (`All origins`, `Human approval`, `AI / agent`, `System / Core`), and free-text search, with one-click **Reset**.
  - Explicitly distinguishes human approvals from AI/agent actions using recorded `actor`/`event`/`detail` metadata without copying private prompts.
  - Displays Core's `study_events` query window (`LIMIT 100`) and warns when the 100-row window is full.
  - Deduplicates identical refresh snapshots and resets filters cleanly on study switch for strict study isolation.
- Preserves `StudioWindow.events` (`QTreeWidget`) and all existing inspector/row-selection hooks.
- Read-only; zero DB writes, zero changes to Claude's spatial viewer or ChatGPT's M0A acceptance workflow.
