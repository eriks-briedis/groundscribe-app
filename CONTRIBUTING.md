# Contributing

## Before you open a pull request

Run the same checks CI runs. All of them must pass.

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python scripts/check_no_workarounds.py

cd frontend
npm run typecheck
npm test
npm run build
```

`uv run pre-commit install` and
`uv run pre-commit install --hook-type commit-msg` run most of these on each
commit.

## Conventions

- **Tests come with the change.** Backend coverage is gated at 90%. Test names
  state the behaviour they protect.
- **Types are strict** on both sides: `mypy --strict` and TypeScript `strict`.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org):
  `type(scope): summary`, then a short body saying what changed and why. One
  coherent change per commit.
- **Comments say why**, not what. No commented-out code.
- **The API contract is generated.** After changing a route or schema, run
  `uv run groundscribe contracts export`; CI fails if `contracts/openapi.json`
  is out of date.

## Rules that are not negotiable

- **A model is reached only through an endpoint and key the user supplied.**
  Nothing that borrows another product's sign-in, reads another tool's
  credential files, or imitates another client may enter the repository.
  `scripts/check_no_workarounds.py` enforces this.
- **No silent fallback** to a different model or provider.
- **Ownership is enforced on the server**, for every read, write, export and
  background job, not only in the interface.
- **No personal or machine-specific data** in code, tests, fixtures or
  documentation. Examples use `localhost`, `example.com` and role names such as
  `writer`.

See [docs/development.md](docs/development.md) for how the code is organised
and how to run it.
