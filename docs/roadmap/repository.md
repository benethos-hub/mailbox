# Roadmap: the repository, what belongs to no package

Part of the [roadmap](../ROADMAP.md). What each item means is designed in the service's [concept](../mailbox-service/CONCEPT.md), whose section numbers the items name.

## Done

- **Containers in operation (8.1)**, decided 2026-10-06, done:
  `containers/production/mailbox-service/` runs the published images with a fixed
  version, Caddy for HTTPS as a profile, `setup.sh` for the first start.
  The MCP server runs with each client, an instance per client. `containers/` holds `images/`, and `development/`,
  `production/`, `live/` and `test-mail-server/` each with its own `secrets/`
- **MCP server instances and certificates in operation (8.1)**, decided
  2026-10-06, done: instances beside the service from the template
  `mcp.yaml` with the profile `mcp`, reached on `127.0.0.1` or through a
  route of Caddy each. `MAILBOX_TLS` picks Let's Encrypt, Caddy's CA or
  a certificate of your own

## Open

Each planned in the concept:

- the integration job against the test mail server in the CI (10)
