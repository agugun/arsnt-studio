# Handover: Issues #342 and #343 — simulations in the background, failures explained

- **Client:** Claude Code
- **Issues:** #342, #343 (children of #108)
- **Branch:** `feature/342-background-run`

## What changed

- `arsnt study run` has its own slot (`Studio.run_process`): no time limit in Studio, and the pages stay usable. The status bar shows the run and its time. One at a time; closing Studio asks first.
- Studio asks Core to wait up to 30 days (`--timeout`, which 1.2 also has). Core's default is one hour; after that its run task isn't completed.
- Loading data, builds and reports get 10 minutes; other commands keep 30 seconds. A command Studio gives up on is called that, not refused.
- A failed run: Core's answer, what Core recorded (`runs.note`, read only), where Flow's log is, what to do next.
- ARSNT's approval guards and Core are unchanged. An approval recorded while a run goes on is checked by Core, as from a terminal.

## Not covered

- If Studio is closed or ends during a run, Flow goes on but nobody stores its results.
- Progress is the elapsed time, not the simulated date (`arsnt runs watch` in a terminal shows that).
