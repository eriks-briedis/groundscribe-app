# Contributing

## Getting started

```sh
git clone https://github.com/eriks-briedis/groundscribe-app.git groundscribe
cd groundscribe
uv sync
npm --prefix frontend ci
scripts/dev.sh
```

Open <http://127.0.0.1:5173>. [docs/development.md](docs/development.md)
explains the layout of the code, the tests and the browser driver.

## Before you open a pull request

Run the checks CI runs. All of them must pass.

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run groundscribe contracts export && git diff --exit-code contracts/openapi.json
python3 scripts/check_no_workarounds.py

npm --prefix frontend run contract && git diff --exit-code contracts/api-types.ts
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

CI also runs the tests on PostgreSQL, builds the wheel and the container, and
runs the browser tests. [docs/development.md](docs/development.md#checks) lists
every job, in the order of the workflow, with the command for each.

`uv run pre-commit install` and
`uv run pre-commit install --hook-type commit-msg` run most of the fast ones on
each commit.

## Conventions

- **Tests come with the change.** Backend coverage is gated at 90%. Test names
  state the behaviour they protect.
- **Types are strict** on both sides: `mypy --strict` and TypeScript `strict`.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org):
  `type(scope): summary`, then a short body saying what changed and why. One
  coherent change per commit.
- **Comments say why**, not what. No commented-out code.
- **Documentation comes with the change.** A change a user can see updates the
  [user guide](docs/guide.md) and the page of the feature it touches. A setting
  is added to [docs/installation.md](docs/installation.md) and `.env.example`.
- **The changelog comes with the change.** A change a user or an operator
  can notice adds a line to [CHANGELOG.md](CHANGELOG.md), under the next
  version.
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
