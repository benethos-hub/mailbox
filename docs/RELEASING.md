# Releasing

A release is its own `release/X.Y.Z` branch and pull request. The five
packages carry the same version. The MCP server pins the client and the
common package to it, the service the common package, the agents the
client and the common package.

1. `uv lock --upgrade --dry-run`. If it moves anything, run
   `uv lock --upgrade` as a commit of its own, then all checks. It stays
   inside the patch windows of the service, the MCP server and the
   agents, so it shows no new minor of a windowed package.
   `uv tree --outdated --depth 1` and the issue "Pinned versions have
   newer releases" show them. A minor is taken by hand, on its own, with
   the check its kind needs, and its window raised in every program
   that names it. A major is asked about first. A security fix past a
   window reaches nobody who installs from PyPI until a release. Check
   the other pins as well: the base images of the Dockerfiles and the images of
   `containers/live/mailbox-agents/compose.yaml`,
   `containers/pentest/mailbox-service/compose.yaml`,
   `containers/pentest/mailbox-service/compose.connect.yaml`,
   `containers/demo/mailbox-service/compose.yaml`,
   `containers/demo/mailbox-service-with-mcp-connector/compose.yaml`,
   `containers/test-authorization-server/compose.yaml` and
   `containers/production/mailbox-service-with-mcp-connector/compose.yaml`,
   with Hydra at the version the tests ran against, a newer
   tag or a new digest under the same tag, the image of Stalwart's
   command line, `cli_image` in `containers/test-mail-server/setup.sh`,
   the build backend
   `hatchling==` in the five packages' and `live/pyproject.toml`, uv
   in the Dockerfiles and as the `version` of `setup-uv` in the
   workflows, the actions of the workflows, and htmx, Bootstrap Icons
   and Swagger UI (`swagger-ui-dist`) in `assets/mailbox-service/vendor`, with
   their highest stable version on npm and not the tag `latest`. A newer
   Swagger UI replaces the copy in
   `packages/mailbox-service/src/benethos_mailbox_service/web/pages/docs/vendor/swagger-ui/`
   with the sums in its `README.md`. Each
   update is a commit of its own. The issue "Pinned
   versions have newer releases", which `freshness.yml` keeps daily, lists
   the same, but only as of its last run.
2. Set `version` in the five packages' `pyproject.toml`, the pins
   `benethos-mailbox-client==X.Y.Z` and
   `benethos-mailbox-common[paths,settings]==X.Y.Z` in the MCP server's
   and `benethos-mailbox-common[paths,settings,storage,times]==X.Y.Z` in the
   service's, `benethos-mailbox-client==X.Y.Z` and
   `benethos-mailbox-common[paths,settings,storage,times]==X.Y.Z` in the agents', then
   `uv lock` and `uv sync`. Set it as well in
   `.github/publish/mcp-registry/server.json`, there also in the
   bundle's address, in `.github/publish/mcpb/manifest.json` and in
   `containers/production/mailbox-service/.env.example`,
   `containers/production/mailbox-service-with-mcp-connector/.env.example`
   and `containers/production/mailbox-agents/.env.example`, in the example of
   `containers/live/mailbox-agents/README.md`, in the address the
   READMEs of `containers/production/mailbox-service/` and
   `containers/production/mailbox-service-with-mcp-connector/` download
   their folder from, as the tag `vX.Y.Z`, and regenerate
   `docs/mailbox-service/openapi.json`, which carries it. `test_packaging.py` names
   every such place and every version example in the documentation
   that still shows the old one.
3. Close `[Unreleased]` in `CHANGELOG.md` as `[X.Y.Z] - <date>`, in the
   same commit as step 2: `test_packaging.py` holds the version to the
   newest release the changelog names. At its foot, move the link
   `[Unreleased]` to `compare/vX.Y.Z...HEAD` and add the link
   `[X.Y.Z]`.
4. Freeze the steps of the schema new in this release: add
   `fingerprint(N)` of each old step, up to schema 26, to `RELEASED` in
   `packages/mailbox-service/tests/data/storage/test_sqlite.py`, of each
   revision to `RELEASED_REVISIONS` in
   `packages/mailbox-service/tests/data/storage/test_sql_revisions.py`.
   Add a seed of the newest of them, every table and every new column
   filled, as `schema_N.sql` in
   `packages/mailbox-service/tests/data/storage/seeds/`, and its number
   to `SEEDED` in
   `packages/mailbox-service/tests/data/storage/test_old_databases.py`.
   Those of the agents' state file likewise: each old step, up to
   schema 5, to `RELEASED` in
   `packages/mailbox-agents/tests/store/test_store_steps.py`, and of
   each revision, with `revision_fingerprint(N)`, to
   `RELEASED_REVISIONS` in
   `packages/mailbox-agents/tests/store/test_store_steps.py`.
5. Before the merge, run three live checks from the branch of the
   release against the test accounts, each once:
   `uv run python live/mailbox-service/smoke.py`, which only reads,
   `uv run python live/mailbox-service/ui.py`, the configuration UI in a
   browser, and `uv run python live/mailbox-mcp/mcp_stdio.py`, the MCP
   server over stdio. The last two start a service of their own, write
   mail, a folder and drafts and remove them again
   ([LIVE.md](LIVE.md)). The suite reaches no mail server, so these
   three show the release against real ones. A check that fails holds
   the release until it passes. **Decided 2026-12-24.**
6. After the squash merge: an annotated tag `vX.Y.Z` on `main`, pushed,
   then `gh release create vX.Y.Z --verify-tag --title X.Y.Z` with the
   changelog section as the notes. The published release starts `publish.yml`, which
   uploads the five packages to PyPI and three images to GHCR, attaches
   the Claude Desktop bundle to the release and sends the entry to the
   MCP Registry.
7. Check what shipped: the five packages on PyPI, each image's tags
   `X.Y.Z`, `X.Y` and `latest` on the same revision, the bundle
   `benethos-mailbox-mcp-X.Y.Z.mcpb` and `benethos-mailbox-mcp.mcpb` on
   the GitHub release, and the version in the MCP Registry:
   `https://registry.modelcontextprotocol.io/v0/servers?search=io.github.benethos-hub/benethos-mailbox-mcp`.
