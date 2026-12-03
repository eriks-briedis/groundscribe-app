<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="GroundScribe" width="420">
  </picture>
</h1>

GroundScribe is a self-hosted writing editor for people who write articles
from source material: notes, reports, result files, an earlier draft. You load
the documents into a project, which can hold several articles that draw on them,
and either write, or tell a model what an article should say and get a first draft. You then change it yourself, or
select a passage and leave a comment for the model to answer with a proposed
edit. Factual sentences are
linked to the passages of your sources that bear on them and checked against
them, so you can see which statements your material does not support.

You bring your own model: any OpenAI-compatible endpoint, the Anthropic
Messages API, or Ollama. Several people can share one installation, and each
person's projects, sources and model key are private to their account.

A link to a source and an automated check help you inspect a draft. They are
not a guarantee that it is true.

**Status:** early, version 0.1. It is complete enough for daily writing, and
it will change: back up the data directory before an upgrade, and read the
[changelog](CHANGELOG.md) for what a release needs.

## What it does

- **Accounts.** The first person to open it creates the administrator, who
  adds the others with one-time setup links. No email is sent and there is no
  default password. Administrators manage accounts, not content.
- **Projects and articles.** A project holds sources and any number of articles
  that share them, private to its owner. Each article has autosave, named
  versions, comparison and restore, and its own claims and comments. An article
  uses the sources it needs and none is expected to use them all.
- **Sources.** Markdown, text, CSV, PDF and Word files, or pasted text. The
  original is kept unchanged, and each passage remembers its line, page, row
  or paragraph. No model is involved in reading a source.
- **Tables from sources.** Choose the columns and rows of a CSV, TSV or Markdown
  table in a source, sort them by one column, and put them in the article as a
  table. The values are copied as they are and the table remembers where they came
  from: when the source is replaced it says the table is out of date, and updates
  it in one step when you ask. No model is involved.
- **Drafting.** A short brief (pointers, your own reactions, reader, length,
  voice) and the sources you choose become a first draft, with or without
  sources. Where the material is silent the draft says `[TODO: ...]` instead of
  inventing a fact.
- **Claim checking.** A model finds the factual sentences, and each is judged
  against the passages of your sources. Every claim is one of six states, such
  as evidence-linked, potentially unsupported or contradicted. You can attach
  evidence yourself, recheck, or keep a sentence as written and say why.
- **Comments and proposed edits.** Select text, say what should change, and the
  model proposes a replacement shown inline. The comment stands beside the text,
  as in a word processor. You accept, reject or retry each one, or all at once,
  and can undo an accepted edit.
- **Notes on the whole article.** Leave a note on structure, voice or style and
  the model rewrites the whole article. You see which paragraphs change and use
  the revision entirely or not at all; the earlier text stays in Versions.
- **Editorial review.** Hand the finished article to your model as to an editor:
  it says whether the article is ready to publish as writing and gives notes on
  structure, clarity, language and style, each quoting the passage it is about.
  Whether the facts hold is left to the claim check. You accept a note as a
  comment, adjust its words or discard it; the review never changes the article.
  Ask again and the editor is told what it found before and what you did about
  each note, weighs its notes as ones to settle or optional, and says the article
  can be published when nothing that matters is left.
- **Model calls.** Every call to a model is kept: what was sent, word for word,
  what came back, the retries, the tokens and the time. Read it for a project, or for one of
  its articles from the editor, or under Settings for everything; a link beside a draft, a check, a fix, a
  revision or a review opens that run. Delete it when you like. Only you can see it.
- **Export.** Markdown, to download or copy, optionally with a footnote naming
  the source of each evidence-linked claim.
- **Sources from your coding assistant.** An access key lets an assistant that
  speaks MCP add a pack of sources to a project, after showing you a preview of
  what is new and what changed. It sends originals, never calls a model and never
  touches the article. See [docs/mcp.md](docs/mcp.md).
- **Your own infrastructure.** One process serves the web app, the API and the
  background jobs. SQLite by default, PostgreSQL if you prefer. Docker Compose
  is included.

Writing, saving, versions and export never need a model. Drafting, requested
edits, revisions, reviews and claim checking use the connection each user saves in Settings, and
never any other.

## Screenshots

Taken from the running application, with a demo project of invented material and a scripted
stand-in for the model ([how they are made](docs/development.md#readme-screenshots)).

![A project page listing three articles with their word counts, open comments and claim findings, and a Sources card with three sources](docs/images/project.png)

*A project holds the sources its articles share, and the articles themselves.*

![The Sources screen: three files, each read and addressable by line or row, with the text of eval-run-notes.md open beside the list with its line numbers](docs/images/sources.png)

*Sources are kept as they came, and every passage keeps its place in them.*

![The draft brief: what the article should say, the writer's own reactions, reader, length and voice, with the sources to draw on ticked](docs/images/draft-brief.png)

*A draft starts from a short brief: pointers, your own reactions, a reader, a length, a voice, and the sources to draw on.*

![The editor with factual sentences underlined by state and, beside it, the Evidence panel quoting the source lines that support the selected claim](docs/images/claims-evidence.png)

*Factual sentences are marked by state. Select one to see the passage of your sources that supports or contradicts it.*

![The editor with two comments beside the text, each with an edit proposed by the model drawn inline in the article, and the Comments panel with Accept, Reject and Retry buttons](docs/images/comments-edits.png)

*Comment on a passage and ask for a fix. The proposal appears in the text, and nothing changes until you accept it.*

![The editorial review: a verdict of nearly ready, a short summary, and notes grouped as To settle before publishing and Optional, each with Accept, Adjust and Discard](docs/images/editorial-review.png)

*The editor's review: a verdict, a summary, and notes to settle before publishing or to leave. An accepted note becomes a comment.*

![The Table from a source dialog: three of six columns of results.csv ticked and renamed, rows chosen by the words in a column, and a preview of the two rows that result](docs/images/table-from-source.png)

*A table built from a source: choose columns and rows, see the preview, and the table stays linked to its file.*

![A model call opened: the settings it was made under, the messages sent to the model word for word, and what the model answered](docs/images/model-calls.png)

*Every call to a model is kept: what was sent, word for word, and what came back.*

## Quick start

### With Docker

Requires Docker with the Compose plugin.

```sh
git clone https://github.com/eriks-briedis/groundscribe-app.git groundscribe
cd groundscribe
docker compose up -d
```

The first start downloads the image. Open <http://localhost:8000>. If port 8000 is taken, start it with
`GROUNDSCRIBE_PORT=8080 docker compose up -d` and open that port instead.

### Without Docker

Requires [uv](https://docs.astral.sh/uv/), Python 3.12 and Node 22 or newer.

```sh
git clone https://github.com/eriks-briedis/groundscribe-app.git groundscribe
cd groundscribe
uv sync
npm --prefix frontend ci
npm --prefix frontend run build
uv run groundscribe serve
```

Open <http://127.0.0.1:8000>. `--port` and `--data-dir` change the port and
where data is kept (`var/` in the checkout by default).

By default only the machine it runs on can reach it. To open it from other
devices, see [From other devices](docs/installation.md#5-from-other-devices-local-network-and-tailscale).

## First run

1. **Create the administrator.** The first page asks for a name, a sign-in name
   and a password of at least 12 characters. You are signed in at once.
2. **Add a model connection.** Settings, Model connection: choose the API type,
   enter the base URL, key and model name, press Test connection, then Save. You
   can skip this to write, add sources and export first.
3. **Create a project.** Projects, New project: it opens in the editor of its
   first article. You can also drop files on the Projects page to start one with
   them. Open the project's page for its articles, and add more with New article.
4. **Add sources.** Choose files, drop them, or paste text. They belong to the
   project, so every article of it can draw on them. Reading takes
   seconds and you can start writing meanwhile.
5. **Draft or write.** Press Draft in the editor, fill in the brief and Generate
   draft. Or just write in the editor.
6. **Check claims.** Press Check now in the left panel. Select a highlighted
   sentence to see the evidence, attach a passage, or resolve it.
7. **Comment and fix.** Select text, Comment on selection, say what should
   change, then Fix this or Fix all pending. Accept or reject each proposal. For
   a note on the whole article, use Add a note in the Comments tab, then Revise
   the article.
8. **Export.** Export, then Download .md.

[The user guide](docs/guide.md) covers each step, what is sent to the model at
each one, and what is never sent. To add other people, an administrator uses
Settings, Accounts and passes each person their setup link.

## Configuration

Nothing needs to be set to start. The usual settings, all optional:

| Setting | Default | Meaning |
|---|---|---|
| `GROUNDSCRIBE_PORT` | `8000` | Docker Compose: the port published on the host. |
| `GROUNDSCRIBE_BIND` | `127.0.0.1` | Docker Compose: the host address it is published on. `0.0.0.0` opens it to other devices. |
| `GROUNDSCRIBE_DATA_DIR` | `var/` (checkout), `/data` (container) | Where the database, stored content and keys live. |
| `GROUNDSCRIBE_DATABASE_URL` | SQLite file in the data directory | Use PostgreSQL instead. |
| `GROUNDSCRIBE_ENCRYPT_BLOBS` | off | Encrypt stored content at rest. Turn it on before first use. |
| `GROUNDSCRIBE_TRUST_PROXY` | off | Believe the `X-Forwarded-*` headers of a reverse proxy. |
| `GROUNDSCRIBE_MODEL_ENDPOINTS` | `any` | `public` refuses model addresses on a private network. |
| `GROUNDSCRIBE_WORKER_JOBS` | `4` | How many background jobs one worker runs at once. |

In a checkout, settings can also go in a `.env` file (copy
[`.env.example`](.env.example)). [Installation](docs/installation.md) lists
every setting and covers backup, upgrades, HTTPS and PostgreSQL.

## Documentation

- [User guide](docs/guide.md): the tasks of a writer, from a first project to export, and what each sends to the model.
- [Installation](docs/installation.md): running it, backup, upgrades, HTTPS, PostgreSQL, settings.
- [Accounts](docs/accounts.md): roles, setup links, sessions, lockout, recovery, security.
- [Sources](docs/sources.md): what can be added, how it is read, and the limits.
- [Drafting](docs/drafting.md): what a first draft is made from, what is sent to the model, the limits.
- [Claims and evidence](docs/claims.md): the states of a claim, when they change, and what is kept.
- [Comments and proposed edits](docs/comments.md): what a comment covers, what the model is sent, what is verified, the decisions.
- [Editorial review](docs/review.md): the editor's verdict, weighted notes, rounds and what is sent.
- [Tables from sources](docs/tables.md): building a table from a source, and keeping it current.
- [Adding sources from a coding assistant (MCP)](docs/mcp.md): access keys, the tools, limits and security.
- [Model connections](docs/models.md): the three API types and the connection test.
- [Model calls](docs/traces.md): what is kept of every call to a model, what is removed, and how to delete it.
- [Document format](docs/document-format.md): the article's JSON, links, anchors and Markdown.
- [API](docs/api.md): a tour of the HTTP routes.
- [Architecture](docs/architecture.md): how the parts fit together.
- [Development](docs/development.md): checks, tests, conventions, the browser driver.
- [Contributing](CONTRIBUTING.md).
- [Changelog](CHANGELOG.md): what changed in each release, and what an upgrade needs.
- [Security policy](SECURITY.md): how to report a vulnerability, and what counts as one.

## Development

```sh
uv sync
scripts/dev.sh                          # API with reload, worker and web app, at http://127.0.0.1:5173
uv run ruff check . && uv run mypy && uv run pytest
npm --prefix frontend run typecheck && npm --prefix frontend test
```

[Development](docs/development.md) lists every check CI runs and how to run
it locally.

## Repository layout

| Path | Contents |
|---|---|
| `backend/src/groundscribe/` | API, background worker, storage, model clients |
| `backend/alembic/` | Database migrations |
| `backend/tests/` | Backend tests |
| `frontend/` | Web application (React, TypeScript) |
| `prompts/` | Versioned prompt templates |
| `contracts/` | The API contract generated from the backend |
| `docs/` | Documentation |
| `design/` | Screen mock-ups, light and dark: reference material, not runnable from a clone |
| `e2e/` | Headless-browser driver and end-to-end tests |
| `scripts/` | Development script and repository checks |
| `Dockerfile`, `compose.yaml`, `compose.build.yaml`, `compose.postgres.yaml` | The container image, how to run it, how to build it yourself, and PostgreSQL beside it |

## Licence

GroundScribe is released under the [MIT licence](LICENSE).
