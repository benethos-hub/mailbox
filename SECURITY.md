# Security

Mailbox holds access to people's mailboxes: their credentials, their
mail and the right to send in their name. Reports of weaknesses are very
welcome.

## Reporting a vulnerability

Please do **not** open a public issue. Report it privately through
GitHub: on this repository, **Security → Report a vulnerability**
(<https://github.com/benethos-hub/mailbox/security/advisories/new>).

Helpful in a report:

- what an attacker can reach or do, and from where (the network, a token
  with which rights, a mail that arrives, the configuration UI)
- the steps or a request that shows it, and the version or commit
- no real credentials, tokens or mail content: redact them.

Please give time for a fix before publishing details. The advisory can
name you, if you like.

## Versions

The project is beta. Fixes go into the latest release and `main`
only. Older versions do not get them.

## What counts

For example: reading or changing mail beyond a token's rights, getting
at stored credentials or the master key, secrets in logs or responses,
sending in someone's name, bypassing the send limits, cross-site attacks
on the configuration UI, a mail that makes the MCP server act against
its user (prompt injection) beyond what CONCEPT 7.7 already describes,
and anything that reaches other hosts through autodiscovery.

The design of these protections is in
[docs/mailbox-service/CONCEPT.md](docs/mailbox-service/CONCEPT.md), section 7. Every rate limit, and how
the limits work together, is in [docs/mailbox-service/LIMITS.md](docs/mailbox-service/LIMITS.md).

CodeQL reads the code and the workflows on every change and once a week,
with GitHub's security and quality queries, and hadolint reads the
Dockerfiles on every change, both through workflows of the benethos-hub
organisation. Their findings are under **Security → Code scanning**. A
security test of our own runs by hand: ZAP, nuclei and schemathesis
against instances of the service on networks with no way out, and Ruff,
Bandit and Semgrep over the code
([containers/pentest/mailbox-service/](containers/pentest/mailbox-service/README.md)). Every
version in the lockfile and every lowest version the
project allows is checked for known vulnerabilities in CI, and the daily
freshness check reports what is newer.
