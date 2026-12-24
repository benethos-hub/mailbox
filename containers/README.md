# <img src="../assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Containers

> **Beta, version 0.19.0.** Usable with real accounts. A breaking change
> of the API or the configuration is announced in the changelog. Stored
> data is carried forward by migrations.

The images, and the places they run in, each in a folder of its own.
Under each place, a folder per package. Each keeps its secrets in its
own `secrets/`, never versioned.

**Contents**

- [For development](#for-development)
- [The images](#the-images)
- [The agents](#the-agents)

```
containers/
  images/                        # what the CI builds and publishes
    mailbox-service/Dockerfile   # build context: the repository root
    mailbox-mcp/Dockerfile       # the MCP server over streamable HTTP
    mailbox-agents/Dockerfile    # the one image of every agent
  production/                    # in operation, the published images
    mailbox-service/             #   the service, Caddy and the MCP
                                 #   server instances, one compose project
      README.md                  #   how to set it up and run it, and
                                 #   what each file is
    mailbox-service-with-mcp-connector/
                                 #   the same with connected apps: the
                                 #   service on PostgreSQL, Ory Hydra
                                 #   and the MCP server's program
                                 #   oauth, in place of mailbox-service/
    mailbox-agents/              #   the agents, one service per agent,
                                 #   a compose project of its own
  development/                   # for development, built from the repository
    mailbox-service/
      compose.yaml               # the service, the MCP server with the
                                 #   profile mcp, ports on 127.0.0.1 only
    mailbox-agents/
      compose.yaml               # an agent against the live setup
  demo/
    mailbox-service/             # the service to try, with a mail server
                                 #   of its own, two mailboxes of
                                 #   invented mail and the MCP server
                                 #   with the profile mcp
      README.md                  #   how to start it, a tour, how to
                                 #   remove it
    mailbox-service-with-mcp-connector/
                                 # the service on PostgreSQL with Hydra
                                 #   and the MCP server's program
                                 #   oauth, behind one door for a proxy
                                 #   that ends TLS
      README.md                  #   what it needs, how to connect an
                                 #   assistant, how to remove it
  live/
    mailbox-agents/              # a mail server, a mailbox service and a
                                 #   model gateway of the agents' own,
                                 #   with a test account of invented mail
  test-mail-server/              # Stalwart as a mail server for tests
    compose.yaml                 #   ports on 127.0.0.1 only
    setup.sh                     #   makes the server anew
    README.md                    #   how to set it up and use it
  test-database/                 # PostgreSQL as the database of the
                                 #   suite against a server
    compose.yaml                 #   the port on 127.0.0.1 only
    setup.sh                     #   makes the server anew
    README.md                    #   how to set it up and run the suite
  test-authorization-server/     # Ory Hydra with a PostgreSQL of its
                                 #   own, for the live checks of
                                 #   connected apps
    compose.yaml                 #   ports on 127.0.0.1 only
    setup.sh                     #   makes the server anew
    README.md                    #   how to set it up and use it
  pentest/
    mailbox-service/             # a security test of the service:
                                 #   instances of its own on networks
                                 #   with no way out, no port, scanned
                                 #   by ZAP, nuclei and schemathesis
```

| Folder | For | Images |
|---|---|---|
| `production/mailbox-service/` | running Mailbox, without a clone of the repository | from the GitHub container registry, the version named in `.env` |
| `production/mailbox-service-with-mcp-connector/` | experimental: running Mailbox so that an assistant is added by the address of the MCP server alone, in place of `production/mailbox-service/` | from the GitHub container registry, the version named in `.env`, with PostgreSQL, Ory Hydra and Caddy |
| `development/mailbox-service/` | trying a change in a container | built from this repository |
| `demo/mailbox-service/` | trying Mailbox with invented mail, from a clone | Stalwart, the published images of the service and the MCP server (built from this repository with `MAILBOX_DEMO_SERVICE=local`) |
| `demo/mailbox-service-with-mcp-connector/` | experimental: trying the MCP server as a connector of an assistant, behind a public address | Stalwart, PostgreSQL, Ory Hydra, Caddy, the service and the MCP server built from this repository with `MAILBOX_DEMO_SERVICE=local` (without it a release that has connected apps and the MCP server's program `oauth`, the first after 0.19.0) |
| `test-mail-server/` | the adapters against a mail server of our own | Stalwart |
| `test-database/` | the storage against PostgreSQL | PostgreSQL |
| `test-authorization-server/` | the live checks of connected apps | Ory Hydra with PostgreSQL |
| `pentest/mailbox-service/` | a security test of the service, closed off | Stalwart, the mailbox service built from this repository, ZAP, nuclei, schemathesis, Ruff, Bandit and Semgrep |
| `production/mailbox-agents/` | running the agents, without a clone of the repository | from the GitHub container registry, the version named in `.env` |
| `development/mailbox-agents/` | trying a change of the agents in a container | built from this repository |
| `live/mailbox-agents/` | the agents' test account | Stalwart, the mailbox service built from this repository (a published release with `MAILBOX_LIVE_SERVICE=published`), LiteLLM with its database, llama.cpp, Jaeger, Prometheus and Grafana |

How to start and run the service and the MCP server, with `docker run`
or with compose:

- the service: [packages/mailbox-service/README.md](../packages/mailbox-service/README.md#container)
- the MCP server: [packages/mailbox-mcp/README.md](../packages/mailbox-mcp/README.md#container)

## For development

`development/mailbox-service/compose.yaml` builds both images from the
repository. The first start, in `development/mailbox-service/`:

```sh
docker compose build
mkdir -p secrets && chmod 700 secrets
docker run --rm benethos-mailbox-service:local keys generate > secrets/master_key
chmod 400 secrets/master_key
sudo chown 10001 secrets/master_key             # Linux: the container user reads it
docker compose run --rm mailbox-service keys init
docker compose run --rm mailbox-service users create-admin
docker compose up -d
```

The master key lives in
`development/mailbox-service/secrets/master_key`. The MCP server
starts with `docker compose --profile mcp up -d`. It needs
`MAILBOX_SERVICE_TOKEN` and `MAILBOX_MCP_BEARER_TOKEN` and does not
start without them. Compose reads these variables from the environment
or from an `.env` beside the file, not versioned:

| Variable | Default | What it is |
|---|---|---|
| `MAILBOX_SERVICE_HOST_PORT` | `8080` | the service's port on the host, on `127.0.0.1` |
| `MAILBOX_SERVICE_LOG_LEVEL`, `MAILBOX_SERVICE_SYNC_INTERVAL` | `INFO`, `300` | settings of the service, taken at the first start of its volume, changed on the page Settings after that ([where a setting changes](../packages/mailbox-service/README.md#where-a-setting-changes)) |
| `MAILBOX_MCP_HOST_PORT` | `8000` | the MCP server's port on the host, on `127.0.0.1` |
| `MAILBOX_SERVICE_TOKEN` | | the API token of the user the MCP server acts as, made in the UI. The MCP server reads it under the same name. |
| `MAILBOX_MCP_BEARER_TOKEN` | | what the MCP server's own clients must send |
| `MAILBOX_MCP_ALLOWED_HOSTS` | `127.0.0.1:<port>,localhost:<port>` | the Host values its clients use |
| `MAILBOX_MCP_LOG_LEVEL` | `INFO` | the MCP server's log level |

## The images

`ghcr.io/benethos-hub/benethos-mailbox-service`,
`ghcr.io/benethos-hub/benethos-mailbox-mcp` and
`ghcr.io/benethos-hub/benethos-mailbox-agents`, for `linux/amd64` and
`linux/arm64`, built by `.github/workflows/publish.yml` with the same
version as the PyPI packages:

| Event | Tags |
|---|---|
| release `v1.2.3` | `1.2.3`, `1.2`, `latest` |
| release marked as a pre-release | its version only |
| started by hand on `main` (Actions, Publish, Run workflow) | `edge` |

- The service image holds the service, with the driver of PostgreSQL
  (its extra `postgres`), and the common package, the MCP
  image the MCP server, the client and the common package, the agents'
  image the agents, with the driver of PostgreSQL (their extra
  `postgres`), the client and the common package. Each is installed
  from `uv.lock` without the development tools.
- All three build on `python:3.15-slim` and take `uv` from its image,
  each named by its tag and the digest of that tag. Dependabot raises
  them, also for a new build under the same tag.
- They run as uid 10001, the user `mailbox` in the images of the service
  and the MCP server and `agent` in the agents' image. The Dockerfiles
  name it by its id, so that a host or an orchestrator can see it is not
  root. The
  compose files of `development/` and `production/` add a read-only root
  file system, no capabilities and `no-new-privileges`, to Caddy as
  well, which keeps only `NET_BIND_SERVICE` for its ports 80 and 443.
  PostgreSQL of the profile `postgres` in `production/mailbox-service/`
  and both PostgreSQL of `production/mailbox-service-with-mcp-connector/`
  have `no-new-privileges` alone. The test mail server, the test
  database and the test authorization server run without these. The CI checks each of
  them, and that every compose file here publishes its ports on the
  loopback address only, Caddy's 80 and 443 aside. The security test's
  publishes none, which `tests/test_containers.py` holds.
- The images read no settings file. The settings of the service that
  change while it runs are taken from the environment at its first
  start alone, and kept in its database after that
  ([where a setting changes](../packages/mailbox-service/README.md#where-a-setting-changes)).
- The MCP server attaches a file by its path only from the folders
  mounted read-only and named in `MAILBOX_MCP_ATTACH_DIRS`, comma
  separated, each a folder of its own with only what may leave, as the
  commented lines in
  `production/mailbox-service/compose.override.yaml.example` show.
- The service and the MCP server have a health check: the service on
  `GET /health`, the MCP server on its port.
- The compose files of `development/` and `production/` cap the log Docker
  keeps of each container at 5 files of 10 MB, the oldest dropped first
  (`x-logging`, and in `mcp.yaml` on the service itself). The test mail
  server, the test database and the test authorization server keep
  Docker's default. To keep more,
  raise `max-size` or `max-file`. To keep the log elsewhere, replace the
  driver, for example with `journald`, and read it with `journalctl
  CONTAINER_NAME=<name>`.
- The compose files of `development/mailbox-service/`, of `production/`
  and of the two demos give the container of the service 2 GiB of memory
  at most and each container of the MCP server 1 GiB, without swap
  (`mem_limit`, `memswap_limit`). They give the service 100 seconds to
  stop (`stop_grace_period`). What a run measured and how to raise a
  limit: [SIZING.md](../docs/mailbox-service/SIZING.md).

Built from the repository root:

```sh
docker build -f containers/images/mailbox-service/Dockerfile -t benethos-mailbox-service:local .
docker build -f containers/images/mailbox-mcp/Dockerfile -t benethos-mailbox-mcp:local .
```

The build of the service warns `SecretsUsedInArgOrEnv` for
`MAILBOX_SERVICE_KEY_PROVIDER` and `MAILBOX_SERVICE_KEY_FILE`. Docker's
check reads the names of variables alone, and both contain `KEY`. They
hold no secret: one says that the master key is a file, the other where
the file is mounted. The key itself never enters the image, it is
mounted as a secret when the container starts. The warning is left as
it is.

`ci.yml` builds all three on every pull request and every push to `main`,
for arm64 as well. It checks that every
compose file here keeps every port on the loopback address, all but
Caddy's 80 and 443. These are the files of `development/` and
`production/`, production with the instances of its example override
file, and those of `test-database/`, `test-mail-server/`,
`test-authorization-server/`, `live/mailbox-agents/` and both demos.
The agents' files of `development/` and `production/` have a step of
their own, and the security test's publishes no port at all. It also starts the
service until its health check reports healthy, and the MCP server's
image four times: for its version, once for each of its programs
`passthrough` and `oauth`, whose tools must be as many as the record of
each names, and as a catalogue (`MAILBOX_MCP_CATALOGUE=true`, over stdio), whose tools
must be as many as `docs/mailbox-mcp/mcp-tools-token.json` names. Its job `dockerfile-lint` reads every
Dockerfile with hadolint, and what that finds goes to Security, Code
scanning.

## The agents

The agents have their own folder under each place, and compose projects
of their own, so they reach the service only over REST and may run on
another machine:

| Folder | Ports | Compose project |
|---|---|---|
| `production/mailbox-agents/` | metrics on 9470 to 9475, 9477 and 9478, the cockpit on 9476, 127.0.0.1 | `benethos-mailbox-agents` |
| `development/mailbox-agents/` | metrics on 9480 and 9482, the cockpit on 9490, 127.0.0.1 | `benethos-mailbox-agents-dev` |
| `live/mailbox-agents/` | 38080, 38081, 38090, 38300, 38318, 38400, 38465, 38686, 38993, 127.0.0.1 | `mailbox-agents-live` |

Each has its own volumes, so a trial in `development/` never reaches the
state of an installation in `production/`, and nothing in
`development/` reaches a real mailbox. How to set them up:
[production/mailbox-agents/README.md](production/mailbox-agents/README.md)
and [live/mailbox-agents/README.md](live/mailbox-agents/README.md).

For development, against the test account of the live setup:

```sh
sh containers/live/mailbox-agents/setup.sh    # once: the test account
cd containers/development/mailbox-agents
docker compose up -d --build                  # the agent counting
docker compose exec counting benethos-mailbox-agents report --agent counting
docker compose down -v                        # stop, and forget the volumes
```

An agent that asks a model reaches the gateway by its name on the live
network: `MAILBOX_AGENTS_GATEWAY_URL=http://gateway:4000/v1` in an `.env`
beside `development/mailbox-agents/compose.yaml`, which is not versioned.
The key and the model come from `agent.env`, and the `.env` may override
them.

The image `ghcr.io/benethos-hub/benethos-mailbox-agents` is built from
the repository root:

```sh
docker build -f containers/images/mailbox-agents/Dockerfile -t benethos-mailbox-agents:local .
docker run --rm benethos-mailbox-agents:local --version
```

It runs as uid 10001, keeps the state file in the volume `/data`, serves
metrics on 9464 and holds no secret. A container runs one agent, named in
its command: `worker --agent <name>`. Its health check is
`benethos-mailbox-agents health --agent <name>`, set per service in
compose.
