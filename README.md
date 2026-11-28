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
> project is going, not what it does today. What works today:
>
> - **Accounts**, in the web app: first-run setup, sign-in and sign-out,
>   one-time setup and reset links, changing a password, a person's own
>   sessions, and administrator-managed accounts, with per-user ownership
>   enforced on the server.
> - **Projects, documents and version history**, in the API: create, save,
>   autosave, name, compare and restore. The editor screens that use them are
>   being built.
>
> Planned, and not usable yet: model connections, uploading sources, drafting
> with a model, claim checking against sources, comments for the model, and
> export. The code for calling a model and recording what it answered exists,
> but nothing in the application reaches it yet. The full list is in
> [`app-description.md`](app-description.md); this file is updated as each
> feature lands.
>
> A licence has not been chosen yet.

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
- [Development](docs/development.md): tests, checks, conventions, the browser driver.
- [Accounts](docs/accounts.md): roles, setup links, sessions, lockout, recovery, security.
- [Product description](app-description.md): what the application must do.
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
