# Changelog

What changed in each release, newest first. A release is a tag `vX.Y.Z`; the
container image for it is published under the same version.

Before 1.0 a minor version (0.2, 0.3) may change the API or need a step when
upgrading, and the notes say so under **Upgrading**. Database changes are
applied by the server when it starts. Back up the data directory first:
[Installation](docs/installation.md) says how.

## 0.1.0

The first public release.

- Accounts: an administrator created on first run, one-time setup links for
  the others, private projects for each person, sessions, lockout and recovery.
- Projects that hold sources and several articles that share them.
- Sources from Markdown, text, CSV, PDF and Word files or pasted text, kept
  unchanged, with every passage traceable to its line, page, row or paragraph.
- An editor with autosave, named versions, comparison and restore.
- A first draft from a brief and the sources, on a model you connect: an
  OpenAI-compatible endpoint, the Anthropic Messages API or Ollama.
- Claims linked to the passages that bear on them and checked against them.
- Comments that a model answers with proposed edits, to accept, change or
  discard.
- An editorial review with a verdict and weighted notes, in rounds.
- Tables built from the columns and rows of a table in a source, which stay
  linked to it and say when they are out of date.
- A record of every call to a model, with keys removed.
- Adding sources from a coding assistant over MCP, with access keys.
- Export to Markdown, to download or copy.
- SQLite by default, PostgreSQL as an option, one container.
