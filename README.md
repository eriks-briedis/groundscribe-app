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

> **Status: under construction.** The foundations are in place (storage,
> background jobs, model clients, the web app shell), and so are accounts:
> first-run setup, sign-in, sessions, administrator-managed accounts and
> per-user ownership. The remaining product features in
> [`app-description.md`](app-description.md) are being built in order. This
> file is updated as each one lands.

## Principles

- **The editor is the product.** Writing, saving, version history and export
  never need a model, a score or an approval.
- **Bring your own model.** Each user configures their own endpoint and key.
  There is no bundled provider and no fallback to another one.
- **Private by default.** Each user's projects, sources and model credentials
  are their own. Administrators manage accounts, not content.
- **Honest about uncertainty.** A finding says "not supported by the supplied
  sources", never "false".

## Run it for development

Requirements: [uv](https://docs.astral.sh/uv/), Python 3.12, Node 22.

```sh
uv sync
scripts/dev.sh
```

This migrates the database, then starts the API, the background worker and the
web app. Open <http://127.0.0.1:5173>. Data is kept in `var/` inside the
checkout. There is no default account: the first visit asks you to create the
administrator.

Ports and bind address are set by environment variables:

```sh
API_PORT=8010 WEB_PORT=5183 scripts/dev.sh
```

Other settings are optional and described in [`.env.example`](.env.example).

## Documentation

- [Architecture](docs/architecture.md): how the parts fit together.
- [Development](docs/development.md): tests, checks, conventions, the browser driver.
- [Accounts](docs/accounts.md): roles, setup links, sessions, lockout, recovery, security.
- [Product description](app-description.md): what the application must do.
- [Contributing](CONTRIBUTING.md).

## Repository layout

| Path | Contents |
|---|---|
| `backend/src/groundscribe/` | API, background worker, storage, model clients |
| `backend/alembic/` | Database migrations |
| `backend/tests/` | Backend tests |
| `frontend/` | Web application (React, TypeScript) |
| `prompts/` | Versioned prompt templates |
| `contracts/` | The API contract generated from the backend |
| `design/` | Screen mock-ups, light and dark |
| `e2e/` | Headless-browser driver and end-to-end tests |
| `scripts/` | Development and repository checks |
