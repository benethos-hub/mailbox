# Roadmap: the common package, `mailbox-common`

Part of the [roadmap](../ROADMAP.md). What each item means is designed
in [its architecture](../mailbox-common/ARCHITECTURE.md).

## Done

- **A fourth package, `mailbox-common` ([REFACTORING.md](../REFACTORING.md)
  15)**, decided 2026-10-09, done: what the service and the MCP server
  both need, held once. The MCP server's log is the service's, with
  colours and masking. It holds the settings base of both,
  the client answers records for messages, and a test holds every
  package boundary to named records ([REFACTORING.md](../REFACTORING.md)
  16)

The storage on SQLAlchemy Core in
[the service's roadmap](mailbox-service.md) and the state of the agents
on PostgreSQL in [theirs](mailbox-agents.md) stand on its group
`storage`, added in 0.12.0.

The times of the service's UI in the person's zone in
[the service's roadmap](mailbox-service.md) and the days of the agents'
cockpit in the owner's zone in [theirs](mailbox-agents.md) stand on its
group `times`, added in 0.16.0.
