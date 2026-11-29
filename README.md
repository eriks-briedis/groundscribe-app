# GroundScribe

A writing editor for technical articles that keeps each factual claim next to
the source passage it came from, and tells you when the material you supplied
does not support it.

You load the documents for an article, tell the model what you want drafted,
and then iterate: edit the text yourself, or select a passage and leave a
comment for the model to rewrite it. Throughout, claims stay linked to their
sources so you can inspect the evidence.

Source links and automated checks help you inspect a draft. They are not a
guarantee that it is true.

> **Status: under construction.** The paragraphs above describe where the
> project is going, not what it does today. What exists now:
>
> - **Accounts and sign-in**, in the web app: first-run setup, sign-in and
>   sign-out, one-time setup and reset links, changing a password, a person's
>   own sessions, and administrator-managed accounts, with per-user ownership
>   enforced on the server.
> - **Projects**, in the web app: create, list, rename and delete.
> - **The editor**, with autosave, version history (name, compare, restore)
>   and Markdown export.
> - **Sources**, at the API level: upload, text extraction and search. Their
>   screen is being built.
> - **Claim records and claim checking**, at the API level: marked sentences
>   become claims with linked evidence, states and a history, kept right as text
>   and sources change, and a background check finds factual assertions and
>   judges each against the sources with the writer's own model. Its editor
>   integration is being built.
> - **Drafting from pointers**, at the API level: the writer's pointers, notes,
>   reader and voice, with their sources when there are any, become a first
>   draft in Markdown written by the writer's own model and streamed as it is
>   written. The server never changes the article: the web app inserts the
>   Markdown into the editor, and its screen is being built.
> - **Comments and proposed edits**, at the API level: a comment on selected
>   text becomes an instruction the writer's model answers with an edit, checked
>   against the article and stored as a proposal the writer accepts or rejects.
>   The server never changes the article: the web app applies an accepted edit,
>   and its screen is being built.
> - **Model clients and the connection test** exist in the code, but a model
>   cannot be configured from the application yet.
>
> Planned, and not usable yet: configuring a model, claim checking in the
> editor and comments for the model in the editor. This file is updated as each feature
> lands.

## Principles

- **The editor is the product.** Writing, saving, version history and export
  never need a model, a score or an approval.
- **Bring your own model.** Each user configures their own endpoint and key.
  There is no bundled provider and no fallback to another one.
- **Private by default.** Each user's projects, sources and model credentials
  are their own. Administrators manage accounts, not content.
- **Honest about uncertainty.** A finding says "not supported by the supplied
  sources", never "false".

## Quick start

With Docker:

```sh
git clone <repository-url> groundscribe
cd groundscribe
docker compose up -d
```

Without Docker ([uv](https://docs.astral.sh/uv/), Python 3.12 and Node 22):

```sh
uv sync
npm --prefix frontend ci && npm --prefix frontend run build
uv run groundscribe serve
```

Then open <http://localhost:8000> and create the administrator account. There
is no default account or password.

One process serves the web app, the API and the background jobs. Data is kept
in one place: the `groundscribe-data` volume with Docker, `var/` in the
checkout without. Nothing has to be configured; the
[installation guide](docs/installation.md) covers backup, upgrades, HTTPS,
PostgreSQL and every setting.

## Development

```sh
uv sync
scripts/dev.sh
```

This migrates the database, then starts the API with reload, the background
worker and the web app's development server. Open <http://127.0.0.1:5173>.
`API_PORT`, `WEB_PORT` and `HOST` change where it listens. See
[Development](docs/development.md).

## Documentation

- [Installation](docs/installation.md): running it, backup, upgrades, HTTPS, PostgreSQL, settings.
- [Architecture](docs/architecture.md): how the parts fit together.
- [API](docs/api.md): a tour of the HTTP routes.
- [Document format](docs/document-format.md): the article's JSON, links, anchors and Markdown.
- [Sources](docs/sources.md): what can be added, how it is read, and the limits.
- [Claims and evidence](docs/claims.md): the states of a claim, when they change, and what is kept.
- [Drafting](docs/drafting.md): what a first draft is made from, what is sent to the model, the limits.
- [Comments and proposed edits](docs/comments.md): what a comment covers, what the model is sent, what is verified, the decisions.
- [Model connections](docs/models.md): the model layer and the connection test.
- [Development](docs/development.md): tests, checks, conventions, the browser driver.
- [Accounts](docs/accounts.md): roles, setup links, sessions, lockout, recovery, security.
- [Contributing](CONTRIBUTING.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/src/groundscribe/` | API, background worker, storage, model clients |
| `Dockerfile`, `compose.yaml` | The container image and how to run it |
| `backend/alembic/` | Database migrations |
| `backend/tests/` | Backend tests |
| `frontend/` | Web application (React, TypeScript) |
| `prompts/` | Versioned prompt templates |
| `contracts/` | The API contract generated from the backend |
| `design/` | Screen mock-ups, light and dark: reference material, not runnable from a clone |
| `e2e/` | Headless-browser driver and end-to-end tests |
| `scripts/` | Development script and repository checks |

## Licence

GroundScribe is released under the [MIT licence](LICENSE).
