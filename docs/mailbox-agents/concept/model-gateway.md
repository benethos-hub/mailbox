# Concept: the model gateway

Part of the [concept](../CONCEPT.md).

The agents speak the OpenAI chat completions API to a gateway, with
httpx, and its embeddings API for the vector of a text (2026-12-05). No model SDK and no agent framework is a dependency:
a call with a schema, a validation and a retry are little code, and every
request stays visible, storable and mockable.

- **One key per agent.** The key names the models the agent may use and a
  budget. An agent whose key lists only local models cannot send mail
  content to a hosted one through a configuration mistake.
- **A model is named by an alias.** The setting `MAILBOX_AGENTS_MODEL` holds
  an alias the gateway resolves. Changing the model behind it is a change at
  the gateway followed by an evaluation run. The model the gateway reports
  in its answer is stored with every step.
- **The answer is forced into a schema** with `response_format` and a JSON
  schema, and validated again with pydantic. The gateway hands the schema
  to a local backend, which builds a grammar from it: measured 2026-11-17
  with LiteLLM v1.108.10 in front of llama.cpp build 12464, a schema
  allowing one value only got that value against a prompt asking for prose.
- **No fallback** from one model to another inside the agent. A fallback at
  the gateway from a local to a hosted model must not be configured for a
  key that reads customer mail.
- **The schema is sent in its strict form:** every object closed, every
  property required, a value that may be empty typed with `null`. A quote
  or a free value longer than `answer_text` of the agent's `limits`
  does not fit, 300 characters unless the agent names more, 600 for
  `summarizing`, checked after
  parsing so the schema sent stays plain, and no answer copies the mail
  into the state file. An answer that holds a lone surrogate or a NUL does
  not fit either: the state could not store the one, and PostgreSQL reads
  no value out of a JSON with the other. The runtime checks it for every agent, as
  `answer_text` of its `limits` (2026-11-23). No tools
  are sent, and no sampling setting: some hosted models refuse one, so the
  gateway sets it per model, such as a temperature of 0 for a local one.
- **A gateway that is away** (no connection, a timeout, a 5xx, a 408 or a
  429) leaves the message `pending`, and the loop waits twice as long
  before it tries again, up to `BACKOFF_CEILING_SECONDS`. Nothing counts
  against the message, unless the gateway answered for another mail after
  it: then this one counts an attempt, as a mail too long to be answered
  in time does each time ([runtime](runtime.md), 2026-12-22). With several calls at once
  (`MODEL_CALLS_AT_ONCE`) a rate limit of the provider is reached sooner,
  and its `429` is such a gateway away.
- **A key whose budget is spent** is waited for in the same way, as the
  error `BudgetSpentError` with the code `budget_spent`, until the budget
  is raised or renewed (2026-12-04). `status` says since when the loop
  waits and that the budget is spent. LiteLLM 1.110.4 of the live setup
  answers such a key with `422` and no `Retry-After`, before it asks the
  model, on `/v1/chat/completions` and `/chat/completions` with the type
  `budget_exceeded` in `error`, and on `/a2a/<agent>` with a JSON-RPC
  error whose `data` holds that type (measured 2026-11-29 and 2026-12-04
  with a key of budget 0). LiteLLM 1.108.34 names it in `error` on
  `/a2a/<agent>` as well (measured 2026-12-23). Only that type tells it: another `422` stays a
  refused request. The message of the refusal names the key, so nothing
  of it is passed on.
- **An answer outside the schema, or a request the gateway refuses** with
  another 4xx, counts as an attempt of that message. Its next attempt waits
  twice as long, and after `MAX_ATTEMPTS` it is `failed`.
- **A key or an alias the gateway refuses** (401, 403, 404) is a
  configuration error. The pass stops and nothing is decided.
- **A redirect** (3xx), such as for http where the gateway answers
  https, is a configuration error as well: redirects are not followed,
  and `MAILBOX_AGENTS_GATEWAY_URL` is the one to correct (2026-11-20).
- **An embedding** is one POST to `/embeddings` with the alias of
  `MAILBOX_AGENTS_EMBEDDING_MODEL` and one text as `input`. Of the answer
  the first vector is kept, the model the gateway reports and the tokens
  of the text. A vector that is no list of finite numbers, or is empty,
  is an answer outside the schema. The status is read as for a chat call.
  The examples are kept under the model the gateway reports, with the
  number of dimensions. LiteLLM reports the alias, as the rebuild of the
  live check under a second alias of the same model showed (2026-12-05).
  So a new embedding model needs a new alias: behind the same alias the
  agents do not notice it, and vectors of two models stand side by side.
  A vector is derived from the text of a mail and treated as that text:
  never in a log line, a span, a metric or an error text (2026-12-05).
