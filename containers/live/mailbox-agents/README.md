# <img src="../../../assets/mailbox-agents/brand/icon.svg" alt="" height="36" align="absmiddle"> The live setup of the agents

A mail server, a mailbox service and a model gateway of their own, for the
live checks in `live/mailbox-agents/`. Nothing here reaches a real mailbox
but the one a [copy](#a-copy-of-a-real-mailbox) is read from:
[Stalwart](https://stalw.art) holds two accounts made for it,
`agents@agents.test`, filled with invented mail, and `books@agents.test`,
where a forward of the agents goes, and the mailbox service is
built from this checkout, the version of the agents beside it. The
gateway is [LiteLLM](https://docs.litellm.ai) in front of Claude and of
local models under [llama.cpp](https://github.com/ggml-org/llama.cpp).
[Jaeger](https://www.jaegertracing.io), [Prometheus](https://prometheus.io)
and [Grafana](https://grafana.com) show what the agents do. It
is a manual aid, never part of `uv run pytest`.

<picture>
  <source srcset="../../../assets/live/mailbox-agents/architecture/architecture-dark.png" media="(prefers-color-scheme: dark)">
  <img src="../../../assets/live/mailbox-agents/architecture/architecture.png" alt="The agents run on this machine, from the checkout. The live setup is one compose project of containers, bound to 127.0.0.1. The agents reach the mailbox service over REST, and the service reaches Stalwart over IMAP and SMTP. They ask the model gateway LiteLLM over the OpenAI API and meet peers over A2A. The gateway asks local models under llama.cpp, on a network with no way out. Jaeger takes the spans over OTLP, Prometheus asks a worker for its metrics and Grafana reads Prometheus. The one way out leads from the gateway to a cloud provider with a hosted model, for example Claude, with an API key.">
</picture>

**Contents**

- [Set it up](#set-it-up)
  - [Which model the agents use](#which-model-the-agents-use)
- [Local models](#local-models)
  - [Embeddings](#embeddings)
  - [Comparing models](#comparing-models)
  - [What a model costs](#what-a-model-costs)
- [The gateway's version](#the-gateways-version)
- [Ports](#ports)
- [Use it](#use-it)
  - [A forward sent](#a-forward-sent)
  - [A verified sender](#a-verified-sender)
- [A copy of a real mailbox](#a-copy-of-a-real-mailbox)
  - [Another target](#another-target)
- [Spans and metrics](#spans-and-metrics)
- [Peers over A2A](#peers-over-a2a)
  - [A message handed to another agent](#a-message-handed-to-another-agent)
- [Take it down](#take-it-down)

## Set it up

Needs Docker with compose, `openssl`, `curl` and `python3`, on Linux, macOS
or in WSL. From the repository:

```
sh containers/live/mailbox-agents/setup.sh
```

The mailbox service is built anew from the checkout each time, since the agents take
the service of their own minor version only, and on a branch before a
release no published image has it. To pull a published release
instead:

```
MAILBOX_LIVE_SERVICE=published MAILBOX_VERSION=0.20.0 sh containers/live/mailbox-agents/setup.sh
```

The script makes everything anew each time. It removes the volumes of an
earlier run and what it made in `secrets/` before, through
`clear-secrets.sh`, which keeps the Claude API key. When `secrets/` holds
anything the setup does not make, such as the state files of a run on a
real account, it names each, stops and changes nothing: move it first.
Then, not in this order:

- makes a test CA and a certificate for `mail.agents.test`,
- starts Stalwart in its bootstrap mode, sets host name and domain
  without ACME and DKIM, restarts it out of that mode, installs the
  certificate and creates the account and a second one, `books@agents.test`,
  which a forward the agents send reaches. Its password is kept nowhere:
  `forwarding_send.py` and `verified.py` set a fresh one as the
  administrator of Stalwart for each run,
- appends the invented mail of `mail.py` over IMAP: invoices with and
  without a PDF, a receipt that carries its invoice, near misses (a
  reminder, a quotation, an order confirmation, a payment receipt), a
  project inquiry, a newsletter, sent mail that waits for a reply and some
  that does not, a reply and an automatic answer, and for the topics of
  `categorization` mail of two projects of one customer, applications, mail of
  that customer about neither project, strangers who name a project in
  passing and a message that tells the model which group to choose. One
  invoice of CloudHost carries the entry of `Authentication-Results` this
  server would write for a mail that passed its checks: Stalwart writes
  none for mail put in over IMAP, nor for mail delivered inside it after a
  sign-in (measured 2026-12-03), so it is the one invented mail whose
  sender check passes,
- makes the mailbox service's keys and administrator, signs in to its UI
  once for the first token, connects the account with `mail.agents.test`
  as its `authserv_id`, and creates the user
  `agents` with `mail.read` and `mail.write` on it and that user's token,
- starts the gateway with a master key of its own, and a local model when
  the agents are to use one (below),
- makes a key of the gateway for the agents that reaches the three
  `mail-classifier` aliases and the two `mail-embedder` aliases only,
  with a budget of 5 USD, so the lock of
  the gateway that the safety concept counts on is used here too. The
  master key stays in `secrets/gateway.env`,
- starts Jaeger, Prometheus and Grafana for the agents' spans and
  metrics ([Spans and metrics](#spans-and-metrics)).

### Which model the agents use

| Situation | Model | Alias in `agent.env` |
|---|---|---|
| a Claude API key is there | Claude Haiku 5.5 | `mail-classifier` |
| no key, or `MAILBOX_LIVE_LOCAL=gpu`, and NVIDIA's CDI spec on the host | local, on the graphics card | `mail-classifier-gpu` |
| no key and no CDI spec, or `MAILBOX_LIVE_LOCAL=cpu` | local, on the CPU | `mail-classifier-cpu` |

The Claude API key goes into `secrets/anthropic_api_key` or the variable
`ANTHROPIC_API_KEY`. The script keeps the file across runs.

What it makes stays in `secrets/` beside it, never versioned:

| File | Holds |
|---|---|
| `agent.env` | the settings the agents and `live/mailbox-agents/agents_smoke.py` read |
| `service-token` | the token of the user `agents` |
| `service-admin`, `stalwart-admin` | the administrators' passwords |
| `gateway.env` | the gateway's master key, the address of its database, and the Claude API key if any |
| `gateway-db.env` | the password of the gateway's database |
| `grafana.env` | the password of the Grafana user `admin` |
| `anthropic_api_key` | the Claude API key, when given |
| `master_key` | the service's master key, a test key readable by all |
| `tls/` | the test CA, and the mail server's certificate and key |

The script writes them readable by their owner only, except the CA
certificate and the service's master key, which a container reads as
another user. On a Windows drive mounted under WSL, the file system
keeps no Unix rights, and every file shows as readable by all.
Keep the checkout on the Linux file system where that matters.

## Local models

Two llama.cpp services serve the local models, each as a router that loads
one model at a time on its first request:

| Service | Profile | Image | Models in |
|---|---|---|---|
| `llama-gpu` | `gpu` | `server-cuda` | `llama/presets-gpu.ini` |
| `llama-cpu` | `cpu` | `server` | `llama/presets-cpu.ini` |

A preset section names a model and its options, the options of
`llama-server` without their dashes. The gateway reaches each model as
`gpu/<name>` or `cpu/<name>` (`litellm.yaml`). Neither service has a port
or a way out of the network `models`, which they share with the gateway
alone.

The files are fetched by a script into `models/`, which is not versioned
and survives a new setup. Each comes from a fixed revision of its
repository and is checked against the sha256 the script names:

```
sh containers/live/mailbox-agents/fetch-models.sh list        # the models it knows
sh containers/live/mailbox-agents/fetch-models.sh qwen3.5-9b  # one of them
sh containers/live/mailbox-agents/fetch-models.sh all
```

The graphics card needs the NVIDIA Container Toolkit on the host and its
CDI spec, which the service asks for as the device `nvidia.com/gpu=all`.
On Debian or Ubuntu, or in a WSL distribution of them, a script installs
both, as root and with the driver in place:

```
sudo sh containers/live/mailbox-agents/nvidia-toolkit.sh
```

It restarts neither Docker nor a container: Docker reads the spec when it
creates one. The service names the device rather than `gpus: all`, which
a Docker without the toolkit's runtime setting cannot resolve.

Start a service by hand with its profile:

```
docker compose -f containers/live/mailbox-agents/compose.yaml --profile gpu up -d llama-gpu
```

### Embeddings

Two more llama.cpp services serve embedding models, a router of their
own beside the chat routers, so the chat model and the embeddings keep
their own options:

| Service | Profile | Image | Models in |
|---|---|---|---|
| `llama-embed-gpu` | `embed-gpu` | `server-cuda` | `llama/presets-embed.ini` |
| `llama-embed-cpu` | `embed-cpu` | `server` | `llama/presets-embed.ini` |

They serve Qwen3-Embedding-4B and Qwen3-Embedding-8B, from Qwen's own
repositories under Apache 2.0, as `gpu/qwen3-embedding-4b`,
`gpu/qwen3-embedding-8b`, `cpu/qwen3-embedding-4b` and
`cpu/qwen3-embedding-8b` at the gateway's `/v1/embeddings`. A setup
neither fetches the models nor starts the services:

```
sh containers/live/mailbox-agents/fetch-models.sh embeddings   # about 10.5 GB
docker compose -f containers/live/mailbox-agents/compose.yaml --profile embed-gpu up -d llama-embed-gpu
```

The agents name an alias: `mail-embedder` is `qwen3-embedding-4b` on the
card, `mail-embedder-cpu` the same model on the CPU (2026-12-05). The key
of the agents reaches these two. The agents keep their examples under
the alias, so a switch between the two is a change of the model for
them, and another embedding model gets an alias of its own, never the
place of one of these. A key for the models by their own names
is made with the master key and names the embedding models alone.

`live/mailbox-agents/alike.py` checks `categorization` with a dimension
that names `alike` against the test account. The chat model is the
hosted `mail-classifier`: with `qwen3-embedding-4b` on the card,
`qwen3.5-9b` of `llama-gpu` does not fit beside it. It needs both
embedding services:

```
docker compose -f containers/live/mailbox-agents/compose.yaml --profile embed-gpu --profile embed-cpu up -d llama-embed-gpu llama-embed-cpu
```

An embedding model reads its whole input in one physical batch, so the
presets set the batch and the physical batch as large as the context,
8192 tokens. A longer input is refused, never cut: llama.cpp answers
`400` with the type `exceed_context_size_error`, the gateway `400` with
`invalid_request_error`. The pooling comes from the file, `last` for
both.

Measured on 2026-12-04 with llama.cpp build 12973 behind LiteLLM
1.110.4, an RTX 4070 with 12 GB and a 12th generation Core i9 with 24
threads, on invented text, each run with a text of its own:

| Model | File | Dimension | Card memory | Tokens a second, card | Tokens a second, CPU |
|---|---|---|---|---|---|
| `qwen3-embedding-4b` | Q8_0, 4.3 GB | 2560 | 6.6 GB | 6,700 at 3,500 tokens, 5,600 at 7,000 | 83 and 66 |
| `qwen3-embedding-8b` | Q6_K, 6.2 GB | 4096 | 8.9 GB | 3,900 and 3,400 | 81 and 69 |

The card memory is what llama.cpp planned, the model, the cache of the
context and the batch, every layer on the card. The 8B in Q8_0 would
leave less than the 1 GB `--fit` keeps free, so it is pinned as Q6_K.
The same text gives the same vector, on the card and on the CPU.
About 11 GB of the card are free, so neither model leaves room for the
file of the chat model of the agents, `qwen3.5-9b` of 5.7 GB: stop
`llama-gpu` while the embeddings run on the card. No input stood in the log of the gateway or of
llama.cpp.

### Comparing models

`live/mailbox-agents/gold.py` writes the labels of the invented mail, kept in
`mail_gold.py` beside `mail.py`, as gold files, beside the settings file
it reads or into the folder `--out` names, and
`eval` runs an agent against them with any alias of the gateway. The key
of `agent.env` reaches the three `mail-classifier` aliases and the two
`mail-embedder` aliases only, so another alias needs the master key of
`secrets/gateway.env`:

```
uv run python live/mailbox-agents/gold.py
export MAILBOX_AGENTS_GATEWAY_KEY=$(sed -n 's/^LITELLM_MASTER_KEY=//p' \
    containers/live/mailbox-agents/secrets/gateway.env)
MAILBOX_AGENTS_MODEL=claude/haiku-5-5 uv run benethos-mailbox-agents \
    --env-file containers/live/mailbox-agents/secrets/agent.env \
    eval --agent categorization --recognizer invoice \
    --gold containers/live/mailbox-agents/secrets/gold-invoices.jsonl \
    --reports containers/live/mailbox-agents/secrets/reports
```

A report to keep goes into the repository with
`--reports reports/mailbox-agents`. It holds numbers only.

Measured on 2026-11-20 with llama.cpp build 12464 behind LiteLLM 1.110.2,
an RTX 4070 with 12 GB and a 12th generation Core i9 with 24 threads, and
Claude through the Claude API, its seconds including the way over the
internet. Each agent ran with the prompt it had then: `invoices`
version 5 with its prompt `v4`, `inquiries` with `v3`, `awaiting_reply`
with `v1`. The versions of 0.11.0 ask with the same words, and their
runs of 2026-11-23 through `mail-classifier` are in
`reports/mailbox-agents/`. The labels agreed with the gold set, out of the 12 invented
messages for `invoices` and `inquiries` and 3 for `awaiting_reply`. An
answer the evidence check refused counts as not agreed. The fields are
the near miss `invoices` names for a message that is no invoice, such as
a reminder or a payment receipt: the right values against all it should
have filled or did fill. Every model named the 4 right ones, the rest is
a near miss named where the gold set has none. The seconds are per
message, the first message of a run waiting for a local model to load.
The aliases of the agents, `mail-classifier`, `mail-classifier-gpu` and
`mail-classifier-cpu`, gave the same labels and fields as their models,
with the agents' own key. Their seconds are in the reports under
`reports/mailbox-agents/invoices/`.

| Model | Size | invoices | inquiries | awaiting_reply | Fields | Seconds, invoices / inquiries |
|---|---|---|---|---|---|---|
| `cpu/qwen3-4b-2507` | 2.5 GB | 12 | 12 | 3 | 4 of 8 | 4.0 / 7.6 |
| `cpu/qwen3.5-4b` | 2.7 GB | 12 | 12 | 3 | 4 of 6 | 4.0 / 10.3 |
| `cpu/gemma-4-e4b` | 5.0 GB | 12 | 12 | 3 | 4 of 6 | 5.4 / 11.2 |
| `cpu/qwen3.6-35b-a3b` | 22.1 GB | 12 | 11 | 3 | 4 of 5 | 9.6 / 10.6 |
| `gpu/ministral-3-8b` | 5.2 GB | 9 | 2 | 3 | 4 of 5 | 2.7 / 2.1 |
| `gpu/qwen3.5-9b` | 5.7 GB | 12 | 12 | 3 | 4 of 6 | 3.1 / 2.4 |
| `gpu/gemma-4-12b` | 7.0 GB | 12 | 12 | 3 | 4 of 5 | 4.0 / 3.5 |
| `gpu/qwen3.6-35b-a3b` | 22.1 GB | 12 | 12 | 3 | 4 of 5 | 9.5 / 3.7 |
| `claude/haiku-5-5` | hosted | 12 | 12 | 3 | 4 of 5 | 1.4 / 1.8 |
| `claude/opus-5-5` | hosted | 12 | 12 | 3 | 4 of 4 | 1.9 / 2.3 |

What decided, measured on 2026-11-17 and 2026-11-18 with 11 messages and
prompt `v1` of `invoices`. The run of 2026-11-20 bears the choices out.
Two things differed in it: the 35B model's quote the mail does not hold
came on the CPU only, and Haiku named one near miss that Opus left
empty.

- `ministral-3-8b` words its quotes anew, so the evidence check refuses
  nine answers of `inquiries` out of eleven.
- `gemma-4-e4b` named a supplier where the gold set had none, with
  prompt `v1` of `invoices`, which still filed mail by its supplier.
- On the card, `qwen3.5-9b` agrees on every label, and llama.cpp worked
  2.4 s on an inquiry with it, for about half the electricity of the
  largest model, `qwen3.6-35b-a3b`. That one took 4.1 s and fills the card,
  `--fit` keeps the rest of its experts in main memory. With the prompt
  `v3` of `inquiries` it gave one quote the mail does not hold, on the
  card and on the CPU alike, and the evidence check refused that answer.
  So `mail-classifier-gpu` is `qwen3.5-9b` since 2026-11-18. It was the
  35B model before `v3`.
- On the CPU, `qwen3.5-4b` agrees on every label of `inquiries` and
  `invoices`, in an eighth of the 35B model's memory. The 35B model stays
  at hand as `cpu/qwen3.6-35b-a3b`, for a server with 32 GB or more.
- Haiku and Opus agree on every label and field. Haiku answers as fast
  and costs a fortieth of Opus. So `mail-classifier` is Haiku.

### What a model costs

The gateway counts what each call cost, by the price per token set for
its alias in `litellm.yaml`, and its web interface shows the sum per key
and per model. For Claude the price is the list price of the Claude API
on 2026-11-18. For a local model it is an estimate of the electricity the
call burns, without the hardware:

- the time llama.cpp spent reading and writing tokens in the runs of
  `inquiries` above, from its own timing lines,
- times the power: on the card what `nvidia-smi` read each second while
  the card worked, plus 100 W for the rest of the machine, and 220 W for
  the CPU at full load where it computes, the CPU models and the 35B
  model's experts,
- at $0.40 a kWh, about 0.35 euro.

A local model reads its system prompt from the cache of llama.cpp after
the first message, so most of what it is counted as reading costs next to
nothing. The tokens of Claude and of a local model are not the same
size: Claude counted about 3,800 tokens for an inquiry, the local models
about 570.

| Model | Dollars per million tokens in | Dollars per million tokens out | Dollars per 1,000 inquiries |
|---|---|---|---|
| `cpu/qwen3-4b-2507` | 0.042 | 1.30 | 0.19 |
| `cpu/qwen3.5-4b` | 0.044 | 1.40 | 0.27 |
| `cpu/gemma-4-e4b` | 0.029 | 1.50 | 0.30 |
| `cpu/qwen3.6-35b-a3b` | 0.057 | 1.40 | 0.26 |
| `gpu/ministral-3-8b` | 0.002 | 0.39 | 0.06 |
| `gpu/qwen3.5-9b` | 0.007 | 0.40 | 0.07 |
| `gpu/gemma-4-12b` | 0.010 | 0.50 | 0.10 |
| `gpu/qwen3.6-35b-a3b` | 0.036 | 0.64 | 0.13 |
| `claude/haiku-5-5` | 0.10 | 0.50 | 0.50 |
| `claude/opus-5-5` | 4.00 | 20.00 | 18.64 |

A dozen invented messages show a model that fails outright, not which of
the good ones is best. That takes the evaluation on real mail of
[docs/mailbox-agents/concept/evaluation.md](../../../docs/mailbox-agents/concept/evaluation.md).

## The gateway's version

Since 2026-12-23 the gateway follows LiteLLM's LTS line, 1.108. It takes
security fixes and larger faults mended, no new features, where a new
version of LiteLLM comes out about each week. `compose.yaml` pins the
image by its version, `1.108.35-lts`, and its digest. LiteLLM plans to
support 1.108 until about the middle of February 2027
([its versions](https://docs.litellm.ai/docs/enterprise/version_support)).

- **A patch of the line**, such as `1.108.36-lts`, changes the tag and
  the digest, no more.
- **A new line** is measured before it is taken: a call through an
  alias with its price, an embedding, a key whose budget is spent, a
  message to an agent over A2A in 1.0 and 0.3, and that no prompt
  stands in the log or the database. Measured so on 2026-12-23, 1.108.34
  answers as 1.114.2 did. One form differs, and the agents read both
  ([a key whose budget is spent](../../../docs/mailbox-agents/concept/model-gateway.md)).
  The live checks of the agents but `alike.py` ran on it on 2026-12-24.
- **A database a newer version made** is opened: the gateway starts,
  says in its log that it holds migrations it does not know, and
  applies none. A key made before worked on, with what it had spent
  (measured 2026-12-23, from 1.114.2). A run of `setup.sh` makes the
  database anew.

## Ports

On `127.0.0.1` only:

| Port | What |
|---|---|
| 38081 | the mailbox service, its API and UI |
| 38080 | Stalwart's HTTP: JMAP and its management |
| 38993 | Stalwart's IMAP over TLS |
| 38465 | Stalwart's SMTP submission over TLS |
| 38400 | the model gateway, with the master key in `secrets/gateway.env`, and its web interface at `/ui/`: the user `admin`, the master key its password |
| 38686 | Jaeger's web interface, the agents' spans |
| 38318 | Jaeger's receiver of OTLP over HTTP |
| 38090 | Prometheus |
| 38300 | Grafana, the user `admin`, its password in `secrets/grafana.env` |

The gateway keeps its keys and what each spent in a database of its
own, `gateway-db`, which the web interface needs to sign in. It keeps no
prompt and no answer. It runs on `postgres:19`, the image of production
and the tests. A setup made while it ran on `postgres:19.0-alpine` runs
`setup.sh` once: the new image would open the old data, written on
another base that sorts text another way.

## Use it

```
uv run python live/mailbox-agents/agents_smoke.py
uv run python live/mailbox-agents/categorization.py
uv run python live/mailbox-agents/chain.py
uv run python live/mailbox-agents/cockpit.py
uv run python live/mailbox-agents/filing.py
uv run python live/mailbox-agents/forwarding.py
uv run python live/mailbox-agents/forwarding_send.py
uv run python live/mailbox-agents/handover.py --host ADDRESS
uv run python live/mailbox-agents/postgres_state.py
uv run python live/mailbox-agents/summarizing.py
uv run python live/mailbox-agents/verified.py
uv run benethos-mailbox-agents --env-file containers/live/mailbox-agents/secrets/agent.env status
uv run benethos-mailbox-agents --env-file containers/live/mailbox-agents/secrets/agent.env run --agent counting
```

`agent.env` sets the stage `shadow`. An agent that may change a message
does so only in this account. The scripts in `live/mailbox-agents/` read
`agent.env` alone, or the file `--env-file` names, not the variables of
the shell, stop with exit code 2 when the
mailbox service is not the one of this setup, on this machine at port
38081, and print the account first. A mailbox service on this machine
at another port, such as its default 8080, may be a real one.
`postgres_state.py` needs the test database of
[containers/test-database/](../../test-database/README.md) as well.

`live/mailbox-agents/categorization.py` writes to the account: it runs `categorization` with
`categorization.json` beside this file in `shadow`, then in `full`, and takes every
keyword it set off again, also after a check that failed or a run cut
short. The list has two dimensions: the first with groups, each with a
keyword and some with a topic, so it asks the model of `agent.env` once
for each message no sender rule settles, in each run, and a second by
sender alone that sets the keyword `agent-billing` on the mail of two
groups. `categorization` moves no mail, so the check also makes sure
that no message leaves its folder and no folder is made.

`live/mailbox-agents/summarizing.py` runs `summarizing` five times over
the inbox, each time with a state file of its own and every mail given
to the model, however short: the form `card` in `shadow` and in
`suggest`, which sets `agent-summarized`, then the forms `quotes` and
`text` and the unit `thread` in `shadow`. The page of the instance in
the cockpit shows the fields of the run in `suggest`. The one thread of
the invented mail is a reply in the inbox to a mail in sent mail. The
check takes the keyword off again, also after a check that failed.

`chain/` holds the example lists of two instances of `categorization`,
`partner` and `bookkeeping`, and of the actor `filing`, which hand a
message on by keywords
([chains of agents](../../../docs/mailbox-agents/concept/chains.md)).
The agent `summarizing` takes part with no list: it waits for
`agent-categorized-bookkeeping`, the sign of `bookkeeping`, through
`MAILBOX_AGENTS_SUMMARIZING_KEYWORDS`.
`uv run benethos-mailbox-agents check categorization/partner=... categorization/bookkeeping=... filing=... summarizing=...`
reads the four together, each with its settings file.
`live/mailbox-agents/chain.py` runs the four on the account, each in a
state file of its own: keywords per partner and `agent-invoice`, the
signs of the instances, the moves of `filing` into
`Providers/<partner>/Invoices`, `agent-summarized` on every message
`bookkeeping` decided, a partner keyword set and changed by hand. It puts every message back. The folders made stay. Run it with
`python -u` and without a short timeout: a check cut off puts nothing
back.

### A forward sent

`live/mailbox-agents/forwarding_send.py` lets `forwarding` send, inside
this Stalwart alone: from the test account to `books@agents.test`. Its
users show what an agent that sends needs in the mailbox service: beside
`mail.read`, `drafts` and the single right `update_message`, a grant of
`send_draft` and `list_outbox` that names the recipients, here
`books@agents.test`, and a number a day. Reading a job takes
`list_outbox`: one with `get_outbox_job` alone is refused (measured
2026-12-03). Under a grant to anyone, or to another address, the agent
ends before it drafts. The forward of the invoice that passes goes out
inline with its PDF, the one whose check is unknown is not drafted. A
`backfill` of `forwarding` beside one of `filing` runs first, as
`filing` moves mail out of the folders it looks in. The check deletes the
mail of books, the copy in sent mail, the drafts, the keywords, its users
and its token again. The outbox keeps its jobs as a record.

### A verified sender

`live/mailbox-agents/verified.py` checks a group of `categorization`
with `"sender_check": "required"`. It sends two forged mails of
CloudHost into the inbox, over SMTP as `books@agents.test` inside this
Stalwart: one with an entry of the account's server that says
`dmarc=fail`, one with an entry of another server that says
`dmarc=pass`. Stalwart keeps such entries for mail of a user signed in,
so the service names the first `fail` and skips the second, `unknown`.
Then `categorization` runs in `full` with a list of the one group,
with the field and without it. With it only the invoice that passes
gets `agent-partner-cloudhost`, without it every mail of CloudHost, the
forged among them. No model is asked. The check takes the keyword off,
deletes the two forged mails as the administrator of the live setup
and revokes its token of one day.

## A copy of a real mailbox

The agents in every stage on real mail, without a change where it came
from: `live/mailbox-agents/clone.py` copies the mail of one mailbox into
an account of its own in this Stalwart. Each copy has a name, such as
`private`, and a folder of its own, `secrets/clone/<name>/`. Its owner
names the source in `secrets/clone/<name>/source.env`, in one of two
ways.

Through a mailbox service, so every provider the service connects can
be one, IMAP, JMAP, POP3, Gmail and Microsoft alike. The owner connects
the mailbox in that service, makes a user with `mail.read` on that
account and no other right, and names it:

```
SERVICE_URL=http://127.0.0.1:38081
ACCOUNT_ID=acc_...
SERVICE_TOKEN=...
```

The script stops for a token whose user may do more than read that
account.

Over IMAP directly, for a mailbox that speaks IMAP:

```
IMAP_HOST=imap.example.org
IMAP_PORT=993
IMAP_USER=...
IMAP_PASSWORD=...
```

`IMAP_PORT` is 993 when left out. `IMAP_CA` names the CA of a server
with a certificate of its own, counted from the copy's folder. The
script reads over IMAP with implicit TLS, every folder opened read-only
with `EXAMINE` and every message fetched with `BODY.PEEK`, so not even a
message's `\Seen` changes there. This way is faster, as no service
paces it, but the password could do more than read, where the token of
a service cannot. A file that names both ways is refused, and a copy
keeps the way it began with: its record holds the ids of that source.
Then:

```
uv run python live/mailbox-agents/clone.py --name private --list-folders
uv run python live/mailbox-agents/clone.py --name private --days 30
uv run benethos-mailbox-agents --env-file containers/live/mailbox-agents/secrets/clone/private/clone.env backfill --agent categorization --days 30
uv run python live/mailbox-agents/clone.py --name private --remove
```

| Option | What it does |
|---|---|
| `--name NAME` | the copy, `clone` when left out. Lower case letters, digits and dashes, a letter first |
| `--days N`, `--days all` | the mail received in the last N days, 30 by default, or all of it |
| `--folder PATH` | only this folder and those below it, by its path from the top such as `Projects/Harbor`, the case of the names aside. Given more than once, each of them |
| `--skip-folder PATH` | not this folder, nor those below it |
| `--list-folders` | writes every folder of the source to `folders.txt` in the copy's folder, with its role, its count and whether a copy takes it, and copies nothing. `--folder` and `--skip-folder` count there |
| `--connections N` | copies over N connections at once, 1 to 4, 1 by default |
| `--target FILE` | copies into another Stalwart and service than this setup's (below) |
| `--remove` | deletes the copy |

Without `--folder` the copy takes the inbox, sent mail and the folders
without a role. Trash, junk, drafts, the archive and the folder of all
mail stay out, with the folders below them. A message keeps its date
and whether it was read, answered or flagged, no other keyword. Over
IMAP the roles come from the flags of the folders. A name such as
`Sent` or `Papierkorb` gives a role only to a folder at the top, and
only one no folder carries by its flag, so `Clients/Sent` is a folder
of its own. The views of a provider such as starred mail stay out as
well. Through a service the script reads each message
as it came with `GET .../raw`. A message the source cannot give, one
larger than the service reads say, is counted and left out.

Here it makes the account `<name>@agents.test` in Stalwart, the copy in
folders of the same names, the account in the mailbox service and a
user `<name>` with `mail.read`, `mail.write` and `drafts` on it.
`clone.env` in the copy's folder holds the settings of the agents for
it, the instance `<name>`, the stage `shadow` and the gateway of
`agent.env`, and `data/` there their state files. Every stage may run
there, the actors in `full` too: the agents send nothing.

`copied.txt` in the copy's folder records each message copied. Run
again with the same name, the script copies only what is missing: it
goes on after a run cut off, and takes the mail that came since. It is a
copy of a moment, not a mirror that follows the source. A message moved
in the source since the last run comes once more, into its new folder.
Several copies of different names may run side by side. Gmail shows a
message with several labels in several folders, and the copy then holds
it once in each.

A service reads the source at its own pace: an IMAP or POP3 account at
60 commands a minute by default, a token at 120 requests a minute
([LIMITS.md](../../../docs/mailbox-service/LIMITS.md)). A larger copy
goes faster with a higher `max_requests_per_minute` on the source's
account, or over IMAP directly. Where the service answers that it or
the mail server is busy, the script waits and asks again. Over IMAP a
connection that breaks ends the run, and the next run goes on where it
stopped. A message the copy refuses, such as one over Stalwart's size
limit, is counted and left out, and the last line names how many. Twenty
refusals in a row end the run, as for a copy that is full.

The copy and the state files are real mail. The script prints counts
alone, never a folder name, a sender or a subject. It counts the mail
of each folder first, then names every 100 messages copied the share
done, the pace and the minutes left. `setup.sh` stops while
`secrets/clone/` exists. `--remove` deletes the user, both accounts and
the copy's folder with the copy, the record, the state files and the
token of the source. In Stalwart it deletes only the account the script
made, never one of the same name it did not make, such as the live
setup's own `agents`. A copied mail carries the results of the source's
receiving servers in its header, not those of this Stalwart. The
service reads them once the copy's account names those servers in its
setting `authserv_id`, such as `.example.org` for every host below that
domain: the account's page lists the names the newest mails carry.
Without it the sender check of every copied mail is `unknown`, and
`forwarding` with `"sender_check": "required"` drafts nothing.

### Another target

`--target FILE` names another Stalwart and service for the copy, such
as a setup of the published images elsewhere. The file holds the keys
below. A key left out keeps the value of this setup, and a path counts
from the folder of the file. `STALWART_URL` and `SERVICE_URL` of a host
elsewhere take `https`: the script stops for one over plain `http`,
which would carry the passwords and the token in plain text.

| Key | This setup's value | What it names |
|---|---|---|
| `CLONE_DIR` | `secrets/clone` | where the folders of the copies are |
| `STALWART_URL` | `http://127.0.0.1:38080` | Stalwart's HTTP, for its JMAP as administrator |
| `STALWART_ADMIN` | `secrets/stalwart-admin` | a file of `name:password` of Stalwart's administrator |
| `STALWART_IMAPS_HOST`, `STALWART_IMAPS_PORT` | `127.0.0.1`, `38993` | where the script appends the copy over IMAP with TLS |
| `STALWART_CA` | `secrets/tls/ca.pem` | the CA of Stalwart's certificate, empty for the trust of the system |
| `DOMAIN` | `agents.test` | the domain of the copy's account |
| `SERVICE_URL` | `http://127.0.0.1:38081` | the service that connects the copy |
| `SERVICE_ADMIN` | `secrets/service-admin` | a file of `name:password` of its administrator, who signs in to its UI |
| `SERVICE_MAIL_HOST`, `SERVICE_IMAP_PORT`, `SERVICE_SMTP_PORT` | `mail.agents.test`, `993`, `465` | how that service reaches Stalwart |
| `AGENT_ENV` | `secrets/agent.env` | the settings whose model gateway `clone.env` takes, empty for none |

## Spans and metrics

The setup runs Jaeger, and `agent.env` sends the spans of every run
there:

```
MAILBOX_AGENTS_OTLP_ENDPOINT=http://127.0.0.1:38318
```

Its web interface is at `http://127.0.0.1:38686`: the service
`benethos-mailbox-agents`, one trace per message and process, the agent
in the tag `mailbox_agents.agent` of the process. Jaeger keeps the traces
in memory, so a restart of its container empties it. An `agent.env` made
before Jaeger was part of the setup lacks the line: add it, or run
`setup.sh`. Without the line the agents send no span.

Prometheus scrapes the metrics of a `worker`, which serves them at the
port `MAILBOX_AGENTS_METRICS_PORT` names, 38900 in `agent.env`, on every
address of this machine. `run` and `backfill` serve none: they end
before a scrape. A second worker at the same time needs the next port,
set in the shell, up to 38905, so six workers at once:

```
MAILBOX_AGENTS_METRICS_PORT=38901 uv run benethos-mailbox-agents --env-file containers/live/mailbox-agents/secrets/agent.env worker --agent counting
```

The workers run on this machine, Prometheus in a container:
`metrics-targets.sh` writes the address the containers reach this
machine at into `prometheus/targets/`, in WSL the Windows host.
`setup.sh` runs it. After a restart of WSL the address may differ: run
`sh containers/live/mailbox-agents/metrics-targets.sh` again. A firewall
of the host may have to let the port in from WSL.

Grafana at `http://127.0.0.1:38300` has Prometheus as its data source
and the dashboard Mailbox agents: messages per state, the
oldest pending, the last pass, actions, model calls with their
duration and tokens, failed steps and refused answers, per agent. It
reports nothing home and installs no plugin. Prometheus and Grafana
keep their data in the container, so a new container starts empty.
Metrics hold counts, no mail and no name of a list. The traces stay in
Jaeger's own web interface: Grafana's data source for Jaeger asks
`/api/services`, which Jaeger 2 no longer serves.

For Langfuse, the endpoint is its `/api/public/otel` over https, and a
file named in `MAILBOX_AGENTS_OTLP_HEADERS_FILE` holds the line
`Authorization=Basic ` and the base64 of its public and secret key,
joined by a colon. What a span holds:
[operation](../../../docs/mailbox-agents/concept/operation.md).

## Peers over A2A

`live/mailbox-agents/peers.py --host ADDRESS` checks the entrance for
peers over A2A behind the gateway
([peers over A2A](../../../docs/mailbox-agents/concept/a2a.md)). It
serves `categorization` with the example list `bookkeeping` on this machine at port
38470, with a token made for the run, and enters it in LiteLLM with the
master key of `secrets/gateway.env`:

```
POST /v1/agents
{"agent_name": "...", "agent_card_params": {"url": "http://ADDRESS:38470/", ...},
 "litellm_params": {"a2a_protocol_version": "1.0"},
 "static_headers": {"Authorization": "Bearer <the token>"}}
```

The gateway's container reaches the entrance at `ADDRESS`: under WSL the
address of the Windows side, the default route of the distro
(`ip route show default`). A peer then asks at `/a2a/<agent_id>` with a
key of the gateway. The check reads mail of the account and changes
none, and deletes the agents it entered at the end. Measured
2026-11-25 with LiteLLM 1.110.3 and 2026-12-24 with 1.108.34-lts: the
key of `agent.env`, which reaches the `mail-classifier` aliases and
since 2026-12-05 the two `mail-embedder` aliases only, reached the
entered agent as well. The token of the entrance is what keeps a key
out that should not ask.

### A message handed to another agent

`live/mailbox-agents/handover.py --host ADDRESS` runs the actor
`handover` behind `bookkeeping` and `summarizing`
([handover](../../../docs/mailbox-agents/concept/agent-handover.md)). A
small agent of the check, `live/mailbox-agents/agents_common/receiver.py`,
takes messages on this machine at port 38471 and is entered in LiteLLM
as in [peers over A2A](#peers-over-a2a), its agent card with one
interface over JSON-RPC in A2A 1.0: without `supportedInterfaces`
LiteLLM finds no way to reach it. A second entry points at port 38472,
where nothing answers. As the administrator of the setup the check makes
two users of its own, one with `mail.share`, whose single right
`share_attachment` a rule with `include` of `attachments` needs. The
invoice of CloudHost, whose sender check passes and which carries a PDF,
is handed on with the results, its text and a link to the PDF, which the
small agent fetches at once and once more. It reads the gateway's log
through the command of Docker that `LIVE_DOCKER` of `live/.env` names
for a word of that mail and prints only a
count. Everything it made is deleted and every keyword taken off at the
end. The workers of a check write the profile of their state as the
command line does: the results of other agents are found by it.

## Take it down

```
docker compose -f containers/live/mailbox-agents/compose.yaml --profile gpu --profile cpu --profile embed-gpu --profile embed-cpu down --volumes
```
