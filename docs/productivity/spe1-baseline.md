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
| fluid | 15 | 4 | 2 | 13 |
| geo | 14 | 2 | 5 | 9 |
| res | 11 | 2 | 2 | 9 |
| well | 13 | 2 | 4 | 9 |
| deck | 12 | 4 | 2 | 10 |
| run | 4 | 1 | 0 | 4 |
| **Total** | 74 | 15 | 15 | 59 |

Administrative actions by reason:
- confirmation: 14
- dependency+id: 5
- navigation: 29
- operate: 7
- setup: 4

Without `setup` and `operate`, the administrative actions on the path are 48, against 15 engineering ones.

**Corrected on 2026-12-29.** The first count took the model builds, the deck build and the run as terminal
commands. Studio 1.2.0's Workflow page offers each of them (*Build Fluid/Geo/Res/Well (Core)*, *Build Deck (Core)*,
*Run Simulation (Flow)*, each after a Yes), and the protocol takes Studio wherever that release offers the step. Those
six steps are now counted in Studio: select the task on the Workflow page, click the action, confirm. That adds 18
actions and one context switch. Studio 1.2.0 ran all six on the verification workspace (study W), to the same run
result.

### What the 1.2 path is like

- **Two applications for every model, three for fluid and the deck.**
  - Data and task completion are terminal commands. Builds and the run are on Studio's Workflow page.
  - Looking and deciding are in Studio. Fluid's evidence is an HTML report that opens in a browser: Studio 1.2.0's
    QC page shows fluid's summary and assumptions, with no views.
  - The initial state is looked at in ResInsight.
- **Every decision is followed by a command that carries an ID.** In Core 1.2.1, an approval or acceptance doesn't
  complete the study task. The engineer types `arsnt study task MyFirstStudy <kind> complete --result
  '{"version_id": N}'` (or `deck_id`), 5 times on the path.
- **Dependencies are the engineer's to manage.** Rock and Well refuse to build until Geological's task is complete:
  "res can't start: it waits for geo".
- **Confirmation ceremony.** Each decision needs a dialog button or a typed word or label, besides the decision itself,
  and each Studio build or run a Yes: 14 actions.
- **Navigation is the largest share:** 29 of 59 administrative actions.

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

## After: Core and Studio `main` (M0A pieces merged)

- **Revisions:** Core `main` 513f64a (with agugun/arsnt#660, #669 and #680) and Studio `main` 9b82b30 (with #284 and
  #288), each installed from its revision into its own virtual environment; the same platform as above.
- **Actions:** [spe1-actions-main.csv](spe1-actions-main.csv), on the same protocol and rule.

| Step | Actions | Context switches | Engineering | Administrative |
|---|---:|---:|---:|---:|
| setup | 4 | 0 | 0 | 4 |
| data | 1 | 0 | 0 | 1 |
| fluid | 14 | 1 | 2 | 12 |
| geo | 18 | 0 | 10 | 8 |
| res | 10 | 0 | 2 | 8 |
| well | 12 | 0 | 4 | 8 |
| deck | 11 | 0 | 2 | 9 |
| run | 4 | 0 | 0 | 4 |
| **Total** | 74 | 1 | 20 | 54 |

Administrative actions by reason:
- confirmation: 13
- navigation: 30
- operate: 7
- setup: 4

Without `setup` and `operate`, the administrative actions on the path are 43, against 20 engineering ones.

### What changed, step by step

| Step | Actions | Switches | Engineering | Administrative |
|---|---:|---:|---:|---:|
| setup | 4 → 4 | 0 → 0 | 0 → 0 | 4 → 4 |
| data | 1 → 1 | 0 → 0 | 0 → 0 | 1 → 1 |
| fluid | 15 → 14 | 4 → 1 | 2 → 2 | 13 → 12 |
| geo | 14 → 18 | 2 → 0 | 5 → 10 | 9 → 8 |
| res | 11 → 10 | 2 → 0 | 2 → 2 | 9 → 8 |
| well | 13 → 12 | 2 → 0 | 4 → 4 | 9 → 8 |
| deck | 12 → 11 | 4 → 0 | 2 → 2 | 10 → 9 |
| run | 4 → 4 | 1 → 0 | 0 → 0 | 4 → 4 |

- **Context switches: 15 → 1.** The only switch left is from the terminal (setup and data) into Studio:
  - fluid's evidence opens in Studio (*Load fluid QA/QC*: Core's stored PVT tables and plots), not in a browser;
  - the initial state opens in Studio (*Inspect Init & FIP QA/QC*), not in ResInsight;
  - no study task is completed in the terminal.
- **No `dependency+id` actions: 5 → 0.** Approving a study's first version, or accepting its first deck, adopts it
  and completes its task (agugun/arsnt#680).
- **Engineering: 15 → 20.** Geological's QC page offers 9 views where 1.2 offered 4, and each view looked at counts.
  This is more evidence, not more administration.
- **Administrative: 59 → 54,** and without `setup` and `operate`: 48 → 43. The 5 fewer are the ID commands. Navigation
  is 29 → 30 and confirmation 14 → 13:
  - reaching fluid's evidence takes *Load fluid QA/QC* on the QC page (one more click than opening 1.2's report);
  - the decision bar hides once fluid's stored QA/QC is shown, so fluid's decision goes back to Reviews (as in 1.2);
  - the browser's "Open external artifact" Yes is gone.
- **Total actions: 74 → 74.** Fewer administrative actions, more views looked at.

### The Readiness page on this path

The protocol takes the route from the page the engineer is on. After a build that is the Workflow page, whose task
offers *Open Reviews*, so the counted route goes through Reviews, as in 1.2. A study opens on Readiness (#284), and
the same steps through it (*Readiness*, the row, *Show evidence*) cost more on `main`:
- geological, rock and well: *Show evidence* selects the version on the QC page but doesn't load it, so *Load QC &
  Visualization* is one more click (4 navigation actions where Reviews takes 3);
- fluid and the initial state: it opens the stored QA/QC page, which has no decision bar, so the decision goes back to
  Reviews.

Taken through Readiness, the path is 78 actions (58 administrative). These are candidates for later Studio issues, not
part of this count.

### How it was checked

- **The counted workspace** (`--client none`, study MyFirstStudy): setup, data, and the fluid and geo builds ran,
  the builds from Studio's Workflow page (`evidence: run` and `driven`). Studio, offscreen, reached the fluid and
  geo evidence and decision screens with `tools/productivity/drive_studio_main.py`:
  - fluid's QC page: 0 views, and *Load fluid QA/QC* shows the stored tables and plots;
  - geo's: 9 views, with the decision bar asking for `MyFirstStudy_Geo v1`;
  - each Reviews decision dialog showed *Confirm & Approve*, *Copy terminal command* and *Close*, and was closed
    unconfirmed.

  Nothing was decided.
- **The verification workspace** (`--client none --auto-approve`, study V): Studio's Workflow page built the four
  models and the deck and ran Flow ("Run 1 finished and stored … FOPR 5.56e+03, FPR 3.73e+03"). Rock's and Well's QC
  pages showed 1 and 3 views, and *Inspect Init & FIP QA/QC* the initial state (`evidence: verified`).
- **The rest** (`evidence: code`): the decisions themselves and the initial state's Reviews dialog. Core's own test
  (agugun/arsnt `tests/test_adoption.py`, on the SPE1 study) shows that a person's approval and acceptance complete
  the tasks.

### Not measured yet

- **Wall-clock time and the engineer's feedback:** the maintainer's (D5), on both pairs.
- **The ≥30% target:** no claim is made from counts alone (D6). On counts, administrative actions without `setup` and
  `operate` fall by 10% (48 → 43), and context switches by 93% (15 → 1).

## Direct Workflow evidence (#338)

Studio 23dfdf6 (#336 and #337) with Core ab908cd. The [direct ledger](spe1-actions-direct.csv)
uses the same no-AI protocol and the same five individual decisions. From Workflow after each build,
open the one pending revision directly. For ambiguous revisions, a choice is required and this clean
path no longer applies. Existing Reviews and adopted evidence remain available.

| Step | Actions | Context switches | Engineering | Administrative |
|---|---:|---:|---:|---:|
| setup | 4 | 0 | 0 | 4 |
| data | 1 | 0 | 0 | 1 |
| fluid | 9 | 1 | 2 | 7 |
| geo | 16 | 0 | 10 | 6 |
| res | 8 | 0 | 2 | 6 |
| well | 10 | 0 | 4 | 6 |
| deck | 9 | 0 | 2 | 7 |
| run | 4 | 0 | 0 | 4 |
| **Total** | 61 | 1 | 20 | 41 |

Administrative actions by reason:
- confirmation: 13
- navigation: 17
- operate: 7
- setup: 4

Excluding setup and operate, the administrative actions on the path are 30, against 20 engineering
actions. Compared with tagged 1.2, this is 48 → 30 (37.5% fewer). Including setup and operate,
59 → 41 (30.5% fewer). Application switches fall from 15 to 1. Clicks including explicit row selections
fall from 49 to 36. The ledger still includes all 15 evidence looks and five decisions. These are
modeled action counts. Neither administrative time savings nor human UAT have been established.

The earlier ledger above used Inspect Init directly on an automatically accepted deck. On 47f41f8
a pending deck instead needed Open Reviews → Back to deck in Workflow → Inspect Init. Contextual
approval in Fluid and Initialization removed four other actions, bringing that intermediate route to
41 excluding setup and operate. Direct access now saves three actions in Fluid and two each in
Geological, Rock, Well and Initialization relative to that intermediate route.

### Check the navigation

Use a disposable command-line study with the sample in the protocol. With the matching Core on PATH,
run from the Studio checkout using the components pending in each workspace:

```sh
export QT_QPA_PLATFORM=offscreen
python tools/productivity/check_workflow.py "$COUNT_CONFIG" MyFirstStudy fluid geo
python tools/productivity/check_workflow.py "$MODEL_CONFIG" Evidence res well
python tools/productivity/check_workflow.py "$DECK_CONFIG" Pending deck
python tools/productivity/tally.py docs/productivity/spe1-actions-direct.csv
```

The first study leaves Fluid and Geo waiting. For the second use automatic geological setup in a
separate test workspace, disable it before building Rock and Well. In the third disable automation
after the component builds and before deck build. The probe checks a single click from the selected
row to the correct loaded evidence. It never submits decisions. The standard automatic verification
study checks downstream build and run actions separately. The engineering looks and confirmations
are modeled from the controls and available views. No person is assumed to have reviewed them.
