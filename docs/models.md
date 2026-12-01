# Model connections

> **Status.** Each user saves, tests and removes their own connection under
> Settings, Model connection. Claim checking (see [claims.md](claims.md)),
> drafting (see [drafting.md](drafting.md)), requested edits and revisions of
> the whole article (see [comments.md](comments.md)) and the editorial review
> (see [review.md](review.md)) use the saved connection; without one, each is
> refused with 409 and `field: "connection"` ([api.md](api.md#errors)). This
> page also describes the model layer: the clients, the connection test and the
> rules they follow.

GroundScribe has no model of its own. Drafting, requested edits, revisions,
editorial review and claim checking go to an endpoint you configure, with a key
you supply. Writing, saving, version history and export never need one.

This page describes what to enter for each API type, what the connection test
checks, and how the model layer is built.

## What is sent, and when

An AI action sends the text it works on (the selected text and its context, or
the whole article), the relevant source passages where it uses sources, and what
you wrote for it to the endpoint of the connection. Nothing is sent while you
write, save or export.

- **One endpoint, no fallback.** A call goes to the configured endpoint or it
  fails and shows the error. GroundScribe never switches to another provider,
  model or address.
- **Nothing from the environment.** The address, key and model come from the
  connection only. Environment variables are not read: no key or base URL
  variables, and no proxy or certificate variables either. The one setting
  that applies is the installation's, on where an address may be
  ([below](#where-an-endpoint-may-be)).
- **No redirects.** A redirect would send your text and key to an address you
  did not enter. A redirecting endpoint is reported as an error that names the
  target, so you can enter that address if it is the right one.
- **Only the documented API.** Each client sends the provider's public request
  format with the key in the documented header, and nothing else.
- **What was sent can be read.** Every request to a model is kept with the
  answer it got and what it cost, and shown under Model calls, for the project
  and in Settings. The key is never in what is kept. See
  [traces.md](traces.md).

## API types

| API type | Speaks | Base URL to enter | Key sent as |
|---|---|---|---|
| `openai_compatible` | Chat Completions | `https://api.example.com/v1` | `Authorization: Bearer <key>` |
| `anthropic` | Anthropic Messages API | `https://api.example.com` | `x-api-key: <key>` |
| `ollama` | Ollama native API | `http://localhost:11434` | `Authorization: Bearer <key>` |

For every type:

- The base URL must start with `http://` or `https://` and name a host. A
  trailing slash makes no difference.
- It must not contain a user name, a password, a query string or a fragment.
  Enter a key in the key field, never in the URL.
- The key is optional. Without one, no key header is sent.
- The model identifier is typed by hand, exactly as the endpoint names it. If
  the endpoint offers a model list, the connection test shows whether the
  identifier is in it.

### OpenAI-compatible

Enter the base URL **including the version segment**, as the provider
documents it: `https://api.example.com/v1`. GroundScribe appends
`/chat/completions` (and `/models` for the model list) and guesses nothing. A
base URL without the version segment is called as entered and answers "not
found". Do not enter the full `/chat/completions` address.

"OpenAI-compatible" covers many servers that differ in details. The client
adapts to two of them and reports each adaptation in the test result:

- **`max_completion_tokens` not accepted.** Older servers only know
  `max_tokens`. When an endpoint rejects the newer name, the output budget is
  sent again under the older one.
- **`stream_options` not accepted.** Streamed replies then carry no token
  counts.

A JSON schema that the endpoint rejects or ignores is handled by the
structured-output modes below.

### Anthropic

Enter the root of the endpoint: `https://api.anthropic.com` for Anthropic's
own API. GroundScribe appends `/v1/messages`. A base URL ending in `/v1` is
accepted and means the same address.

The Messages API requires an output budget on every request. A request that
names none sends 16384 tokens, because a model that thinks before it answers
spends the same budget on its thinking and would end long answers early. A
request that names a budget (`max_output_tokens` of the connection's target)
always sends that one.

### Ollama

Enter the root of the server: `http://localhost:11434`. GroundScribe appends
`/api/chat`. A base URL ending in `/api` is accepted and means the same
address. A local server needs no key.

**Inside the Docker container, `localhost` is the container itself**, not your
computer, so a model on the same computer cannot be reached as `localhost`. Enter
the computer's address on your network instead (for example
`http://192.168.1.20:11434`), and make sure the model server listens on that
address and not only on `localhost`. Docker Desktop on macOS and Windows also
answers to `host.docker.internal`, which means the computer; on Linux it does
not, because the compose file does not map it, so use the network address there.
Run without Docker, `localhost` is right.

Ollama allocates its context window per call. When a call names none, Ollama
uses its own small default, a few thousand tokens, and silently drops the part of
the prompt that does not fit. A check sends an article's claims with several
passages of the sources, which that default cannot hold, so the client always
sends a window: `ModelTarget.context_window` as `num_ctx` when a target names one,
and otherwise `DEFAULT_NUM_CTX`, 16384 tokens, which holds those prompts and fits
the memory of an ordinary machine. No connection field sets it yet.

Ollama still answers a prompt that is longer than the window it was given, from
the part it kept, and the only trace is `prompt_eval_count`, the number of prompt
tokens it reports, which then equals the window. A call whose reported prompt
tokens are at or above the `num_ctx` it sent fails with "The prompt did not fit the
model's context window." and is not retried: the same prompt fills the same
window. The writer sees it in the sentence that says why a check stopped.

### Routers and gateways

A router or gateway that serves several models behind one address is
connected like any other endpoint. Pick the API type the gateway speaks, enter
its base URL in the form above, its key if it wants one, and the model
identifier as the gateway names it. What the gateway does behind that address
is its own business.

Run the connection test after connecting one. Gateways often accept a request
field and then ignore it, and the test is what finds that out.

## The connection test

The test sends a few small requests and reports each capability separately.
A working endpoint takes three model calls: one plain completion, one for
structured output and one streamed completion. The most it can make is ten:
a plain completion, up to three structured-output modes and a streamed
completion, each with a second try (see below). Reading the model list is one
more request, or two, that calls no model. Each request has a
60-second limit and the client does not retry it. The test keeps no result of
its own; what the API does with its result is described under
[how a connection is stored](#how-a-connection-is-stored-and-used). Its model
calls are recorded like those of any other feature, under an operation of
kind `test_connection`, so what each probe sent and what the endpoint answered
can be read under Settings, Model calls ([traces.md](traces.md)).

A rate limit, an overloaded or failing server (5xx, 529), a timeout and a
connection that broke off say nothing about what the endpoint supports. Each
is tried once more after a pause of 2 seconds, or the `Retry-After` the
endpoint named, at most 5 seconds. If the second try fails the same way the
check is **inconclusive** and nothing is concluded from it. In particular a
structured-output mode is not given up on because the endpoint did not answer:
the report then has no structured-output mode and the connection is not usable
yet, and the detail says "The endpoint did not answer in time. Run the test
again." A host name that does not exist, a refused connection, a certificate
that is not accepted, a rejected key and a refused schema are answers, and are
reported at once.

| Check | Works when | Needed for |
|---|---|---|
| `reachable` | The endpoint answered and accepted the key | Everything |
| `completion` | The model returned text for a plain request | Drafts and revisions of the whole article |
| `structured_output` | Some mode returned a reply that fits a small schema | Claim checking, requested edits and editorial review |
| `streaming` | A streamed request delivered text | Optional |
| `model_list` | The endpoint listed its models | Optional |

Each check ends in one of five ways:

- **works**
- **not available**: the normal result for an optional capability the endpoint
  lacks. Without streaming, drafts and revisions arrive in one piece. Without a
  model list, the model identifier is typed by hand.
- **failed**: the detail says what to change.
- **skipped**: not attempted, because a check it depends on did not pass.
- **inconclusive**: the endpoint did not answer, twice. Test again.

A connection is **usable** when `reachable`, `completion` and
`structured_output` all work.

`reachable` tells these failures apart: the host name is not found, nothing
accepts the connection, the certificate is not accepted, the endpoint does not
answer in time, the key is rejected (401 or 403), the path is wrong (404, with
the base URL form for the API type), and the endpoint redirects. An unknown
model is reported on the `completion` row, because the endpoint was reached
and the key accepted.

The probes allow 1024 output tokens. Their answers are a few tokens long, so
an ordinary model never comes near that. A reasoning model spends the same
budget before it writes anything visible, and a small budget would make it
return an empty reply.

## Structured-output modes

Claim checking, requested edits and the editorial review need replies in a
fixed shape. Endpoints differ in how far
they can guarantee one, so there are three modes:

| Mode | The endpoint is asked to | Who checks the reply |
|---|---|---|
| `native_schema` | Enforce a JSON schema | The endpoint, then GroundScribe |
| `json_mode` | Return some JSON object | GroundScribe |
| `prompted` | Nothing: the schema is written into the prompt | GroundScribe |

Every reply is validated against the schema in all three modes. A reply that
does not fit is sent back to the model with the errors, and after two failed
repairs the action fails.

The Anthropic Messages API has no JSON mode, so that API type uses
`native_schema` or `prompted`.

The connection test picks the strongest mode that works:

1. It asks a question under a JSON schema *without* asking for JSON in words.
   An endpoint that enforces the schema answers with a matching object. One
   that accepts the schema and ignores it answers in prose, and is caught.
2. If the schema was **rejected** or the request failed, it tries JSON mode.
3. If the schema was **accepted and ignored**, it skips JSON mode. JSON mode
   travels in the same request field, and it cannot be verified from outside:
   a model told in words to answer in JSON does so whether or not the endpoint
   enforces anything.
4. Last, it tries the prompted mode, with the same instruction text a real
   claim check sends.

## How a connection is stored and used

- **One per user.** Each account has at most one connection: a name, an API
  type, a base URL, an optional key and a model identifier. Saving creates it
  or replaces it. It belongs to the account that saved it. No route takes an
  identifier, and an administrator has no route to anyone's connection: the
  account list shows names, roles and status only.
- **The key is encrypted at rest** with the installation's secrets key
  (`keys/secrets.key`, or `GROUNDSCRIBE_SECRETS_KEY`) and is never returned.
  A connection answers `has_api_key: true` or `false`, and nothing about the
  key itself, not even its length. The key does not enter a response, a log
  line or a stored report. Back the key directory up with the database, or the
  saved keys cannot be read again; see
  [installation.md](installation.md#3-where-data-lives-backup-and-restore).
- **Changing the key.** A key sent with a save replaces the stored one. With
  no key and `keep_api_key`, the stored key stays. With neither, the
  connection has no key afterwards. An empty or blank key counts as none.
- **Saving does not call the endpoint.** It checks the form (the rules above,
  and where the installation lets an address point) and stores it. Whether it
  works is what the test says.
- **A test result is attached to the settings it was run for.** `POST
  /settings/model-connection/test` runs the connection test and answers with
  the report and a `test_id`. The result is kept for an hour, fingerprinted
  with the API type, base URL, model and a digest of the key (never the key).
  Saving with that `test_id` stores what the test found (the structured-output
  mode, whether streaming works, the report and when it ran) on the connection,
  if the settings being saved have the same fingerprint, the test is the
  caller's own and it is less than an hour old. The model list is returned to
  the form for an optional picker and is not stored.
- **Changed settings clear earlier results.** Saving a connection whose API
  type, base URL, model or key differs from the saved one, without a matching
  `test_id`, clears the stored findings. Saving the same settings again (a
  new name, say) keeps them.
- **Prompted until tested.** A connection that has not been tested uses the
  `prompted` structured-output mode, which works on every endpoint. After a
  test, the strongest mode it found is used.
- **A test is limited**: at most six a minute for each user, and one at a time
  (429 with `Retry-After`, and 409). A test against a working endpoint takes
  seconds. Against one that does not answer it can take up to about 12 minutes:
  each request waits up to 60 seconds, and the test makes up to ten model calls
  and two reads of the model list. No database transaction is held while it runs.
- **Removing the connection** deletes it and the user's test results.
  Disabling an account deletes nothing: the connection is there again when the
  account is enabled.

## Where an endpoint may be

The server makes the requests to a model endpoint, so an address a user enters
is an address the server reaches: on its own machine or inside its own network
as readily as on the internet. The setting `GROUNDSCRIBE_MODEL_ENDPOINTS` says
which are allowed. `any`, the default, allows every address, because a
self-hosted installation commonly runs its model on the same machine or
network (Ollama on `localhost` is the ordinary case). `public` refuses an
address that is loopback, private, link-local, unique-local, unspecified,
shared (carrier-grade) or otherwise not on the public internet, for IPv4 and
IPv6, and numeric spellings such as `2130706433`. An IPv6 address that only
carries an IPv4 one (IPv4-mapped `::ffff:a.b.c.d`, IPv4-compatible `::/96`, NAT64
`64:ff9b::/96`, 6to4 `2002::/16`, Teredo `2001::/32`) is judged as the IPv4
address it carries, so `::7f00:1` and `64:ff9b::a00:1` are refused and the NAT64
form of a public address is not. Also refused outright: site-local `fec0::/10`,
the local-use NAT64 range `64:ff9b:1::/48` and the 6to4 relay range
`192.88.99.0/24`.

Under `public` the host name is resolved when the connection is built and
**every** address it answers to must be public; one that is not refuses the
whole name. That is a check made beforehand: the client resolves the name again
when it connects, so a name whose answer changes between the two (DNS
rebinding with a very short lifetime) is not caught. Closing that would need
the check made on the address actually connected to. Choose `public` where
users should not be able to point the server at your own network, and keep
the server's network access limited as well. Whatever the setting, what an
endpoint sends back is never shown to the user beyond a scrubbed excerpt of at
most 300 characters in an error message.

## Timeouts and retries

- Connecting is limited to 10 seconds. A generation is limited to the
  connection's timeout (600 seconds unless set).
- A refused request (400, 401, 403, 404, 422) is never sent again, and neither is a
  prompt that did not fit the model's context window.
- A failed connection, a rate limit (429) and a server error (5xx, 529) are
  retried up to three attempts. The wait starts at one second and doubles. A
  `Retry-After` header is honoured. No wait exceeds 30 seconds.
- A read timeout is retried once at most. The request was sent, so the
  provider may have run it and charged for it.
- A streamed reply that ends without the provider's closing event (Anthropic's
  `message_stop`, a Chat Completions `[DONE]`, Ollama's final frame) was cut
  off, however much text arrived: it is a network failure, not a short answer.
  Some Chat Completions servers close the stream right after the chunk that
  carries the finish reason and send no `[DONE]`; that stream is complete. One
  that ends with neither is cut off. The last chunk of a complete stream
  carries the stop reason, as a plain call would, and a refusal.
- An error message never contains the key, as the endpoint sends it back as
  written, JSON-escaped, URL-encoded or in base64 (the key, or `Bearer` and the
  key), and never the user name or password of an address it redirects to.
  Whatever the endpoint sends back is cut to 300 characters first.

## Streamed text

A call for prose (drafting) can be streamed: `generate_text(on_text=...)` passes
each piece of text to the caller as it arrives and returns the same result, and
records the same invocation, as the call without it. `cancelled=...` is asked
between pieces; when it says true the stream is closed, the call is recorded as
cancelled and `GenerationCancelled` is raised.

- A stream the endpoint refuses before any text came, because it does not stream
  or rejects the request, is sent once more without streaming and the whole text
  is passed on in one piece. The refused stream is recorded as a failed attempt
  of its own. A rejected key, an unknown model and a wrong address are not
  retried this way, since the plain request would meet the same answer.
- A failure before any text came is retried as any failed call is.
- A stream that fails after text came is a failure, never a restart: the caller
  has already shown that text.

## For contributors

The model layer is `backend/src/groundscribe/llm/`.

| Module | Holds |
|---|---|
| `protocol.py` | `LLMClient`, the request and response shapes, `RetryPolicy` |
| `capabilities.py` | Optional protocols: `ModelLister` and two small ones the connection test reads |
| `endpoint.py` | Base URL and key validation, the installation's endpoint policy, timeouts, error-text scrubbing |
| `errors.py` | The failure classes, each marked retryable or not |
| `adapters/` | One client per API dialect |
| `factory.py` | `ApiType` and `build_client` |
| `connection_test.py` | `test_connection` and `ConnectionReport` |
| `generation.py` | Rendering, validation, the repair ladder, retries, recording, and streamed text generation |
| `fake.py` | A scripted client for tests |

The stored connection is the `connections` package
(`backend/src/groundscribe/connections/`): the tables, checking the form,
saving, running a test for a user, and `read_connection` with
`SavedConnection.prepare` (or `prepare_model`, which does both), which turn a
user's connection into a target and a generator that keeps its key out of what it
records. Reading takes the database and preparing can take the network, so a caller
prepares after its transaction has closed. The routes are in `api/routes/connections.py`.

### Adding an API dialect

1. Write `adapters/<name>.py` with a client that implements `LLMClient`:
   `metadata`, `retry_policy`, `complete` and `stream`. Use `httpx` directly
   and write it from the provider's public API documentation.
2. Take `base_url`, `api_key` and `model` as constructor arguments. Give
   `base_url` no default. Pass them through `validate_base_url` and
   `validate_api_key`.
3. Build the HTTP client with `http_timeout`, `follow_redirects=False` and
   `trust_env=False`.
4. Map failures onto `llm.errors`, identically in `complete` and `stream`.
   Pass every piece of endpoint text through `safe_detail`. A 200 that is not
   an answer is an `LLMProviderError`.
5. Send only what the request set. Document any value the API forces you to
   default.
6. Implement `list_models` if the API has a listing, and
   `structured_output_modes` if the dialect lacks one of the three modes.
7. Add a member to `ApiType` with its label and base URL hint, and a branch in
   `build_client`.

Tests expected, against `httpx.MockTransport` (see `test_anthropic_client.py`):

- the exact URL, headers and body sent, with and without a key;
- nothing read from the environment;
- each structured-output mode;
- usage, stop reasons, refusals and truncation;
- every status and transport failure mapped to its error class, the same for
  `stream` as for `complete`;
- the key absent from every error and from `repr`;
- how a stream ends: the stop reason on the last chunk, a refusal, and a stream
  cut off before its closing event;
- redirects not followed, malformed bodies, and the model list;
- one connection test run through `build_client` for the new type.

`scripts/check_no_workarounds.py` must still pass.
