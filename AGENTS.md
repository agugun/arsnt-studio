# ARSNT Studio contributor instructions (proposed)

The maintainer owns scope, decisions, approvals and releases. This is an independent repository; never modify ARSNT or ResInsight as a side effect. Read the relevant task, baseline, and source before making changes. Use task-specific branches and worktrees; never force-push, merge, publish, tag or directly push protected main without explicit authorization. Do not create duplicate issues or competing source-of-truth documents.

- ARSNT Core owns calculations, validation, workflow state, model versions, data provenance and approvals. Studio must not duplicate or bypass engineering logic, fabricate missing inputs, relax tolerances, or directly write engineering state to SQLite.
- Read only through the isolated adapter; any future writes must use supported core operations with existing human review controls. Do not grant an external AI the human approval identity.
- No mandatory AI provider, new REST server, database, or simulator. ResInsight remains the external post-processing tool.
- Never commit real studies, credentials, private links, raw restricted data or local configuration. Use public or synthetic fixtures.
- Review exact commit and compatibility before changing the adapter. Explicitly report unsupported versions/schema and stale observations.
- Record actual commands, test outcomes, blockers and next exact step in a handover document. Distinguish code review from runtime verification. No claims of field accuracy based on UI tests.
- Keep UI and engineering tests separate; independent AI review and maintainer approval before release.
