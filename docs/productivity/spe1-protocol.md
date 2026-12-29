# SPE1 protocol: from a new study to a finished run, without AI (#285)

The steps an engineer takes to take SPE1 from a new study to a stored Flow run, with no AI client. The same steps are
counted on each pair of releases, so the counts can be compared (#110, #108 decision 6).

## The path

1. **Setup:** a command-line workspace (`--client none`), SPE1 fetched, the study made from the sample, Studio started.
2. **Data:** SPE1's deck read into the study's data.
3. **Fluid, Geological, Rock, Well,** in that order. For each:
   1. build it;
   2. look at its evidence;
   3. decide;
   4. let the study go on (on releases where that is a separate step).
4. **Deck:** build it, look at its initial state, accept it, let the study go on.
5. **Run:** Flow runs the deck and its results are stored.

Each step is done in Studio where that release's Studio offers it, and in the terminal where it doesn't. Where a
release offers two ways in Studio, the protocol takes the one on the page the engineer is already on.

Every decision is *approve* or *accept*. Comments, rejections and rebuilds are outside this protocol: they're
counted separately if a later baseline needs them.

## Counting rules

- **One action each:**
  - a terminal command, however long;
  - a click on a button, a tree node, a table row, a menu item or a dialog button;
  - typing into a field (a confirmation word, a version label).
- **Looking:** each view or document looked at is one action. Choosing it isn't counted on top of that.
- **Not counted:** automatic refreshes and waiting.
- **Context switch:** each time an action is in a different application from the one before: terminal, Studio,
  browser, ResInsight. The engineer starts in the terminal.

## Classification (maintainer's rule)

- **Engineering:** looking at evidence (each look), and the one action that records a decision (*Confirm & Approve*,
  *Approve*, *Confirm & Accept Initial State*).
- **Administrative:** everything else, each with its reason:
  - `navigation`: reaching a page, a row or a file;
  - `confirmation`: the button that opens a decision dialog, the typed confirmation word or label, a Yes to open a
    file;
  - `dependency+id`: completing a study task by hand, with a version or deck ID copied into it;
  - `operate`: a command that builds or runs something;
  - `setup`: making the workspace and the study, starting Studio.

`operate` and `setup` are neither looking nor deciding, so the rule puts them under administrative. The baseline
reports them apart, so a reduction can be read with or without them.

## The action list

Each release pair's actions are a CSV in this folder, one row per action in protocol order:
- `step`: the protocol step;
- `app`: where the action happens;
- `action`: what the engineer does;
- `class` and `reason`: from the rule above;
- `evidence`, how the row was checked:
  - `run`: run on the counted workspace;
  - `driven`: reached in Studio, offscreen, on the counted workspace;
  - `verified`: the command ran on a separate verification workspace with Core's `[study] auto_approve`;
  - `code`: read from that release's source, not run.

`tools/productivity/tally.py <csv>` gives the totals.

**Decisions:** no decision is ever recorded by the agent that counts. Core refuses agents at its approval prompt, and
that guard is respected.
- The counted workspace stops at the first decision.
- The steps after a decision are checked on the verification workspace. There, Core approves what passes its
  validator and records the decision as automatic, not as a person's.
- Wall-clock times and the engineer's feedback come from the maintainer (#285 D5).
