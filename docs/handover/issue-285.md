# Handover — Issue #285 (M0A: SPE1 workflow action baseline)

Refs: #110 (M0A), #108 (decision 6), agugun/arsnt#446. Owner: Claude Code.

## Done: the "before" count (Core 1.2.1, Studio 1.2.0)
- **Protocol:** `docs/productivity/spe1-protocol.md`, with D1 (the path), D2 (the counting rules and the
  maintainer's classification) and evidence levels.
- **Actions:** `docs/productivity/spe1-actions-1.2.csv`, one row per action.
- **Totals:** `tools/productivity/tally.py`. On 1.2: 56 actions, 14 context switches, 15 engineering, 41
  administrative. 30 administrative without setup and operate.
- **Baseline:** `docs/productivity/spe1-baseline.md`, with the revisions, the platform and the findings.
- **Evidence script:** `tools/productivity/drive_studio_1_2.py` reaches the Studio 1.2.0 screens offscreen and never
  confirms a decision.
- **Test:** `tests/test_productivity_baseline.py` keeps the documented tables equal to the CSV's totals and checks the
  rows against the protocol.

## How it was run (for the "after" count)
- Install Core's tag and Studio's tag into their own virtual environments.
- Install OPM Flow with Core's `.github/scripts/opm-flow-from-docker.sh`. It needs a Docker daemon; here, `dockerd`
  was started by hand.
- Make two scratch workspaces under a throwaway `HOME`:
  - the counted one, `--client none`;
  - the verification one, `--client none --auto-approve`.
- Core refuses agents at its approval prompt, and that guard is kept: the counted workspace stops at the first
  decision.

## Not done
- **Wall-clock time** (at least 3 repetitions) and **the engineer's feedback:** the maintainer's (D5).
- **The "after" count:** once the M0A Studio pieces are on `main` (D4), starting with #284.
- **Screenshots:** not committed, because they show local workspace paths.

## The after count (2026-12-29, #290)

- **Lists:** `docs/productivity/spe1-actions-main.csv`, Core `main` 513f64a and Studio `main` 9b82b30. The tables are in
  `spe1-baseline.md` › After.
- **Correction to the 1.2 count:** Studio 1.2.0's Workflow page builds each model and the deck and runs Flow. The
  first count took those as terminal commands, against the protocol's rule. They're now counted in Studio, checked by
  driving Studio 1.2.0 on the 1.2 verification workspace (study W).
- **Driver:** `tools/productivity/drive_studio_main.py`, for Studio main. It never decides.
- **The Readiness route** is reported apart (78 actions); its extra clicks are candidates for Studio issues.
- **Still the maintainer's:** wall-clock times and the engineer's feedback (D5).
