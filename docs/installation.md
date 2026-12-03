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
git clone https://github.com/eriks-briedis/groundscribe-app.git groundscribe
cd groundscribe
docker compose up -d
```

Open <http://localhost:8000> and create the administrator account.

No settings are needed. The first start downloads the image
`ghcr.io/eriks-briedis/groundscribe-app`, which is published for amd64 and arm64 with every
release. Data is kept in the `groundscribe-data` volume. To check that it is
up, `docker compose ps` shows it as healthy, and
`curl http://localhost:8000/health` answers `{"status":"ok",...}`.

```sh
docker compose logs -f     # what it is doing
docker compose stop        # stop it; the data stays
docker compose up -d       # start it again
docker compose down        # remove the container; the data stays
```

`docker compose down --volumes` also deletes the data volume, and with it every
account, project and key. Use it only to start again from nothing.

By default the application is reachable from the same machine only. To use
another port, set `GROUNDSCRIBE_PORT`, in the environment as below or in a
`.env` file beside `compose.yaml` (Compose reads `GROUNDSCRIBE_PORT`,
`GROUNDSCRIBE_BIND`, `GROUNDSCRIBE_VERSION` and `POSTGRES_PASSWORD` from that file, and passes no other
setting into the container):

```sh
GROUNDSCRIBE_PORT=8080 docker compose up -d
```

To reach it from other devices, read [section 5](#5-from-other-devices-local-network-and-tailscale).

### A fixed version

`docker compose up -d` runs the latest release. To stay on one release until
you choose to move, name it:

```sh
GROUNDSCRIBE_VERSION=0.1.0 docker compose up -d
```

Put `GROUNDSCRIBE_VERSION=0.1.0` in the `.env` file beside `compose.yaml` to
keep it for every later command. The [changelog](../CHANGELOG.md) lists the
releases.

### Building the image yourself

To run the code of the checkout instead of a release (a branch, or a change of
your own), add `compose.build.yaml`:

```sh
docker compose -f compose.yaml -f compose.build.yaml up -d --build
```

The build takes a few minutes. The image gets the name `compose.yaml` uses, so
the other commands on this page work unchanged. Without the two `-f` options
and `--build`, Compose goes back to the published image the next time it pulls.

## 2. Without Docker

Requirements: [uv](https://docs.astral.sh/uv/) (which fetches Python 3.12 if
the machine has none) and Node 22 or newer.

```sh
git clone https://github.com/eriks-briedis/groundscribe-app.git groundscribe
cd groundscribe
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
| `--data-dir` | `var/` in the checkout | Where everything is stored. Installed as a package rather than run from a checkout, the default is `~/.local/share/groundscribe`. |
| `--no-worker` | off | Run no background jobs in this process (see [section 8](#8-separate-api-and-worker-processes)). |

If the web app has not been built, `serve` says so and serves the API only.

**Every command takes `--data-dir`.** `serve`, `users list`, `users reset`,
`db upgrade`, `worker run` and `storage prune` all accept it, and all fall back
to the `GROUNDSCRIBE_DATA_DIR` environment variable and then to the default. If
you start the server with `--data-dir`, give the same directory to the others:
`uv run groundscribe users list --data-dir <directory>`. A command that only
reads or changes existing data never creates a database: pointed at a directory
without one, it says so and stops.

## 3. Where data lives, backup and restore

Everything is under the data directory: `/data` in the container (the
`groundscribe-data` volume), `var/` in a checkout, and
`~/.local/share/groundscribe` when the package is installed on its own (for
example with `uv tool install` or `pip install`) and no directory is given.

| Path | Contents |
|---|---|
| `groundscribe.db` (and `-wal`, `-shm` beside it) | The database: accounts, projects, their sources and articles, version history, jobs. |
| `blobs/` | Stored content: the text of every version of every article, the original of every uploaded source, and the records of model calls (each request, with anything shaped like a credential removed, and its reply). |
| `keys/` | Encryption keys, generated on the first start. |

**Back up all three together, with the application stopped.** The database
refers to the blobs, and the keys decrypt what is in both. Copying while it runs
can capture a database and blobs that do not match.

**Without the keys**, stored content is unreadable if
`GROUNDSCRIBE_ENCRYPT_BLOBS` is on. The keys also protect the model API keys
that users save: without the secrets key those cannot be read, and each user
would have to enter theirs again. Nothing can recover a lost key.

**The keys are next to the data by default**, so that nothing has to be
configured. A copy of the whole data directory therefore carries the keys that
decrypt it: keep such a backup as safe as the installation itself. To make a
backup of the data unreadable on its own, keep the keys somewhere else, with
`GROUNDSCRIBE_KEY_ROOT` or by supplying them as `GROUNDSCRIBE_SECRETS_KEY` and
`GROUNDSCRIBE_BLOBS_KEY`, and back them up separately.

**Key format.** A key is 32 random bytes in URL-safe base64, 44 characters
ending in `=` (a [Fernet](https://cryptography.io/en/latest/fernet/) key). The
application generates `keys/secrets.key` and, when blob encryption is on,
`keys/blobs.key`. To make one by hand:

```sh
python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'
```

A key file holds one key per line and must be readable only by the user the
application runs as (`chmod 600`). To rotate, put the new key on the first
line and keep the old one below it: the first key encrypts, all of them
decrypt.

Container:

```sh
# Back up to groundscribe-backup.tar.gz in the current directory
docker compose stop
docker compose run --rm --user root --entrypoint sh -v "$PWD:/backup" groundscribe -c \
  'umask 077 && tar czf /backup/groundscribe-backup.tar.gz -C /data . && chown "$0" /backup/groundscribe-backup.tar.gz' \
  "$(id -u):$(id -g)"
docker compose start
```

The archive is yours and readable only by you. It contains the keys, so keep it
as safe as the installation.

To restore, bring the application down and start from an empty volume.
**`--volumes` deletes the data that is there now**, so use it only when you mean
to replace it:

```sh
docker compose down --volumes
docker compose run --rm --user root --entrypoint tar -v "$PWD:/backup" groundscribe \
  xzf /backup/groundscribe-backup.tar.gz -C /data
docker compose up -d
```

Checkout: stop `serve`, then copy the data directory (`var/` by default, or
the one given to `--data-dir`). To restore, stop `serve`, delete the directory
and put the copy back, so that no database file of the newer state is left
beside it.

With PostgreSQL the database is not in the data directory: back it up with
`pg_dump` at the same time as `blobs/` and `keys/`.

### Reclaiming space

Stored content is kept by its hash and may be shared between versions, so
deleting a project or replacing an autosave leaves its bytes in `blobs/`.
Nothing removes them automatically. To see how many files nothing refers to
any more, and then delete them:

```sh
uv run groundscribe storage prune           # reports only
uv run groundscribe storage prune --apply   # deletes them
```

In the container: `docker compose exec groundscribe groundscribe storage prune`.
It can run while the application is running: files written or used in the last
hour are always kept. Back up first; a deleted file cannot be brought back.

## 4. Upgrading

Back up first. Migrations run on every start, so an upgrade is: get the new
version, start it. Your data is kept.

Container:

```sh
git pull                  # the Compose files
docker compose pull       # the image
docker compose up -d
```

With `GROUNDSCRIBE_VERSION` set, change it to the new release first. If you
build the image yourself, the upgrade is `git pull`, then the `up -d --build`
command of [section 1](#building-the-image-yourself).

Checkout:

```sh
git pull
uv sync
npm --prefix frontend ci && npm --prefix frontend run build
uv run groundscribe serve
```

There is no automatic downgrade. To go back to an older version, restore the
backup taken before the upgrade.

**Version with several articles per project (migration 0014).** This upgrade changes the
shape of the data: until now a project *was* its article, and now a project holds its
sources and any number of articles. The first start after the upgrade gives each
project exactly one article, which takes over everything the project held of it
(every version, claim, comment, edit, review, the line for the editor and the title)
and keeps the project's title as the project's name (a project the writer named stays
named as they chose; one named for its document is named for its first article from now
on); the article takes the project's id, and no row or id is lost. The sources stay with the
project. **Back up first** (section 3). The migration runs in one transaction on SQLite and on
PostgreSQL, so a start that fails (a row that points at nothing is refused, for one) changes
nothing, and the next start tries again; but a copy taken before is the only way back to a
version that does not know articles. Going back by hand with Alembic, from the repository root
(`uv run alembic downgrade 0013_review_rounds`), is possible only while every project has at
most one article, and refuses, naming the projects and how many articles each has, otherwise;
a project with no article goes back as a project with no document, which the older version
does not list.

## 5. From other devices: local network and Tailscale

By default GroundScribe listens only on the machine it runs on. To open it from
a phone, a tablet or another computer, make it listen on every interface:

```sh
# Docker Compose
GROUNDSCRIBE_BIND=0.0.0.0 docker compose up -d

# Without Docker
uv run groundscribe serve --host 0.0.0.0
```

Then open it by the server's address and port 8000:

| Network | Address to open |
|---|---|
| Local network | `http://<the server's IP address>:8000`, or `http://<hostname>.local:8000` where the network resolves such names |
| Tailscale | `http://<tailscale IP>:8000`, or `http://<machine>.<tailnet>.ts.net:8000` with MagicDNS |

Nothing else needs to be configured: sign-in and saving work under any of these
addresses, and each browser keeps its own session.

Things to know before you do this:

- **This is plain HTTP.** On a local network, anyone on that network who can
  watch traffic can read passwords and articles. Tailscale encrypts traffic
  between devices, so the same address over a tailnet is not exposed that way.
  For a network you do not fully trust, put GroundScribe behind HTTPS (next
  section). With Tailscale, `tailscale serve` can do that for you: it gives the
  machine an `https://<machine>.<tailnet>.ts.net` address and forwards to port
  8000; set `GROUNDSCRIBE_TRUST_PROXY=1` and `GROUNDSCRIBE_SECURE_COOKIES=1`
  when you use it.
- **Every device that can reach the port can reach the sign-in page.** Accounts
  are the protection: use long passwords, and create the administrator account
  before opening the port.
- **Copy buttons need HTTPS.** Browsers allow programmatic copying only on
  `https://` or `localhost`. Over plain HTTP the app selects the text and asks
  you to press the copy shortcut.
- **Firewalls.** The server's firewall must allow the port. To allow it only
  over Tailscale, listen on the Tailscale address instead of every interface:
  `--host <tailscale IP>` or `GROUNDSCRIBE_BIND=<tailscale IP>`.
- **Sign-in throttling by address** is coarse in Docker without a reverse
  proxy: every visitor appears to come from the same address. See
  [accounts](accounts.md).

## 6. Behind HTTPS

Use HTTPS for anything but local use. Put a reverse proxy in front that
terminates HTTPS and forwards to GroundScribe, and tell GroundScribe about it
with one of two settings:

- `GROUNDSCRIBE_TRUST_PROXY=1` when the proxy sets `X-Forwarded-Proto`,
  `X-Forwarded-Host` and `X-Forwarded-For` (most do). GroundScribe then knows
  the request was HTTPS, which address the browser used, and which client is
  signing in.
- `GROUNDSCRIBE_SECURE_COOKIES=1` when the proxy passes the browser's `Host`
  header through unchanged but does not set those headers. It says the site is
  reached over HTTPS only.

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
certificate and sets the forwarded headers itself. Use it with
`GROUNDSCRIBE_TRUST_PROXY=1`:

```
write.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

The same with nginx, which sets no forwarded headers unless told to. Also with
`GROUNDSCRIBE_TRUST_PROXY=1`:

```nginx
server {
    listen 443 ssl;
    server_name write.example.com;
    ssl_certificate     /etc/ssl/write.example.com/fullchain.pem;
    ssl_certificate_key /etc/ssl/write.example.com/privkey.pem;

    # A little above the application's own 3 MB limit on a request.
    client_max_body_size 4m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        # Set, not appended: whatever the client sent in these is discarded.
        proxy_set_header Host              $host;
        proxy_set_header X-Forwarded-Host  $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For   $remote_addr;
    }

    # Job progress is a stream: pass it on as it arrives, and keep it open.
    location ~ ^/api/jobs/[^/]+/events$ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Forwarded-Host  $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_buffering off;
        proxy_read_timeout 1h;
    }
}

server {
    listen 80;
    server_name write.example.com;
    return 301 https://$host$request_uri;
}
```

If the site is served on a port other than 443, use `$http_host` in place of
`$host` in both `Host` lines, so the port is passed on too.

A coding assistant that adds sources over [MCP](mcp.md) calls `/mcp` and
`/mcp/uploads` at the root of the site, with its key in an `Authorization`
header, which the proxy must pass on. A call can be up to 16 MB and an upload up
to 25 MB (and so can a file added in the web app), more than the
`client_max_body_size` above, so give them a limit of their own:

```nginx
    location ~ ^/(mcp|api/projects/[^/]+/sources)(/|$) {
        client_max_body_size 26m;
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host              $host;
        proxy_set_header X-Forwarded-Host  $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For   $remote_addr;
    }
```

With a proxy that cannot set those headers, pass `Host` through unchanged and
set `GROUNDSCRIBE_SECURE_COOKIES=1` instead. That setting says the site is
reached over HTTPS only: cookies are marked `Secure` and a request is accepted
only from the `https://` origin of the host it was sent to. The application
then cannot tell clients apart by address (every request comes from the
proxy), so prefer `GROUNDSCRIBE_TRUST_PROXY` where you can.

Three things to check with any proxy:

- Job progress is streamed from `/api/jobs/<id>/events`. Turn response
  buffering off for that path (nginx: `proxy_buffering off;`).
- The application compares the browser's `Origin` with the scheme, host and
  port it believes it was reached at. If the proxy rewrites `Host`, or
  terminates HTTPS without saying so in `X-Forwarded-Proto`, every change is
  refused with "The request came from another origin".
- Sign-in is also paused per client address
  ([accounts.md](accounts.md#too-many-failed-sign-ins)). The address is only
  the client's when the proxy passes it in `X-Forwarded-For` and
  `GROUNDSCRIBE_TRUST_PROXY` is set.

**The per-address pause is weak in two arrangements.** Published straight from
Docker with no proxy, every client reaches the container through Docker's
bridge network and appears as the bridge's gateway address, so all clients
share one count: twenty failures from anyone pause sign-in for everyone for
fifteen minutes. And over IPv6 a single client usually controls a whole /64 of
addresses and can use a new one for each attempt, so the per-address limit
does not bound it. The per-name pause works in both cases. Put a reverse proxy
in front for anything reachable from an untrusted network, and rate-limit
`/api/auth/sign-in` there if you need a stricter bound.

[accounts.md](accounts.md#running-behind-a-reverse-proxy) explains what the two
settings change.

## 7. PostgreSQL

SQLite is the default and suits a single machine. To use PostgreSQL, point
`GROUNDSCRIBE_DATABASE_URL` at it. The schema is created and migrated on start.
Stored content and keys stay in the data directory.

Container, with a PostgreSQL service beside the application:

```sh
export POSTGRES_PASSWORD='<a password you chose>'
docker compose -f compose.yaml -f compose.postgres.yaml up -d
```

Use the same two `-f` options for every later `docker compose` command. The
password must be set before the first start: there is no default, and Compose
refuses to start without it. It may contain any character. If you keep it in a
`.env` file beside `compose.yaml` instead of exporting it, put it in single
quotes when it contains `$`, `#` or a quote.

Checkout:

```sh
uv sync --extra postgres
export GROUNDSCRIBE_DATABASE_URL='postgresql+psycopg://groundscribe@localhost:5432/groundscribe'
export GROUNDSCRIBE_DATABASE_PASSWORD='<password>'
uv run groundscribe serve
```

The password is given on its own so that it needs no escaping. It can also be
written into the URL (`...://groundscribe:<password>@localhost...`), but there
every character other than letters, digits, `-`, `.`, `_` and `~` must be
percent-encoded (`@` as `%40`, `/` as `%2F`, `:` as `%3A`, `#` as `%23`), or
the URL means something else.

`worker run`, `users list`, `users reset` and `storage prune` use the same
settings and the same database, and only need `GROUNDSCRIBE_DATA_DIR` for the
blobs and keys. If the database has no tables yet they say so and name the
database (without its credentials); `serve` or `groundscribe db upgrade` makes
them.

PostgreSQL's own error messages quote the row that was refused. GroundScribe
cuts them down to the constraint that was broken before they reach a log, a job
or a response, so the values people wrote are not in the log. PostgreSQL's
own server log is separate and still has those `DETAIL` lines: keep it as
private as the database.

Data is not moved from SQLite to PostgreSQL; choose before you start writing.

## 8. Separate API and worker processes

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

In Compose, a worker is a second service from the same image, in
`compose.override.yaml`. It needs the same data volume and the same settings
as the application. With the default SQLite database that is the volume alone:

```yaml
services:
  groundscribe:
    command: ["serve", "--host", "0.0.0.0", "--port", "8000", "--no-worker"]

  worker:
    image: ghcr.io/eriks-briedis/groundscribe-app:${GROUNDSCRIBE_VERSION:-latest}
    restart: unless-stopped
    command: ["worker", "run"]
    volumes:
      - groundscribe-data:/data
    healthcheck:
      disable: true
```

With `compose.postgres.yaml`, give the worker the database settings too, and
start it after the database:

```yaml
  worker:
    image: ghcr.io/eriks-briedis/groundscribe-app:${GROUNDSCRIBE_VERSION:-latest}
    restart: unless-stopped
    command: ["worker", "run"]
    environment:
      GROUNDSCRIBE_DATABASE_URL: "postgresql+psycopg://groundscribe@postgres:5432/groundscribe"
      GROUNDSCRIBE_DATABASE_PASSWORD: "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"
    depends_on:
      postgres:
        condition: service_healthy
    volumes:
      - groundscribe-data:/data
    healthcheck:
      disable: true
```

Any other setting you gave the application (`GROUNDSCRIBE_ENCRYPT_BLOBS`, keys
supplied through the environment) belongs on the worker as well.

## 9. Settings

All optional. In a checkout they can also go in a `.env` file at its root (see
[`.env.example`](../.env.example)); a real environment variable wins over the
file.

| Variable | Default | Meaning |
|---|---|---|
| `GROUNDSCRIBE_DATA_DIR` | `var/` in a checkout, `/data` in the container, `~/.local/share/groundscribe` for an installed package | The directory the database, stored content and keys live under. Same as `--data-dir`. |
| `GROUNDSCRIBE_DATABASE_URL` | SQLite file `groundscribe.db` in the data directory | The database, as an SQLAlchemy URL. |
| `GROUNDSCRIBE_DATABASE_PASSWORD` | unset | The database password, given apart from the URL so that it needs no escaping ([section 7](#7-postgresql)). Ignored for SQLite. |
| `GROUNDSCRIBE_BLOB_ROOT` | `blobs/` in the data directory | Where stored content is written. |
| `GROUNDSCRIBE_KEY_ROOT` | `keys/` in the data directory | Where encryption keys are kept. |
| `GROUNDSCRIBE_SECRETS_KEY` | read from the key root | The key for stored secrets, supplied directly, in the format described in [section 3](#3-where-data-lives-backup-and-restore). Several, comma-separated, rotate: the first encrypts, all decrypt. |
| `GROUNDSCRIBE_BLOBS_KEY` | read from the key root | The key for stored content, supplied directly. Same rotation rule. |
| `GROUNDSCRIBE_ENCRYPT_BLOBS` | unset | Set to any value to encrypt stored content at rest. Turn it on before the first write: content stored unencrypted cannot be read once it is on. |
| `GROUNDSCRIBE_TRUST_PROXY` | unset | Set to any value to believe `X-Forwarded-Proto`, `-Host` and `-For` ([section 6](#6-behind-https)). |
| `GROUNDSCRIBE_SECURE_COOKIES` | unset | Set to any value when the site is reached over HTTPS only but the proxy cannot say so: cookies are marked `Secure`, and requests are accepted only from the `https://` origin. |
| `GROUNDSCRIBE_SESSION_IDLE_DAYS` | `14` | A session unused for this many days ends. |
| `GROUNDSCRIBE_SESSION_MAX_DAYS` | `90` | A session ends this many days after sign-in, used or not. |
| `GROUNDSCRIBE_SETUP_TOKEN_HOURS` | `72` | How long a setup or password-reset link works. |
| `GROUNDSCRIBE_WEB_ROOT` | the build in the image, or `frontend/dist` in a checkout | The directory of the built web app. |
| `GROUNDSCRIBE_PROMPTS_ROOT` | the templates shipped with the application | Where prompt templates are read from. |
| `GROUNDSCRIBE_MODEL_ENDPOINTS` | `any` | Where a model connection may point. `any` allows every address, local and private ones included, because a model on the same machine or network is common. `public` refuses an address that is loopback, private, link-local, unique-local or otherwise not on the public internet, after resolving its host name. See [models.md](models.md#where-an-endpoint-may-be). |
| `GROUNDSCRIBE_WORKER_JOBS` | `4` | How many background jobs one worker runs at once, in the server's own worker and in each `groundscribe worker run`. A check spends most of its time waiting on a model, so one long check does not hold up another writer's sources and checks. A whole number of at least 1; `1` runs jobs one at a time. |

Read by the Compose files only:

| Variable | Default | Meaning |
|---|---|---|
| `GROUNDSCRIBE_PORT` | `8000` | The port published on the host. |
| `GROUNDSCRIBE_VERSION` | `latest` | The release of the image to run, such as `0.1.0` ([section 1](#a-fixed-version)). |
| `GROUNDSCRIBE_BIND` | `127.0.0.1` | The host address the port is published on. `0.0.0.0` opens it to other devices ([section 5](#5-from-other-devices-local-network-and-tailscale)). |
| `POSTGRES_PASSWORD` | none; required | The database password, with `compose.postgres.yaml`. |

No model is configured here. Each user adds their own connection in the
application, under Settings, Model connection ([guide](guide.md#3-the-model-connection)).

## 10. Troubleshooting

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
proxy is rewriting `Host`, or terminates HTTPS without the application being
told. See [section 6](#6-behind-https).

**No administrator can sign in.** Use the recovery command described in
[accounts.md](accounts.md#recovery-when-no-administrator-can-sign-in). It
prints a one-time link for setting a new password:

```sh
uv run groundscribe users reset <sign-in name>                         # checkout
docker compose exec groundscribe groundscribe users reset <sign-in name>   # container
```

If you started the server with `--data-dir`, add the same `--data-dir
<directory>` to the checkout command (see [section 2](#2-without-docker)).

**The model is on the same computer, and the connection cannot reach it.** In
Docker, `localhost` is the container itself. Enter the computer's address on
your network instead, for example `http://192.168.1.20:11434`, and make sure the
model server listens on that address and not only on `localhost`. Without Docker,
`localhost` is right.

**Something else.** `docker compose logs`, or the terminal `serve` runs in,
shows what the application reported.
