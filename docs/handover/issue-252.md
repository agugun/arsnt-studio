# Studio #252: superseded restart state reads are stopped, and recent slices are kept (M2 async loading and bounded cache)

**Owner:** Claude Code.
**Decisions:** D1–D5 as approved on the issue: 32 slices, with a note in the status line (maintainer's answers).
**Branch:** `feature/252-slice-cache`, from `main` (`24421f9`).
**Core:** not changed; the contract, Core's args and every value shown are as before.

**Environment:** Linux container, Python 3.13.18, PySide6 6.12.1, pytest 9.2.0, `QT_QPA_PLATFORM=offscreen`.

## What changed

- **`arsnt_studio/backend.py`:**
  - **`run_core(cmd, cancel, cwd=, timeout=)`:** without `cancel`, `subprocess.run` as before. With a `CoreCancel`, a `Popen` that another thread can stop; a stopped read raises `CoreCancelled`.
  - **`CoreCancel`:** `cancel()` terminates Core's process, then kills it if it hasn't exited after `STOP_GRACE` (2 s, a timer thread, so the GUI never waits). A read asked after `cancel()` starts no process.
  - **`read_sim_state(..., cancel=None)`:** runs Core through `run_core`. Every other reader is unchanged.
- **`arsnt_studio/sim_state_view.py`:**
  - **D1:** a new ask cancels the pending read's `CoreCancel`. `invalidate()` (a new run, Refresh, leaving the stored view) and `stop_reads()` end every read still running, and so does the view's `destroyed` signal, through a set that holds no reference to the view. A stopped worker emits nothing.
  - **D2:** `CACHE_SIZE = 32` answers, an `OrderedDict` keyed by (step, keyword, axis, index, region or None), the oldest used dropped first. Core's parsed answer is kept as a deep copy and handed out as one, so nothing drawn changes what's kept. Refusals and the older-Core notice aren't kept.
  - **D3:** dropped on `invalidate()` (Refresh, a new run) and on each new listing. Before an answer is served, `Connection.load` is checked as `read_sim_state` does; if the storage paths changed, the cache is dropped and the ask goes to the reader, which refuses with its own words. A served answer adds "· from this session's cache: Refresh to read again" to the status line.
  - **D4:** a region slice gets its whole slice from the cache when it's kept, and the worker then reads only the region slice. `mark_outside` now runs on the GUI thread, after the answer arrives; its refusal is shown as before.
- **`arsnt_studio/workbench.py`:** `stop_workbench` (the window closing) calls `sim_state.stop_reads()`.

## Changes of plan

- **No lambda slot (aec8044):** the first push connected a lambda, queued, to the worker's signal object to forget a finished read's cancel. Qt deletes that object once the worker is done, and a queued call could reach it deleted: CI's 3.12 job segfaulted in `test_sim_state_link.py`, and here 4 runs in 15 of the link and cache tests crashed. Running reads are now kept by generation and dropped in `_finished`, the view's own slot; 30 runs in a row pass.
- **`mark_outside` moved:** it ran on the worker; it now runs where the answer is shown, so that a kept whole slice can be used (D4). Same checks, same refusal text.

## Tests

- **`tests/test_sim_state_cache.py` (new), 16 tests:**
  - **The runner:** unchanged without a cancel; a cancelled read ends a real sleeping process; a process ignoring SIGTERM is killed after the grace; a read asked after cancel starts nothing.
  - **The view:** a newer ask stops the pending read's real process and is shown; deleting the view and a new run each stop it.
  - **The cache:** a repeated ask doesn't start Core and gives the same answer and picture, and a change to what's shown doesn't change what's kept; the cache note only on a kept answer; the oldest used goes past 32; Refresh, a new run and a new listing each drop it; changed storage paths go to the reader's refusal; a refusal isn't kept; a region slice after its whole slice reads once, and again from the cache, with the same outside cells.
- **`tests/test_sim_state.py`:** the `core` fixture also answers through `run_core`, from the same recording.
- **`tests/test_sim_state_regions.py`:** the two-read test empties the cache first, so it still covers Core's whole slice being read.

## Limitations

- Other tabs' Core reads aren't stopped or kept (out of scope).
- The cache is this view's, for this session: nothing is written to disk.
