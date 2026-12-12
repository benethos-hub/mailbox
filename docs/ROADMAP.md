# Roadmap

> **Beta, version 0.15.2.** Usable with real accounts. A breaking change
> of the API or the configuration is announced in the changelog. Stored
> data is carried forward by migrations.

Mailbox was built in phases up to phase 5a, and since then the work is
kept per package. What each item means is designed in the concept of its
package: [the service's](mailbox-service/CONCEPT.md), whose section
numbers the items name, and [the agents'](mailbox-agents/CONCEPT.md).

| Phase | Topic | State |
|---|---|---|
| [0](roadmap/phases.md#phase-0--skeleton) | Skeleton | **done** |
| [1a](roadmap/phases.md#phase-1a--users-rights-storage-backup) | Users, rights, storage, backup | **done** |
| [1b](roadmap/phases.md#phase-1b--imap-reading-and-autodiscovery) | IMAP reading and autodiscovery | **done** |
| [1c](roadmap/phases.md#phase-1c--stable-ids-and-sync-worker) | Stable ids and sync worker | **done** |
| [2](roadmap/phases.md#phase-2--writing-and-sending) | Writing and sending | **done** |
| [3](roadmap/phases.md#phase-3--mcp-server-and-container) | MCP server and container | **done** |
| [4](roadmap/phases.md#phase-4--change-feed-and-webhooks) | Change feed and webhooks | **done** |
| [4a](roadmap/phases.md#phase-4a--password-sign-in) | Password sign-in | **done** |
| [4b](roadmap/phases.md#phase-4b--ui-rework) | UI rework | **done** |
| [4c](roadmap/phases.md#phase-4c--api-users) | API users | **done** |
| [5a](roadmap/phases.md#phase-5a--one-way-to-operate-every-mailbox) | One way to operate every mailbox | **done** |

| Package | Topic | State |
|---|---|---|
| [mailbox-service](roadmap/mailbox-service.md) | The service: providers, API, storage, UI, operation | **in progress** |
| [mailbox-mcp](roadmap/mailbox-mcp.md) | The MCP server | nothing open |
| [mailbox-client](roadmap/mailbox-client.md) | The Python client | nothing open |
| [mailbox-common](roadmap/mailbox-common.md) | The common package | nothing open |
| [mailbox-agents](roadmap/mailbox-agents.md) | The agents, alpha | **in progress** |
| [Repository](roadmap/repository.md) | What belongs to no package: containers, CI, publishing, the security test | **in progress** |

Undecided ideas wait in [IDEAS.md](IDEAS.md) until they are designed.

The items of each closed phase and of each package are in [roadmap/](roadmap/).

## Keeping this file current

A new item goes into the file of its package under `docs/roadmap/`, with
the section of the concept that designs it, and moves from `## Open` to
`## Done` in the same commit that finishes it. An item of several
packages stays whole in the file of the package that carries it, and
the others name it in a line with a link. What belongs to no package
goes into `repository.md`. An item without a design goes into the
concept of its package first. Change the state column when a package
gets its first open item or its last one is done.
