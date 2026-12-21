# Experimental features

An experimental feature is built, tested and usable, and it may change
a lot or go away. Every change to it is named in the changelog, as any
other change is. The promise of the status lines, that a breaking
change of the API or the configuration is announced, covers the rest of
Mailbox. An experimental feature may break or go in any version.

Decided 2026-12-20: a feature may be marked experimental. Two are, the
connected apps and the cockpit of the agents. Every place that
describes one carries the same mark, which links here.

## Connected apps

An assistant such as Claude or ChatGPT is added by the address of the
MCP server alone and signs in as a person, through an authorization
server, Ory Hydra. The person allows the app in the service, and the
MCP server runs as the program `oauth`. With it come the settings
`MAILBOX_SERVICE_CONNECT_*`, the program `oauth` of the MCP server,
the production folder with connected apps and the demo with the
connector. The card of the settings page that changes these settings
carries the mark as a tag.

Described in:

- [docs/mailbox-service/CONNECT.md](mailbox-service/CONNECT.md)
- [docs/mailbox-service/concept/connect.md](mailbox-service/concept/connect.md)
- [docs/mailbox-mcp/CONCEPT.md](mailbox-mcp/CONCEPT.md)
- [docs/mailbox-service/ui/workflows.md](mailbox-service/ui/workflows.md)
- [packages/mailbox-mcp/README.md](../packages/mailbox-mcp/README.md)
- [packages/mailbox-service/README.md](../packages/mailbox-service/README.md)
- [containers/production/mailbox-service-with-mcp-connector/README.md](../containers/production/mailbox-service-with-mcp-connector/README.md)
- [containers/demo/mailbox-service-with-mcp-connector/README.md](../containers/demo/mailbox-service-with-mcp-connector/README.md)

## The cockpit of the agents

The pages `benethos-mailbox-agents cockpit` serves: what every agent
did, read-only, started by hand beside the agents.

Described in:

- [docs/mailbox-agents/concept/cockpit.md](mailbox-agents/concept/cockpit.md)
- [packages/mailbox-agents/README.md](../packages/mailbox-agents/README.md)
- [containers/production/mailbox-agents/README.md](../containers/production/mailbox-agents/README.md)

## Leaving the list

A feature that becomes regular is taken out of this file, and its marks
go, in the release that makes it regular, with a line in the
changelog.
