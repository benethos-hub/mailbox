# Roadmap: the repository, what belongs to no package

Part of the [roadmap](../ROADMAP.md). What each item means is designed
in the service's [concept](../mailbox-service/CONCEPT.md), whose section
numbers the items name.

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
- **Connected apps in operation (7.9, 8.1)**, done 2026-12-19:
  `containers/production/mailbox-service-with-mcp-connector/` runs the
  published images with the service on PostgreSQL, Ory Hydra with a
  PostgreSQL of its own and its janitor, Caddy, and the MCP server's
  program `oauth`, in place of `containers/production/mailbox-service/`
- **The agents in operation**, done in 0.12.0:
  `containers/production/mailbox-agents/` runs the published image of
  the agents, a service for each agent, each with its own settings,
  secrets and state ([the agents' roadmap](mailbox-agents.md))
- **A security test of the service**, done 2026-12-04:
  `containers/pentest/mailbox-service/` makes four instances of the
  service, each with a Stalwart of its own, on networks with no way
  out. ZAP, nuclei and schemathesis scan them side by side, and Ruff,
  Bandit and Semgrep read the tracked code. The reports stay local
  ([its README](../../containers/pentest/mailbox-service/README.md))
- **The security test sees more**, done 2026-12-06: the mail server of
  each instance refuses every recipient outside its test domain, and
  `run.sh` checks it before the scans and the queue and the way out
  after them. `rights.py` calls every operation that takes a right as a
  user with one right before the scans. The instances hold more mail,
  a waiting send, a link, a role and a second user, and schemathesis
  and ZAP's API scan reach them by their ids, while the deleting
  operations keep invented ones
- **ZAP's API scan on an instance of its own**, done 2026-12-14: the
  scan of the UI with the administrator's session revokes tokens and
  removes accounts, so ZAP's API scan as the administrator runs on a
  fifth instance, `admin-zap`. It starts once `/v1/me` takes the
  administrator's token, and a scan that did not run stands in
  `summary.txt` and fails the run
- **schemathesis without its files**, done 2026-12-14: where `ids.py`
  cannot write the settings and the document schemathesis reads, no
  caller of it runs, each stands in `summary.txt` with the reason and
  the instance fails. Before, the instance ended there without a
  summary
- **The security test reaches connected apps**, done 2026-12-23: a
  sixth instance, `connect`, with Ory Hydra and a PostgreSQL for Hydra
  and the service. Two invented apps are connected there, the rights
  check runs on it as well, schemathesis calls every operation as
  the administrator, and ZAP's scan of the UI meets the pages of an app's
  sign-in. A scan that did not reach the consent fails the instance
- **A demo to try**, done 2026-12-15: `containers/demo/mailbox-service/`
  makes the service with a Stalwart of its own, two mailboxes of
  invented mail on `demo.test`, a user `guest` that reads one of them,
  and the MCP server as a profile. The UI listens on `127.0.0.1:37080`,
  the MCP server on `127.0.0.1:37000`. The demo shares the provisioning
  of the security test, and each setup proves that no mail leaves its
  mail server ([its README](../../containers/demo/mailbox-service/README.md))
- **A demo with the connector**, done 2026-12-19:
  `containers/demo/mailbox-service-with-mcp-connector/` makes the
  service on PostgreSQL with Ory Hydra, the MCP server's program
  `oauth` and the two mailboxes of invented mail, behind one door on
  `127.0.0.1:37443` for a proxy that ends TLS for a public address.
  Only the MCP server, Hydra's public paths and the UI are routed. The
  setup checks itself through the door, and tests hold it to its
  ports, mounts, mail and routes
  ([its README](../../containers/demo/mailbox-service-with-mcp-connector/README.md))
- **Patch windows on the dependencies**, done 2026-12-19: every runtime
  dependency of the service, the MCP server and the agents is a patch
  window at the locked version, `~=x.y.z`, but for the exceptions
  `tests/test_dependency_windows.py` names. A patch arrives by itself,
  a minor with a release. The client and the common package keep floors.
  Dependabot groups the patches of the windowed packages and proposes a
  minor of one alone, `tests/test_dependency_windows.py` holds both
- **Two reviews of the whole repository**, done 2026-12-22 and
  2026-12-24: every package read for security, bugs, tests, documents
  and refactoring, each finding checked in the code before it was
  built. The first in two passes, #799 to #811, the second by strands,
  #827 to #843

## Open

Each planned in the concept:

- the integration job against the test mail server in the CI (10)
