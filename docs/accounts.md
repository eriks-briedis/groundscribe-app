# Accounts, sessions and recovery

GroundScribe is used by signing in. This page explains how accounts work, what
an administrator can and cannot do, how to get back in when a password is lost,
and what protects sign-in.

## Roles

There are two roles.

- A **user** writes. Everything they create is theirs alone.
- An **administrator** is a user who can also manage accounts: create them,
  disable and enable them, and issue password-reset links. They do it in
  Settings, under **Accounts**, which other users do not see.

**An administrator cannot read other people's work.** The role grants account
management and nothing else. There is no screen, route or export through which
an administrator can open what another user has written or stored. The account list shows a name, a sign-in name, a role, a status
and a creation date, and that is all.

## First run

A new installation has no accounts and no default password. The first person to
open it is asked to create the administrator: a name, a sign-in name and a
password. They are signed in straight away.

As soon as one account exists, first-run setup is closed for good. It does not
reopen if that account is later disabled.

Set the application up before you make it reachable by other people: until the
administrator exists, anyone who can open the page can become it.

## Sign-in names and passwords

A **sign-in name** is 3 to 32 characters: letters, digits, dot, hyphen and
underscore. Capital letters are accepted and ignored, so `Writer` and `writer`
are the same name.

A **password** must be at least 12 characters and at most 256, and must not be
the same as the sign-in name. There are no other rules: no required digits or
symbols. A long phrase is a good password.

## Creating accounts

There is no public registration, and the server sends no email.

1. An administrator creates the account: a name, a sign-in name and a role.
2. The application shows a **setup link** once. The administrator passes it to
   the person by whatever means they trust.
3. The person opens the link, chooses a password, and is signed in.

Until the link is used the account is **pending**: it exists but nobody can
sign in to it.

A setup link works once and expires after 72 hours. If it is lost or expires,
the administrator issues a new one with *Reset*; any earlier link for that
account stops working at that moment.

## Changing your password

Signed in, you can change your password by giving the current one and a new
one. Every other browser signed in to your account is signed out. The browser
you made the change in stays signed in.

A wrong current password counts as a failed sign-in for your account, and is
paused in the same way after five of them
([below](#too-many-failed-sign-ins)). Otherwise a browser left signed in
would let someone guess the password without limit.

## Sessions

Signing in starts a session for that browser. You can see your sessions, each
with the browser and system it was started from, end any one of them, or end
all except the current one.

A session ends when any of these happens:

| What happens | Which sessions end |
|---|---|
| You sign out | That one, immediately |
| You do not use it for 14 days | That one |
| 90 days pass since you signed in | That one, however much it was used |
| You change your password | All your others |
| A reset link for your account is used | All of them |
| An administrator issues a reset link for your account | All of them |
| An administrator disables your account | All of them, immediately |

A session that has ended is refused on its very next request. Nothing is cached.

## Access keys

A program that acts for you, such as a coding assistant that adds sources to a
project (see [mcp.md](mcp.md)), signs in with an **access key** instead of a
session. You make keys in Settings, under **Access keys**: a name, and a key
that starts `gsk_` and is shown **once**. The server keeps only its hash, so a
lost key is revoked and made again.

A key is not a session, and differs from one in what it may do and how long it
lasts:

| | Session | Access key |
|---|---|---|
| Opens | The web app and the API | `/mcp` only |
| Sent as | A cookie | `Authorization: Bearer gsk_…` |
| Ends | When used up, signed out or ended by an administrator | Only when you revoke it, or when your account is disabled |
| Password change | Every other session ends | **Nothing ends**: revoke a key yourself if the password was changed because of a leak |
| Account disabled | Ends | Refused (and works again when the account is enabled) |
| Reset link used | Ends | Not ended; a reset link is for a forgotten password |

You can have ten keys. The list shows each key's name,
its first characters and when it was last used (to within a minute), and
revoking one takes effect on its very next use. An administrator sees nobody's
keys: like everything else a user owns, they belong to their owner.

## Too many failed sign-ins

After 5 failed attempts for one sign-in name within 15 minutes, sign-in for
that name is paused for 15 minutes. It opens again by itself; nobody has to
unlock it. Trying again during the pause does not make it longer.

The count is kept against a keyed digest of the name as typed, never the name:
people type their password into the wrong field.

Failures are also counted per network address: 20 within 15 minutes pause all
sign-in from that address for 15 minutes.

Signing in successfully clears the count for your own name. It does not lift a
pause on somebody else's.

An attempt is counted before its password is checked, so sending many guesses
at the same moment gains nothing: no more than five are ever checked.

A failed sign-in always gets the same answer, whether the name does not exist,
the password is wrong, the account is pending or the account is disabled. The
one exception: a disabled account that gives its correct password is told that
it is disabled.

Because the pause is by name, someone who knows your sign-in name can keep it
paused by guessing wrongly on purpose. This is the usual trade-off of a lockout
and is the reason the pause is short.

**Where the per-address pause is weak.** The address counted is the one the
application sees. Run from Docker with the port published directly and no
reverse proxy, every client arrives from the address of Docker's bridge
network, so all of them share one count: twenty failures by anyone pause
sign-in for everyone. Over IPv6, one client usually has a whole /64 of
addresses to choose from and can use a fresh one for each attempt, so the
per-address limit does not bound it. The per-name pause holds in both cases.
For an installation reachable from an untrusted network, use a reverse proxy
that passes the client's address on (see below) and, if you need more, rate
limiting there.

## Disabling and enabling

Disabling an account signs it out everywhere at once and stops it signing in.
**Nothing is deleted.** Everything the person has written stays exactly as it
was, and is theirs again when the account is enabled. Their password is
unchanged.

A setup or reset link that was waiting to be used stops working for good when
its account is disabled. Enabling the account does not bring it back; issue a
new one with *Reset*.

Two things cannot be done:

- an administrator cannot disable their own account;
- the last administrator who can sign in cannot be disabled.

Both exist so that an installation always has someone who can manage it. They
hold when two administrators act at the same moment: of two who disable each
other, one is refused.

## Resetting a password

*Reset* gives the administrator a one-time link for the account, exactly like a
setup link, and signs the account out everywhere. The old password keeps
working until the link is used, so a reset issued by mistake locks nobody out.
Using the link sets the new password and signs out any session started in the
meantime.

A disabled account has to be enabled before it can be reset.

An administrator cannot reset their own account: it would sign them out of the
session they are working in. They change their password in Settings instead,
or, if they have forgotten it, another administrator resets it or the command
below does.

## Recovery when no administrator can sign in

If the only administrator has lost their password, use the command line on the
server. Shell access to the server is the proof of authority.

```sh
uv run groundscribe users list          # sign-in name, role and status of every account
uv run groundscribe users reset admin   # prints /setup/<token>
```

With Docker, run the same commands inside the container:

```sh
docker compose exec groundscribe groundscribe users list
docker compose exec groundscribe groundscribe users reset admin
```

`users reset` prints the path of a one-time link. Add it to the application's
address (for example `https://write.example.com/setup/<token>`), open it, and
choose a new password. The link works once, expires after 72 hours, and ends
the account's existing sessions. The old password keeps working until the link
is used.

**Point the command at the same data.** The commands read the database the
application uses. They find it through `--data-dir`, then the
`GROUNDSCRIBE_DATA_DIR` environment variable, then the default directory
(`var/` in a checkout). If you started the server with `--data-dir`, give the
command the same directory:

```sh
uv run groundscribe users reset admin --data-dir /path/to/data
```

Pointed at a directory with no GroundScribe database, the command says so and
changes nothing. Settings that the application gets from its environment, such
as `GROUNDSCRIBE_SESSION_MAX_DAYS` or a database URL, must be the same too.

## How sign-in is protected

- **Passwords** are stored only as argon2id hashes, made with the
  [argon2-cffi](https://argon2-cffi.readthedocs.io/) library's recommended
  parameters. If those parameters are raised in a later release, a hash is
  upgraded the next time its owner signs in.
- **Session, link and access key tokens** are 256 random bits from the
  operating system. The database stores only their SHA-256 hashes, so a copy of
  the database signs nobody in.
- **The session cookie** (`groundscribe_session`) is `HttpOnly`, so scripts on
  the page cannot read it, and `SameSite=Lax`. It is marked `Secure` whenever
  the application is reached over HTTPS.
- **Cross-site request forgery.** Every request that changes something must
  repeat the value of a second cookie (`groundscribe_csrf`) in an
  `X-CSRF-Token` header, which another site cannot do. When the browser states
  the page a request came from (`Origin`), it must be the application's own
  address: the same scheme (`https`), host and port. Both checks also apply to
  sign-in and first-run setup.
- **An access key** is read only from the `Authorization` header and opens only
  `/mcp`. It is never in a URL, in a response other than the one that made it, in
  a log or in the access log, which records no header. A key of a disabled
  account is refused on its next request.
- **Guessing** is slowed by the pauses described above, at sign-in and when
  changing a password. An unknown sign-in name takes as long to refuse as a
  wrong password.
- **A job's progress stream** is one long response. It is closed within a few
  seconds of its session being ended, expiring, or its account being disabled.
- **Logs** record sign-ins, failures, pauses, ended sessions and account
  changes, with the account they concern. They never contain a password, a
  token or a hash, and a failed sign-in does not log the name that was typed.
  The token in a setup link is removed from the server's request log.

## Running behind a reverse proxy

Serve GroundScribe over HTTPS for anything but local use. When a reverse proxy
terminates HTTPS in front of it:

- set `GROUNDSCRIBE_TRUST_PROXY=1`, and have the proxy set `X-Forwarded-Proto`,
  `X-Forwarded-Host` and `X-Forwarded-For`. The application then knows the
  request was HTTPS (and marks cookies `Secure`), which scheme and address the
  browser used (for the `Origin` check), and which client is signing in (for
  the per-address pause);
- or have the proxy pass the browser's `Host` header through unchanged and set
  `GROUNDSCRIBE_SECURE_COOKIES=1`, which says the site is reached over HTTPS
  only. Every client then shares the proxy's address for the per-address pause.

[installation.md](installation.md#6-behind-https) has working Caddy and nginx
configurations.

Do not set `GROUNDSCRIBE_TRUST_PROXY` when the application is reachable
directly: those headers can be written by anyone, and are believed only because
the proxy is known to overwrite them. With several proxies in a chain, the
application believes the last one.

If a proxy rewrites `Host`, or terminates HTTPS, and the application is not
told the original, every request that changes something is refused with "The
request came from another origin".

Proxy logs record request paths. Leave `/setup/` paths out of them if you can:
a setup link's token is in its path.

## Settings

All optional.

| Variable | Default | Meaning |
|---|---|---|
| `GROUNDSCRIBE_SESSION_IDLE_DAYS` | `14` | A session unused for this many days ends. |
| `GROUNDSCRIBE_SESSION_MAX_DAYS` | `90` | A session ends this many days after sign-in, used or not. |
| `GROUNDSCRIBE_SETUP_TOKEN_HOURS` | `72` | How long a setup or reset link works. |
| `GROUNDSCRIBE_TRUST_PROXY` | unset | Set to any value to believe `X-Forwarded-Proto`, `-Host` and `-For`. |
| `GROUNDSCRIBE_SECURE_COOKIES` | unset | Set to any value when the site is reached over HTTPS only but the proxy cannot say so: cookies are marked `Secure`, and requests are accepted only from the `https://` origin. |

The three lifetimes must be whole numbers of at least 1; the application
refuses to start otherwise.
