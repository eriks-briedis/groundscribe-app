# Security policy

GroundScribe keeps passwords, session cookies, access keys and the API keys of
model endpoints, and it reads files that people upload. A flaw in any of these
is a security matter and is handled privately until a fix is out.

## Reporting a vulnerability

Report it privately through GitHub: open the repository's **Security** tab and
choose **Report a vulnerability**. Please do not open a public issue or a pull
request for it.

Say what you can of the following:

- the version or commit, and how the server is run (container, `serve` from
  source, SQLite or PostgreSQL, behind a proxy or not);
- what an attacker can do and what they need for it (no account, a writer's
  account, an administrator's account, an access key);
- the steps to reproduce it, with a request or a file where one is involved.

Leave real secrets and other people's data out of the report. A placeholder
such as `sk-test-1234` shows the problem as well.

You should hear back within a week. Once a fix is released the advisory is
published, and it names you if you want it to.

## Supported versions

Fixes go to the latest release and to `main`. Earlier releases are not patched:
upgrade to get a fix ([Installation](docs/installation.md) says how).

## What counts

In scope, for example:

- reading or changing another user's projects, articles, sources, comments,
  model calls or connection, with or without an account;
- signing in, keeping a session or using an access key in a way the
  [account rules](docs/accounts.md) do not allow;
- an API key of a model endpoint appearing in a response, a log, an event or a
  stored record ([Model calls](docs/traces.md) says what is removed before
  anything is kept);
- a file, a pasted text or a model's answer that makes the server run code,
  read files outside its data directory, or make requests it should not;
- script injection in the web app.

Not a vulnerability in GroundScribe:

- what an administrator of the server, or anyone with access to its data
  directory or database, can read. They run the server. [Installation](docs/installation.md)
  covers encryption of stored content and of the keys;
- what a model endpoint does with the text it is sent. A writer chooses the
  endpoint, and [the guide](docs/guide.md) says what each action sends;
- a model's answer being wrong. Checking claims against sources is what the
  application is for, and a report of a wrong result is an ordinary issue;
- missing rate limits or hardening on a server exposed to the internet without
  the proxy and HTTPS set-up that [Installation](docs/installation.md)
  describes.

## For people who run a server

Keep the server behind HTTPS, keep the data directory and its backups private,
and upgrade when a release notes a security fix. [Accounts](docs/accounts.md)
covers sessions, lockout and recovery; [Adding sources from a coding assistant](docs/mcp.md#security)
covers access keys.
