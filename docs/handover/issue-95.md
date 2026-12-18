# Studio #95 — 1.2.0 documentation handover

Codex owns feature/95-studio-readme. The README revision is 9686faa on Studio 528068d, paired with Core main ab65c02. The tested releases are Studio cd6908f and Core 98fd33c.

The disposable workspace was created with `arsnt workspace create lab --client codex --no-default --no-arsws --no-approve-servers` for the public SPE1 Remaster walkthrough. It contains the separate Recovered Study.

- `arsnt --version` and `arsnt-studio --version` each reported 1.2.0.
- `arsnt contract --json` in the workspace reported contract 1, schema 25 and workspace.state current.
- Rendered the proposed README with `pandoc -f gfm -t html work/pub/r1.md` in the review workspace. Checked the DOM for local anchors and linked previews. All local anchors resolved and all nine previews were present.

No application tests were run (0 passed, 0 skipped). No fresh apt or Windows installation was attempted. The release assets include the signed apt metadata and the Core installer supports WITH_STUDIO=1.

Next, independently review the install instructions against the released scripts and confirm the compatibility table before maintainer merge. Related User Guide edits await review in agugun/arsnt#414.
