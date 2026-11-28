# Installation

GroundScribe runs as one process that serves the web app, the API and the
background jobs, and keeps everything it stores in one directory. There are two
ways to run it: in a container, or from a checkout.

Either way there is no default account. The first person to open the address
creates the administrator, so set it up before you make it reachable by anyone
else.

## 1. Docker Compose

Requirements: Docker with the Compose plugin.

```sh
git clone <repository-url> groundscribe
cd groundscribe
docker compose up -d
```

Open <http://localhost:8000> and create the administrator account.

No settings are needed. The first start builds the image, which takes a few
minutes. Data is kept in the `groundscribe-data` volume.

```sh
docker compose logs -f     # what it is doing
docker compose stop        # stop it; the data stays
docker compose up -d       # start it again
```

By default the application is reachable from the same machine only. To use
another port, set `GROUNDSCRIBE_PORT`:

```sh
GROUNDSCRIBE_PORT=8080 docker compose up -d
```

To reach it from other machines, read [section 5](#5-behind-https) first.

## 2. Without Docker

Requirements: [uv](https://docs.astral.sh/uv/), Python 3.12, Node 22.

```sh
uv sync
npm --prefix frontend ci && npm --prefix frontend run build
uv run groundscribe serve
```

Open <http://127.0.0.1:8000> and create the administrator account.

`serve` migrates the database, then serves until you press Ctrl-C. Its options:

| Option | Default | Meaning |
|---|---|---|
| `--host` | `127.0.0.1` | Address to listen on. `0.0.0.0` listens on every interface. |
| `--port` | `8000` | Port to listen on. |
| `--data-dir` | `var/` in the checkout | Where everything is stored. |
| `--no-worker` | off | Run no background jobs in this process (see [section 7](#7-separate-api-and-worker-processes)). |

If the web app has not been built, `serve` says so and serves the API only.

## 3. Where data lives, backup and restore

Everything is under the data directory: `/data` in the container (the
`groundscribe-data` volume), `var/` in a checkout.

| Path | Contents |
|---|---|
| `groundscribe.db` (and `-wal`, `-shm` beside it) | The database: accounts, projects, jobs, history. |
| `blobs/` | Stored content: uploaded sources, document versions, records of model calls. |
| `keys/` | Encryption keys, generated on the first start. |

**Back up all three together.** The database refers to the blobs, and the keys
decrypt what is in both.

**Without the keys** the model API keys that users saved cannot be read; each
user has to enter theirs again. If `GROUNDSCRIBE_ENCRYPT_BLOBS` is on, all
stored content is unreadable as well. Nothing can recover a lost key.

Keep a backup as safe as the installation: it contains the keys next to the
data they protect.

Stop the application before copying, so the database files are consistent.

Container:

```sh
# Back up to groundscribe-backup.tar.gz in the current directory
docker compose stop
docker compose run --rm --user root --entrypoint tar -v "$PWD:/backup" groundscribe \
  czf /backup/groundscribe-backup.tar.gz -C /data .
docker compose start

# Restore into an empty volume
docker compose down
docker compose run --rm --user root --entrypoint tar -v "$PWD:/backup" groundscribe \
  xzf /backup/groundscribe-backup.tar.gz -C /data
docker compose up -d
```

Checkout: stop `serve`, then copy the `var/` directory; restore by putting it
back.

With PostgreSQL the database is not in the data directory: back it up with
`pg_dump` at the same time as `blobs/` and `keys/`.

## 4. Upgrading

Back up first. Migrations run on every start, so an upgrade is: get the new
version, start it.

Container:

```sh
git pull
docker compose up -d --build
```

Checkout:

```sh
git pull
uv sync
npm --prefix frontend ci && npm --prefix frontend run build
uv run groundscribe serve
```

There is no automatic downgrade. To go back to an older version, restore the
backup taken before the upgrade.

## 5. Behind HTTPS

Use HTTPS for anything but local use. Put a reverse proxy in front that
terminates HTTPS and forwards to GroundScribe, and tell GroundScribe about it
with one of two settings:

- `GROUNDSCRIBE_TRUST_PROXY=1` when the proxy sets `X-Forwarded-Proto`,
  `X-Forwarded-Host` and `X-Forwarded-For` (most do). GroundScribe then knows
  the request was HTTPS, which address the browser used, and which client is
  signing in.
- `GROUNDSCRIBE_SECURE_COOKIES=1` when the proxy passes the browser's `Host`
  header through unchanged but does not set those headers.

Do not set `GROUNDSCRIBE_TRUST_PROXY` when GroundScribe can be reached without
going through the proxy: anyone can send those headers. Keep the published port
on `127.0.0.1` (the default in `compose.yaml`), or on a network only the proxy
can reach.

For the container, put the setting in a file named `compose.override.yaml`
beside `compose.yaml`. Compose reads it automatically, unless you pass `-f`, in
which case add `-f compose.override.yaml` too:

```yaml
services:
  groundscribe:
    environment:
      GROUNDSCRIBE_TRUST_PROXY: "1"
```

A minimal [Caddy](https://caddyserver.com) configuration, which obtains the
certificate and sets the forwarded headers itself:

```
write.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Two things to check with other proxies:

- Job progress is streamed from `/api/jobs/<id>/events`. Turn response
  buffering off for that path (nginx: `proxy_buffering off;`).
- If the proxy rewrites `Host` and GroundScribe is not told the original, every
  change is refused with "The request came from another origin".

[accounts.md](accounts.md#running-behind-a-reverse-proxy) explains what the two
settings change.

## 6. PostgreSQL

SQLite is the default and suits a single machine. To use PostgreSQL, point
`GROUNDSCRIBE_DATABASE_URL` at it. The schema is created and migrated on start.
Stored content and keys stay in the data directory.

Container, with a PostgreSQL service beside the application:

```sh
export POSTGRES_PASSWORD='<a password you chose>'
docker compose -f compose.yaml -f compose.postgres.yaml up -d
```

Use the same two `-f` options for every later `docker compose` command. Choose
the password before the first start; `change-me` is what is used if you set
none.

Checkout:

```sh
uv sync --extra postgres
export GROUNDSCRIBE_DATABASE_URL='postgresql+psycopg://groundscribe:<password>@localhost:5432/groundscribe'
uv run groundscribe serve
```

Data is not moved from SQLite to PostgreSQL; choose before you start writing.

## 7. Separate API and worker processes

One process is enough for most installations. To run background jobs in their
own processes, start the server without a worker and start workers separately,
all with the same settings:

```sh
uv run groundscribe serve --no-worker
uv run groundscribe worker run --worker-id worker-1
uv run groundscribe worker run --worker-id worker-2
```

Workers claim jobs from the database, so two never run the same job. A job
whose worker dies is picked up by another after its lease expires.

With SQLite every process must be on the same machine and use the same data
directory. With PostgreSQL workers can run elsewhere, provided they share
`blobs/` and `keys/`.

In Compose, a worker is a second service from the same image:

```yaml
services:
  groundscribe:
    command: ["serve", "--host", "0.0.0.0", "--port", "8000", "--no-worker"]

  worker:
    image: groundscribe
    restart: unless-stopped
    command: ["worker", "run"]
    volumes:
      - groundscribe-data:/data
    healthcheck:
      disable: true
```

## 8. Settings

All optional. In a checkout they can also go in a `.env` file at its root (see
[`.env.example`](../.env.example)); a real environment variable wins over the
file.

| Variable | Default | Meaning |
|---|---|---|
| `GROUNDSCRIBE_DATA_DIR` | `var/` in a checkout, `/data` in the container | The directory the database, stored content and keys live under. Same as `--data-dir`. |
| `GROUNDSCRIBE_DATABASE_URL` | SQLite file `groundscribe.db` in the data directory | The database, as an SQLAlchemy URL. |
| `GROUNDSCRIBE_BLOB_ROOT` | `blobs/` in the data directory | Where stored content is written. |
| `GROUNDSCRIBE_KEY_ROOT` | `keys/` in the data directory | Where encryption keys are kept. |
| `GROUNDSCRIBE_SECRETS_KEY` | read from the key root | The key for stored secrets, supplied directly. Several, comma-separated, rotate: the first encrypts, all decrypt. |
| `GROUNDSCRIBE_BLOBS_KEY` | read from the key root | The key for stored content, supplied directly. Same rotation rule. |
| `GROUNDSCRIBE_ENCRYPT_BLOBS` | unset | Set to any value to encrypt stored content at rest. Turn it on before the first write: content stored unencrypted cannot be read once it is on. |
| `GROUNDSCRIBE_TRUST_PROXY` | unset | Set to any value to believe `X-Forwarded-Proto`, `-Host` and `-For` ([section 5](#5-behind-https)). |
| `GROUNDSCRIBE_SECURE_COOKIES` | unset | Set to any value to mark cookies `Secure` even when the request does not look like HTTPS. |
| `GROUNDSCRIBE_SESSION_IDLE_DAYS` | `14` | A session unused for this many days ends. |
| `GROUNDSCRIBE_SESSION_MAX_DAYS` | `90` | A session ends this many days after sign-in, used or not. |
| `GROUNDSCRIBE_SETUP_TOKEN_HOURS` | `72` | How long a setup or password-reset link works. |
| `GROUNDSCRIBE_WEB_ROOT` | the build in the image, or `frontend/dist` in a checkout | The directory of the built web app. |
| `GROUNDSCRIBE_PROMPTS_ROOT` | the templates shipped with the application | Where prompt templates are read from. |

Read by the Compose files only:

| Variable | Default | Meaning |
|---|---|---|
| `GROUNDSCRIBE_PORT` | `8000` | The port published on the host. |
| `POSTGRES_PASSWORD` | `change-me` | The database password, with `compose.postgres.yaml`. |

No model is configured here. Each user adds their own model endpoint and key in
the application.

## 9. Troubleshooting

**The port is in use.** `serve` exits with "address already in use", or
`docker compose up` with "port is already allocated". Choose another:
`uv run groundscribe serve --port 8080`, or
`GROUNDSCRIBE_PORT=8080 docker compose up -d`.

**The data directory is not writable.** `serve` exits with "The data directory
... is not writable by this user". In a checkout, fix the directory's ownership
or choose another with `--data-dir`. The container runs as user id 10001; a
named volume is set up for it, but a host directory mounted at `/data` must be
writable by that id: `sudo chown -R 10001:10001 <directory>`.

**`/` answers 404 and `serve` says the web app has not been built.** Run
`npm --prefix frontend ci && npm --prefix frontend run build` and start `serve`
again.

**Every change is refused with "The request came from another origin".** A
proxy is rewriting `Host`. See [section 5](#5-behind-https).

**No administrator can sign in.** Use the recovery command described in
[accounts.md](accounts.md#recovery-when-no-administrator-can-sign-in). It
prints a one-time link for setting a new password:

```sh
uv run groundscribe users reset <sign-in name>                         # checkout
docker compose exec groundscribe groundscribe users reset <sign-in name>   # container
```

**Something else.** `docker compose logs`, or the terminal `serve` runs in,
shows what the application reported.
