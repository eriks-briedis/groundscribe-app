# GroundScribe main flow — entire project

**These mock-ups are reference material.** They are an export from a design
tool, kept so the screens can be compared with what was drawn. Two things
follow from that:

- **They cannot be opened from a clone of this repository.** Each page needs
  the tool's viewer runtime in `_runtime/`, which is not included here.
  Without it the `.dc.html` files do not render.
- **They refer to web fonts** loaded from a font service, so viewing them
  makes requests to another site. The application itself bundles its fonts
  and makes none.

The rest of this file is the export's own description of its contents.

This project’s pages, files, and uploads as this browser tab had them at export.
Anything left out is listed below.

## Contents

### Light

- `Main.dc.html` — 01 First-run administrator setup
- `Users.dc.html` — 02 Admin: accounts
- `SignIn.dc.html` — 03 Sign in
- `ModelConnection.dc.html` — 04 Model connection
- `Sources.dc.html` — 05 Sources: upload and processing
- `DraftBrief.dc.html` — 06 Optional draft brief
- `EditorEvidence.dc.html` — 07 Editor: evidence panel
- `EditorStale.dc.html` — 08 Editor: claim changed after checking
- `EditorComments.dc.html` — 09 Editor: selection comments
- `EditorReview.dc.html` — 10 Editor: review proposed edits
- `Export.dc.html` — 11 Export
- `ColourA.dc.html` — Colour A: Ink + Marker
- `ColourB.dc.html` — Colour B: Pine + Marker
- `ColourC.dc.html` — Colour C: Cobalt + Marker
- `Projects.dc.html` — 12 Projects
- `Password.dc.html` — 13 Settings: password
- `Sessions.dc.html` — 14 Settings: active sessions
- `Versions.dc.html` — 15 Version history
- `AttachEvidence.dc.html` — 16 Dialog: attach evidence
- `ResolveFinding.dc.html` — 17 Dialog: resolve finding

### Dark

- `MainDark.dc.html` — Dark: 01 First-run administrator setup
- `UsersDark.dc.html` — Dark: 02 Admin: accounts
- `SignInDark.dc.html` — Dark: 03 Sign in
- `ModelConnectionDark.dc.html` — Dark: 04 Model connection
- `SourcesDark.dc.html` — Dark: 05 Sources: upload and processing
- `DraftBriefDark.dc.html` — Dark: 06 Optional draft brief
- `EditorEvidenceDark.dc.html` — Dark: 07 Editor: evidence panel
- `EditorStaleDark.dc.html` — Dark: 08 Editor: claim changed after checking
- `EditorCommentsDark.dc.html` — Dark: 09 Editor: selection comments
- `EditorReviewDark.dc.html` — Dark: 10 Editor: review proposed edits
- `ExportDark.dc.html` — Dark: 11 Export
- `ProjectsDark.dc.html` — Dark: 12 Projects
- `PasswordDark.dc.html` — Dark: 13 Settings: password
- `SessionsDark.dc.html` — Dark: 14 Settings: active sessions
- `VersionsDark.dc.html` — Dark: 15 Version history
- `AttachEvidenceDark.dc.html` — Dark: 16 Dialog: attach evidence
- `ResolveFindingDark.dc.html` — Dark: 17 Dialog: resolve finding

### Other files

- `canvas.json` — the canvas: its pages, where each artboard sits, its notes and shapes
- `_runtime/` — what runs the pages in a browser; not part of the design, and
  not included in this repository

## Viewing

With `_runtime/` in place, to view a page, start a local web server in this folder (for example `python3 -m http.server`), then open an artboard’s `.dc.html` file through it. Opening the file directly may not work, because some browsers block its scripts.

## Left out of this export

The export never includes hidden files (files whose names start with a dot) or
files the editor keeps for its own use.
