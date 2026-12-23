# Roadmap: the MCP server, `mailbox-mcp`

Part of the [roadmap](../ROADMAP.md). What each item means is designed
in [its concept](../mailbox-mcp/CONCEPT.md) and the service's, whose
section numbers the items name.

## Done

- **The MCP server in the MCP Registry and as a Claude Desktop
  extension (8)**, decided 2026-10-10, done: the entry
  `io.github.benethos-hub/benethos-mailbox-mcp` names the PyPI package
  and the extension `benethos-mailbox-mcp.mcpb`, which every release
  carries. Both ask for the token alone, the address and plain http
  are optional. `.github/publish/` holds the entry and the manifest,
  each held by a test. `publish.yml` builds the extension after the
  PyPI upload and publishes the entry last
- **The mail tools close their gaps to the API**, decided 2026-10-12,
  done: labels and keywords added and taken off (the API gained
  `add_`/`remove_` lists), a reply without the quote and a forward as a
  file, `reply_to`, attachments as base64 and of other mail (the API
  gained `attachments_from`), the tool `update_folder`, and how each
  account fares in `list_accounts` (the API's `/v1/me` gained it)
- **The MCP server follows its token's rights while it runs (7.5)**,
  decided 2026-10-16, done: it asks `/v1/me` every
  `MAILBOX_MCP_RIGHTS_SECONDS` and sends `notifications/tools/list_changed`
- **The MCP tool `server_status`, always offered (7.5, 8)**, decided
  2026-10-29, done: the server's version, transport, Python, MCP library
  and uptime, with `details` the service as the server last saw it, its
  version from `/health`. Live-checked in `live/mailbox-mcp/mcp_stdio.py` and
  `live/mailbox-mcp/mcp_http.py`
- **A catalogue of the MCP server's tools without a service (8)**,
  decided 2026-11-09, done: `MAILBOX_MCP_CATALOGUE=true` lists every
  tool and refuses every call but `server_status`, and `--list-tools`
  prints the tools as a client lists them, kept in
  `docs/mailbox-mcp/mcp-tools-token.json`, since the three programs one
  record for each
- **The MCP server reads its tokens from files as well**, done
  2026-11-23: `MAILBOX_SERVICE_TOKEN_FILE` and
  `MAILBOX_MCP_BEARER_TOKEN_FILE`, such as a container secret, in place
  of the token itself
- **The container image in the MCP Registry (8)**, decided 2026-11-30,
  done: the entry names `ghcr.io/benethos-hub/benethos-mailbox-mcp` as
  its third package, started with `docker run` over stdio, read-only and
  without capabilities
- **A new file by its path or URL in the MCP server**, done 2026-12-01:
  `source` in place of `data` in the `attachments` of `create_draft`,
  `update_draft` and `send_message`, read from the folders of
  `MAILBOX_MCP_ATTACH_DIRS` or fetched below an address of
  `MAILBOX_MCP_ATTACH_URLS`, both off unless set, both of the program
  `token` since the three programs
  ([CONCEPT 8](../mailbox-mcp/CONCEPT.md)). A file without
  `content_type` takes the type of its name's ending. Live-checked in
  `live/mailbox-mcp/mcp_stdio.py`
- **One MCP server for several users, each with their own API token
  (8)**, decided 2026-12-18, done: `MAILBOX_MCP_CALLERS=passthrough`,
  over HTTP. Each client's bearer is an API token of the service, the
  server calls the service with it and offers each the tools its user
  may use. Kept by the token's digest, a refused token remembered for
  15 minutes, the clients of one user told when its tools change.
  `fixed` stays the default
- **Users who sign in through an app (8)**, decided 2026-12-18, done:
  `MAILBOX_MCP_CALLERS=oauth` with `MAILBOX_MCP_PUBLIC_URL` and
  `MAILBOX_MCP_AUTHORIZATION_SERVER`. The `401` and the document of the
  protected resource name where to sign in, only a token made for this
  server's address gets in, and a renewed token goes on in its session.
  Checked live with the MCP SDK's own client against a test
  authorization server of our own (`live/mailbox-mcp/mcp_oauth.py`).
  In operation with the service:
  [CONNECT.md](../mailbox-service/CONNECT.md)
- **Three programs in one package (8)**, decided 2026-12-21, done:
  `token`, `passthrough` and `oauth`, named by the first argument, in
  place of `MAILBOX_MCP_CALLERS`. The bare command stays `token`. Each
  has its own settings, its own start and its own settings template,
  and a setting of another program stops the start by its name. The
  modules sit in folders by subject
- **A file to attach fetched per caller (8)**, decided 2026-12-21,
  done: in `passthrough` and `oauth` a tool attaches a file by its URL
  below the addresses the service names for the caller in `/v1/me`,
  the setting `attach_urls` and the user's own, never by a path.
  `MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE` and
  `MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER` cap the files fetched at once
  ([the service's part](mailbox-service.md))
- **An attachment as the file itself (8)**, decided 2026-12-23, done:
  `get_attachment` with `as_file` hands over an attachment of any type
  as an embedded resource, up to 20 MiB or the bound
  `MAILBOX_MCP_AS_FILE_BYTES` names, one at a time, under a name and a
  type the server chooses

Items of the service that reach this server as well, in
[the service's roadmap](mailbox-service.md): threads, a link to an
attachment, the sender check, the outbox, the summaries of several
messages and where a file to attach may be fetched from, per caller.
