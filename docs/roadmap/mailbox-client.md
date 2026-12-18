# Roadmap: the Python client, `mailbox-client`

Part of the [roadmap](../ROADMAP.md). What each item means is designed
in [its concept](../mailbox-client/CONCEPT.md) and the service's, whose
section numbers the items name.

## Done

- **The Python client as a package of its own (8.2)**, decided
  2026-10-07, done: `mailbox-client`, each endpoint described once, an
  async and a sync client over it. The MCP server is built on it
- **The client covers the whole API**, decided 2026-10-09, done: the
  records in `models/` one module per resource
  ([REFACTORING.md](../REFACTORING.md) 14), each method one line made from
  its endpoint, every operation of `docs/mailbox-service/openapi.json` a method of both
  clients named like its `operationId`, held by a test. Only
  `get_linked_attachment` has none: its URL is the credential. A secret
  shown once comes as a `Secret`. The live checks administer through it
  (`live/common/admin.py`, `accounts.py`, `live/mailbox-service/register.py`)

Items of the service that reach this client as well, in
[the service's roadmap](mailbox-service.md): every operation of the API
is a method of both clients, among them threads, a link to an
attachment, the outbox, the summaries of several messages and the
connected apps of a user.
