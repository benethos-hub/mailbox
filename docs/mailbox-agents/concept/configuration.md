# Concept: configuration

Part of the [concept](../CONCEPT.md).

All settings carry the prefix `MAILBOX_AGENTS_` and come from the environment
or from one `.env` file, read with pydantic-settings (decided 2026-11-17)
through `FileSettings` of `mailbox-common`, as the service and the MCP
server read theirs.
A process runs one agent, so one environment describes one agent. A secret
may be given as a file with the suffix `_FILE`. An empty line, such as
`MAILBOX_AGENTS_CATEGORIZATION_FILE=`, counts as not set for a secret, a file,
`KEYWORD`, `INSTANCE`, `EMBEDDING_MODEL`, `SUMMARIZING_LANGUAGE`, `OTLP_ENDPOINT`, `A2A_URL`, `DATABASE_URL` and `COCKPIT_SERVICE_UI_URL`.
An empty `COCKPIT_TIME_ZONE` is UTC.

| Setting | Meaning |
|---|---|
| `SERVICE_URL`, `SERVICE_TOKEN` | the mailbox service and this agent's token |
| `SERVICE_ALLOW_HTTP` | allow http to another machine, as between two containers, `false` when unset |
| `GATEWAY_URL`, `GATEWAY_KEY` | the model gateway and this agent's key, required of an agent that asks a model, `categorization` only when a recognizer of its list asks one, a topic or `invoice` (2026-11-25), and of `handover`, which reaches other agents through it without a model (2026-12-03). The URL carries no user or password (2026-11-23) |
| `GATEWAY_ALLOW_HTTP` | allow http to another machine for the gateway, as between two containers, `false` when unset. https or http to this machine otherwise |
| `GATEWAY_TIMEOUT_SECONDS` | how long the gateway may send nothing while a model call is under way, `120` when unset. An answer that comes in pieces may take longer in all |
| `MODEL` | the alias the gateway resolves |
| `EMBEDDING_MODEL` | the alias the gateway resolves to an embedding model, for an agent that compares a mail with earlier ones. Unset: no embedding call (2026-12-05). After a change of it, `examples rebuild` embeds the examples anew ([runtime](runtime.md#commands)). A new embedding model needs a new alias: the examples are kept under the alias the gateway reports, so another model behind the same alias goes unnoticed ([model gateway](model-gateway.md)) |
| `ALIKE_THRESHOLD`, `ALIKE_NEIGHBOURS` | how alike an earlier decision must be to count, above `0` and at most `1`, `0.85` when unset, and how many must agree, `1` to `10`, `2` when unset. The threshold was measured for Qwen3-Embedding-4B: another embedding model needs its own, and an alias of its own (2026-12-05) |
| `ALIKE_CHECK_PERCENT` | of the mails earlier decisions would decide, the share that goes to the model all the same, `0` to `100`, `100` when unset (2026-12-05) |
| `ALIKE_EXAMPLES`, `ALIKE_RETENTION_DAYS` | the newest examples kept per space, `5000` when unset, and the days one is kept, `365` when unset (2026-12-05) |
| `CA_FILE` | a file of PEM certificates of the authorities https to the service and the gateway trusts, in place of the public roots, for an upstream with a certificate of an own CA (2026-11-19). Read at the start: a missing file or one without a certificate stops it. Unset: the roots of certifi. `SSL_CERT_FILE` and the proxy variables are never read |
| `ACCOUNTS` | the accounts to work on, comma separated, all the user may read when unset |
| `STAGE` | `shadow`, `suggest` or `full`, `shadow` when unset. `keyword`, the word of `suggest` before 2026-11-27, is refused since 2026-12-04 |
| `KEYWORD` | the keyword the agent sets, the agent's own default when unset. Lower case letters, digits and dashes, such as `agent-invoice` (2026-11-19). It belongs in the env file of one agent: an agent whose keyword is another agent's default does not start, and `status` warns when it is set |
| `INSTANCE` | one of several processes of one agent, each with a list of its own, such as `partner` for `categorization` (2026-11-25). Its state file is `<agent>-<instance>.db`, its default keyword the agent's with `-<instance>` after it, its log lines, `status` and `report` name it `<agent>/<instance>`, its metrics name it in `mailbox_agents_info`. Lower case letters, digits and dashes, a letter first, at most 40. Unset: the agent alone, as before |
| `POLL_SECONDS`, `TICK_SECONDS` | how often the feed is read and the clock asked, `60` and `900` when unset |
| `MODEL_CALLS_AT_ONCE` | how many due messages are decided at the same time, `1` to `16`, `1` when unset. Only for an agent that decides a message alone, `categorization` and `inquiries`, and what changes a mailbox stays one at a time, in order ([runtime](runtime.md)). It pays where the model is the wait, and only with a pace of the account above the default ([measured](runtime.md)). Three paces still hold: the account's at the service, 60 requests a minute on IMAP by default, above which a request waits, the service's limit per token, 120 a minute, above which a request waits for the seconds the service names, up to five times and 60 seconds each, within the pass, and the provider's behind the gateway, whose `429` the agents take as the gateway away ([limits of the service](../../mailbox-service/LIMITS.md)) |
| `MAX_ATTEMPTS` | failed attempts before a message is `failed`, a refused answer or a step the service refused among them, a mail the gateway never answers while it answers others, and the passes in a row that end at one message ([runtime](runtime.md)), `5` when unset |
| `BACKOFF_CEILING_SECONDS` | the longest wait between two attempts, `3600` when unset |
| `BACKFILL_DAYS` | the days the command `backfill` takes up without `--days`, and the window taken up after an expired feed state and for an account the feed left out for a while, `7` when unset, at most 36600 (2026-12-23), as for `--days` |
| `DATA_DIR` | where the state files live, one `<agent>.db` per agent. Unset: the data folder of where the settings come from, below |
| `PROMPT_RETENTION_DAYS` | [state](state.md), `0` when unset |
| `STORAGE` | where the state lies: `sqlite`, a file in `DATA_DIR`, when unset, or `postgres`, a database of its own on a PostgreSQL server ([state](state.md)), with the driver of the extra `postgres`, which the image brings. With `postgres` `PROMPT_RETENTION_DAYS` must be `0` (decided 2026-11-25) |
| `DATABASE_URL` | `postgres`: the server as `postgresql://<role>@<host>:<port>/<database>`, without a password. The schema is named after the role |
| `DATABASE_PASSWORD_FILE` | `postgres`: the file holding the password of the role, never logged |
| `DATABASE_TLS` | `postgres`: `verify` talks to a host other than this one only over TLS with a checked certificate and name, `off` goes without TLS. `verify` when unset |
| `DATABASE_CA_FILE` | `postgres`: the certificates of the authorities the server's is checked against. Unset: those of the system |
| `DATABASE_READERS` | `postgres`: the roles that may read the state, comma separated, such as the read role of the cockpit. Empty when unset: none |
| `METRICS_PORT` | [operation](operation.md), `0` serves no endpoint |
| `OTLP_ENDPOINT` | where spans go over OTLP and HTTP, `<endpoint>/v1/traces` ([operation](operation.md)). Unset: no spans leave the process |
| `OTLP_HEADERS_FILE` | a file of headers for it, one `name=value` per line, such as a key. Never logged |
| `OTLP_ALLOW_HTTP` | http to another machine as well, `false` when unset |
| `A2A_PORT`, `A2A_HOST`, `A2A_URL`, `A2A_TOKEN`, `A2A_TOKEN_FILE`, `A2A_FIELDS` | the entrance for peers over A2A, off unless a port is set, and then only with a token. The fields of a decision only with `A2A_FIELDS` ([peers over A2A](a2a.md)) |
| `COCKPIT_HOST`, `COCKPIT_PORT`, `COCKPIT_SECRET`, `COCKPIT_SECRET_FILE` | the cockpit, started by hand, on `127.0.0.1:9480` when unset, and only with its secret ([cockpit](cockpit.md)) |
| `COCKPIT_DATABASE_URLS` | the PostgreSQL servers whose states the cockpit reads, comma separated, each as `postgresql://<role>@<host>:<port>/<database>`: the role of the cockpit and the database it signs in to first. TLS as `DATABASE_TLS` and `DATABASE_CA_FILE` say. Empty when unset: the state files alone ([cockpit](cockpit.md)) |
| `COCKPIT_DATABASE_PASSWORD_FILE` | the file holding the password of the role of the cockpit, never logged. Needed with `COCKPIT_DATABASE_URLS` |
| `COCKPIT_TIME_ZONE` | the time zone of the owner, a name of the IANA database such as `Europe/Berlin`: a day of the cockpit starts at midnight there, and its times are shown in it. UTC when unset. A name the zone data does not know stops the start (2026-12-06, [cockpit](cockpit.md)) |
| `COCKPIT_SERVICE_UI_URL` | the address of the mailbox service as the owner's browser reaches it, such as `https://mailbox.example.org`: the page of a message in the cockpit links to the mail there. `http` or `https` with a host, no name or password, no query, no fragment. A slash at the end is taken off. No link when unset. It may differ from `SERVICE_URL`, the address the agents reach the API at (2026-12-12, [cockpit](cockpit.md)) |
| `LOG_LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR`, `INFO` when unset |

`SERVICE_TOKEN_FILE`, `GATEWAY_KEY_FILE`, `A2A_TOKEN_FILE` and
`COCKPIT_SECRET_FILE` name the
file a secret is read from. A secret given directly wins over its file. The file is read as
UTF-8, a mark of UTF-8 at its start left out. A secret is printable ASCII,
as a header of HTTP carries it, and any other stops the start, naming the
setting and never the value.

Settings of one agent, such as
`REPLY_DAYS`, `INQUIRIES_PATTERNS_FILE`, `CATEGORIZATION_FILE`,
`FILING_FILE`, `FORWARDING_FILE`, `HANDOVER_FILE` and those beginning
with `SUMMARIZING_`, are named in
the agent's file, `agent-<name>.md` beside this one.

## Where the settings and the state files are

As the service finds its own (2026-11-22), first found first:

| Where | The settings file | The state files when `DATA_DIR` is unset |
|---|---|---|
| named on purpose, by `--env-file` or `MAILBOX_AGENTS_ENV_FILE` | that file, which must exist | `data/benethos-mailbox-agents` beside it |
| the layout of this repository, `config/benethos-mailbox-agents` or `data/benethos-mailbox-agents` in the working directory | `config/benethos-mailbox-agents/.env`, read when it exists | `data/benethos-mailbox-agents` |
| else, installed alone | `.env` in the config folder of the operating system | the data folder of the operating system |

Outside the layout of the repository a relative path in the settings,
`DATA_DIR`, `CATEGORIZATION_FILE`, `FILING_FILE`, `FORWARDING_FILE`,
`HANDOVER_FILE`, `INQUIRIES_PATTERNS_FILE`, `CA_FILE`, `OTLP_HEADERS_FILE`,
`DATABASE_CA_FILE`, the `_FILE` of a secret and the password files
`DATABASE_PASSWORD_FILE` and `COCKPIT_DATABASE_PASSWORD_FILE`, counts from the folder of the settings file. In it,
it counts from the working directory. A container sets `DATA_DIR` to
`/data`. `paths` names what applies.

Before, the state files lay in `data/` below the working directory. When
one is still there and none at the new place, a command that writes the
state file does not start and names both, so the cursor and the
decisions in it are not left behind: move it, or set `DATA_DIR` to its
folder. `paths` and `status` name it too.
