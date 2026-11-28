# Model connections

GroundScribe has no model of its own. Drafting, requested edits and claim
checking go to an endpoint you configure, with a key you supply. Writing,
saving, version history and export never need one.

This page describes what to enter for each API type, what the connection test
checks, and how the model layer is built.

## What is sent, and when

An AI action sends the selected text, the nearby context of the article and
the relevant source passages to the endpoint of the connection. Nothing is
sent while you write, save or export.

- **One endpoint, no fallback.** A call goes to the configured endpoint or it
  fails and shows the error. GroundScribe never switches to another provider,
  model or address.
- **Nothing from the environment.** The address, key and model come from the
  connection only. Environment variables are not read: no key or base URL
  variables, and no proxy or certificate variables either.
- **No redirects.** A redirect would send your text and key to an address you
  did not enter. A redirecting endpoint is reported as an error that names the
  target, so you can enter that address if it is the right one.
- **Only the documented API.** Each client sends the provider's public request
  format with the key in the documented header, and nothing else.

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
names none sends 4096 tokens.

### Ollama

Enter the root of the server: `http://localhost:11434`. GroundScribe appends
`/api/chat`. A base URL ending in `/api` is accepted and means the same
address. A local server needs no key.

Ollama allocates its context window per call. When a call names none, Ollama
uses its own small default and silently drops the part of the prompt that does
not fit. `ModelTarget.context_window` carries the size to use and is sent as
`num_ctx`.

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
It makes at most five model calls: one plain completion, at most three for
structured output and one streamed completion. Reading the model list is one
more request that calls no model. Each request has a 60-second limit and is
never retried. Nothing is stored.

| Check | Works when | Needed for |
|---|---|---|
| `reachable` | The endpoint answered and accepted the key | Everything |
| `completion` | The model returned text for a plain request | Drafts and requested edits |
| `structured_output` | Some mode returned a reply that fits a small schema | Claim checking |
| `streaming` | A streamed request delivered text | Optional |
| `model_list` | The endpoint listed its models | Optional |

Each check ends in one of four ways:

- **works**
- **not available**: the normal result for an optional capability the endpoint
  lacks. Without streaming, drafts and edits arrive in one piece. Without a
  model list, the model identifier is typed by hand.
- **failed**: the detail says what to change.
- **skipped**: not attempted, because a check it depends on did not pass.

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

Claim checking needs replies in a fixed shape. Endpoints differ in how far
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

## Timeouts and retries

- Connecting is limited to 10 seconds. A generation is limited to the
  connection's timeout (600 seconds unless set).
- A refused request (400, 401, 403, 404, 422) is never sent again.
- A failed connection, a rate limit (429) and a server error (5xx, 529) are
  retried up to three attempts. The wait starts at one second and doubles. A
  `Retry-After` header is honoured. No wait exceeds 30 seconds.
- A read timeout is retried once at most. The request was sent, so the
  provider may have run it and charged for it.
- An error message never contains the key. Whatever the endpoint sends back is
  cut to 300 characters first.

## For contributors

The model layer is `backend/src/groundscribe/llm/`.

| Module | Holds |
|---|---|
| `protocol.py` | `LLMClient`, the request and response shapes, `RetryPolicy` |
| `capabilities.py` | Optional protocols: `ModelLister` and two small ones the connection test reads |
| `endpoint.py` | Base URL and key validation, timeouts, error-text scrubbing |
| `errors.py` | The failure classes, each marked retryable or not |
| `adapters/` | One client per API dialect |
| `factory.py` | `ApiType` and `build_client` |
| `connection_test.py` | `test_connection` and `ConnectionReport` |
| `generation.py` | Rendering, validation, the repair ladder, retries, recording |
| `fake.py` | A scripted client for tests |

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
- redirects not followed, malformed bodies, and the model list;
- one connection test run through `build_client` for the new type.

`scripts/check_no_workarounds.py` must still pass.
