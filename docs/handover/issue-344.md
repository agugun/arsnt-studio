# Handover: Issue #344 — freeze when leaving a large run's page

- **Client:** Claude Code
- **Issue:** #344 (child of #108)
- **Branch:** `feature/344-table-freeze`

`QTreeWidget.clear()` is slow when the table has a current row. `tree_table.clear_tree` gives it up first; the run and well pages empty their tables with it. A bare table of 2,826 rows: 0.93 s before, 0.006 s after.
