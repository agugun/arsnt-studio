# SPE1 action baseline (#285)

Counts of what an engineer does to take SPE1 from a new study to a stored Flow run without AI, on the protocol in
[spe1-protocol.md](spe1-protocol.md). Each release pair's rows are in a CSV here. The tables are
`tools/productivity/tally.py` on that CSV, and `tests/test_productivity_baseline.py` keeps them in step.

## Before: Core 1.2.1 and Studio 1.2.0 (maintainer's decision, D3)

- **Revisions:** Core `v1.2.1` (7dca5c2e08468dd46a8392c436a959e2e3f94123) and Studio `v1.2.0`
  (cd6908f913d61279643b9e1d4ae2139980d55470), each installed from its tag into its own virtual environment.
- **Platform:** Ubuntu 24.04, Python 3.12.3, PySide6 6.12.1, OPM Flow 2026.10. Flow came from the
  `openporousmedia/opmreleases:2026.10` image, through Core's own `.github/scripts/opm-flow-from-docker.sh`.
- **Not installed:** ResInsight (optional). Studio ran offscreen.
- **Actions:** [spe1-actions-1.2.csv](spe1-actions-1.2.csv).

| Step | Actions | Context switches | Engineering | Administrative |
|---|---:|---:|---:|---:|
| setup | 4 | 0 | 0 | 4 |
| data | 1 | 0 | 0 | 1 |
| fluid | 12 | 4 | 2 | 10 |
| geo | 11 | 2 | 5 | 6 |
| res | 8 | 2 | 2 | 6 |
| well | 10 | 2 | 4 | 6 |
| deck | 9 | 4 | 2 | 7 |
| run | 1 | 0 | 0 | 1 |
| **Total** | 56 | 14 | 15 | 41 |

Administrative actions by reason:
- confirmation: 8
- dependency+id: 5
- navigation: 17
- operate: 7
- setup: 4

Without `setup` and `operate`, the administrative actions on the path are 30, against 15 engineering ones.

### What the 1.2 path is like

- **Two applications for every model, three for fluid and the deck.**
  - Builds, task completion, the deck and the run are terminal commands; Studio 1.2.0 has none of them.
  - Looking and deciding are in Studio. Fluid's evidence is an HTML report that opens in a browser: Studio 1.2.0's
    QC page shows fluid's summary and assumptions, with no views.
  - The initial state is looked at in ResInsight.
- **Every decision is followed by a command that carries an ID.** In Core 1.2.1, an approval or acceptance doesn't
  complete the study task. The engineer types `arsnt study task MyFirstStudy <kind> complete --result
  '{"version_id": N}'` (or `deck_id`), 5 times on the path.
- **Dependencies are the engineer's to manage.** Rock and Well refuse to build until Geological's task is complete:
  "res can't start: it waits for geo".
- **Confirmation ceremony.** Each decision needs a dialog button or a typed word or label, besides the decision itself:
  8 actions.
- **Navigation is the largest share:** 17 of 41 administrative actions.

### How it was checked

The study used is MyFirstStudy, from `arsnt study init MyFirstStudy --sample spe1`, in a scratch workspace.

- **The counted workspace** (`--client none`): setup, data, the fluid build and the geo build ran (`evidence: run`).
  Core's own printed guidance from `study init` and from each build gave the commands that follow.
  - `arsnt review approve` refused here as designed: "Approvals need an interactive terminal (a person typing).
    Agents can't approve." Nothing was decided on this workspace.
  - The `study task … complete` that follows was refused while the version waited: "approve it first". That shows
    it's needed.
- **Studio 1.2.0, offscreen, on the counted workspace,** with `tools/productivity/drive_studio_1_2.py`
  (`evidence: driven`):
  - the Artifacts page listed fluid's report, and opening it asked "Open external artifact";
  - Reviews listed fluid and geo;
  - each decision dialog showed *Confirm & Approve*, *Copy terminal command* and *Close*, and was closed unconfirmed;
  - the QC page opened fluid with 0 views and geo with 4.
- **The verification workspace** (`--client none --auto-approve`) ran the whole path on study V, with Core
  approving what passed its validator, recorded as automatic (`evidence: verified`):
  - data, the four models (fluid, geo, res, well), the deck (built, passed the OPM parser, initialised, accepted
    automatically) and the run;
  - the run ended "Run 1 finished and stored … FOPR 5.56e+03, FPR 3.73e+03";
  - the deck's oil in place: 284,630,656 STB.
- **The rest** (`evidence: code`): Studio 1.2.0's pages for Rock, Well and the initial state, and the views per kind,
  read from Core 1.2.1 on study V's versions: geo 4, res 1, well 3, fluid none.

### Not measured yet

- **Wall-clock time:** at least 3 repetitions, by the maintainer (D5).
- **The engineer's feedback:** the maintainer's.
- **ResInsight:** the initial-state look is counted as the 1.2 guidance gives it (*View Initial State in ResInsight*),
  but wasn't run here.

## After

To be counted on the same protocol once the M0A Studio pieces are on `main` (D4), starting with #284. Each step's
delta is reported, not only the total. No ≥30% claim is made from counts alone (D6).
