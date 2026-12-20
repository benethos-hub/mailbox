# <img src="../../../assets/mailbox-agents/brand/icon.svg" alt="" height="36" align="absmiddle"> Mailbox Agents in operation

The published image, one container per agent, each started by its profile.
This folder is all it needs, no clone of the repository.

**Contents**

- [Set it up](#set-it-up)
- [The cockpit](#the-cockpit)
- [On PostgreSQL](#on-postgresql)
- [Update](#update)
- [What is where](#what-is-where)

## Set it up

1. Copy `.env.example` to `.env` and name the version, best with the
   digest of the release behind it, as `.env.example` says.
2. For each agent you run, copy `agents/<name>/.env.example` to
   `agents/<name>/.env` and fill it in. `categorization` also needs
   `agents/categorization/categorization.json`, its groups, made after
   `categorization.example.json`, and `inquiries` needs
   `agents/inquiries/inquiries.json`, its sender domains and phrases, made
   after `inquiries.example.json`, and `filing` needs
   `agents/filing/filing.json`, its rules, made after
   `filing.example.json`, and `forwarding` needs
   `agents/forwarding/forwarding.json`, made after
   `forwarding.example.json`, and `handover` needs
   `agents/handover/handover.json`, made after `handover.example.json`.
   `summarizing` needs no file beside its `.env`. `counting`, `filing`
   and `forwarding` ask no model and have no `gateway_key`. `handover`
   asks none either, but reaches the other agents through the gateway
   with a `gateway_key` of its own, and reads the results of the agents
   whose volumes `compose.yaml` mounts read-only into it. `categorization` asks one only when a group or category of its list
   has a topic, or a category names the recognizer `invoice`: then it needs the gateway settings in its `.env`, as
   `agents/categorization/.env.example` shows, and a `gateway_key`. A
   list with `alike` also needs `MAILBOX_AGENTS_EMBEDDING_MODEL`, the
   embedding model at the same gateway.
3. Put the agent's secrets into `secrets/<name>/`, one file each,
   readable by the container's user (uid 10001) and nobody else:

   ```sh
   mkdir -p secrets/categorization
   printf '%s' "<token of the agent's user>" > secrets/categorization/service_token
   printf '%s' "<the agent's gateway key>" > secrets/categorization/gateway_key
   chmod 400 secrets/categorization/* && sudo chown -R 10001 secrets/categorization
   ```

   Each agent has a user of its own in the mailbox service, with
   `mail.read` and `mail.write` on the accounts it works on and nothing
   else, `counting` with `mail.read` alone, `forwarding` with `mail.read`
   and `drafts`, never `mail.write`, and for a list with `send` the single
   rights `update_message`, `send_draft` and `list_outbox`, the last two in
   a grant that names its recipients and a number a day, `handover` with
   `mail.read` and the single right `update_message`, and for a rule that
   includes `attachments` also `share_attachment`, and each that
   asks a model or reaches another agent a key of its own at the gateway. See
   [mailbox-service.md](../../../docs/mailbox-agents/concept/mailbox-service.md)
   and [model-gateway.md](../../../docs/mailbox-agents/concept/model-gateway.md).
   The mailbox service has to fit the agents' version: before 1.0 their
   minor version, from 1.0 their major version and a minor version no
   older than theirs. `status` names whether it matches. An
   agent refuses any other and ends with exit code 2.
4. Start the agents, first `counting`, which changes nothing, to see the
   deployment work:

   ```sh
   docker compose --profile counting up -d
   docker compose exec counting benethos-mailbox-agents report --agent counting --limit 5
   docker compose --profile categorization up -d
   ```

Every agent starts in the stage its `.env` names, `shadow` in the
template. Review what it would have done with `report` before you change
its stage.

## The cockpit

> **Experimental:** it may change a lot or go away. [What that means](../../../docs/EXPERIMENTAL.md).

A read-only page of what every agent did, read from the state files,
started by hand and never again by itself
([cockpit.md](../../../docs/mailbox-agents/concept/cockpit.md)). It
reads the volume of each agent read-only and changes nothing. It is a
small tool that may change or go away in any release.

1. Copy `cockpit/.env.example` to `cockpit/.env`.
2. Put its secret into `secrets/cockpit/`. Whoever holds it signs in and
   sees everything the state files hold, quotes of mail among it:

   ```sh
   mkdir -p secrets/cockpit
   openssl rand -base64 32 | tr -d '\n' > secrets/cockpit/cockpit_secret
   chmod 400 secrets/cockpit/* && sudo chown -R 10001 secrets/cockpit
   ```

3. For subject and sender beside the ids, give it a user of its own in
   the mailbox service with `mail.read` alone, its token as
   `secrets/cockpit/service_token`, and the two lines of
   `cockpit/.env.example` for it. Without them it shows the ids.
4. Start it, open `http://127.0.0.1:9476`, and stop it when you are done:

   ```sh
   docker compose --profile cockpit up -d cockpit
   docker compose --profile cockpit stop cockpit
   ```

It may start before an agent has run: the agent still writes to its
volume (measured on 2026-11-27), and the cockpit shows no state file for
it until then. It shows an agent as `healthy`, `silent` or `stopped`, as `no profile
yet` before it wrote its profile, and as `unreadable` when its state
cannot be read. One
killed without a clean stop reads as running until the window of its
health has passed, then as `silent`.

## On PostgreSQL

The state of an agent can lie in a database of its own on a PostgreSQL
server of yours, version 19 or newer, in place of its volume: one
database and one role for each agent and instance
([state.md](../../../docs/mailbox-agents/concept/state.md)). This
compose file brings no server, as it brings no mailbox service.

1. Put the password of the role into `secrets/<agent>/database_password`,
   readable by uid 10001 alone as the token is, and the lines of
   `agents/<agent>/.env.example` under "On PostgreSQL" into its `.env`.
   `MAILBOX_AGENTS_PROMPT_RETENTION_DAYS` stays `0`: the text of a model
   call is never kept on a server.
2. Make the role and the database of the agent. `storage provision`
   prints what an administrator of the server runs once, with the
   names `agent_<agent>`, or those of `MAILBOX_AGENTS_DATABASE_URL`
   when its `.env` names one, and once per server the read role
   `agents_read` and the role of the cockpit `agents_cockpit`:

   ```sh
   docker compose --profile counting run --rm --no-deps counting storage provision --agent counting
   ```

   With `--apply --admin-url postgresql://<admin>@<host>:<port>/postgres
   --admin-password-file /run/secrets/database_admin_password` it runs
   them itself and sets the password of step 1 for the role. Put the
   file of the administrator into `secrets/<agent>/` for that one call,
   and take it out again after it.
3. An agent that ran on its volume moves its state over. Stop it, check
   that every value fits, move it, and start it on the database:

   ```sh
   docker compose --profile counting stop counting
   docker compose --profile counting run --rm --no-deps counting storage move --agent counting --check
   docker compose --profile counting run --rm --no-deps counting storage move --agent counting
   docker compose --profile counting up -d
   ```

   The move compares every table on both sides and leaves the volume as
   it was. `MAILBOX_AGENTS_STORAGE=postgres` must be in the `.env` for
   the start, not for the move. Once the agent runs on the database,
   rename the file on the volume, so that the cockpit no longer shows it
   as a stopped agent beside the running one:

   ```sh
   docker compose --profile counting run --rm --no-deps --entrypoint mv counting /data/counting.db /data/counting.db.moved
   ```

At each start the agent closes its database to every other role of the
server and gives the read to the roles `MAILBOX_AGENTS_DATABASE_READERS`
names, `agents_read` for the cockpit. From a role it no longer names it
takes `CONNECT`, which shuts it out, where its role owns the database. `status` and `paths` say where the state lies, and
`health` reads it there.

For the cockpit, give `agents_cockpit` a password as the administrator,
put it into `secrets/cockpit/database_password`, and name the server in
`cockpit/.env`, as `cockpit/.env.example` shows. It finds every
database whose agent gives `agents_read` the read, and shows the state
files of the volumes beside them.

The volume of an agent on a server holds no state but the file it
moved, renamed. Back up each
database on its own, with `pg_dump --format=custom` as its role or as
the administrator, and keep the dumps as you keep the volumes.

## Update

Change `MAILBOX_VERSION` in `.env`, then:

```sh
docker compose --profile categorization pull
docker compose --profile categorization up -d
```

Update the mailbox service to the same version at the same time: before
1.0 an agent stops at a service of another minor version.

A new version may bring a new migration of the state file. It runs on the
first start and is never taken back, so keep a copy of the volume before
an update you may want to undo.

## What is where

| What | Where |
|---|---|
| the state file of an agent | the volume `<agent>-data`, `awaiting-reply-data` for `awaiting_reply`, `/data/<agent>.db` |
| its settings | `agents/<agent>/.env` |
| its token and key | `secrets/<agent>/`, mounted read-only at `/run/secrets` |
| its metrics | `127.0.0.1:947x/metrics`, the port in `.env` |
| its log | `docker compose logs <agent>`, five files of 10 MB at most |
| the cockpit | `127.0.0.1:9476`, its settings in `cockpit/.env`, its secret in `secrets/cockpit/` |
