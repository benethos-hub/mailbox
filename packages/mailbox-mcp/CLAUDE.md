# Working guidelines for the MCP server

The rules that hold for `mailbox-mcp` alone. The rules for the whole
repository, the golden rules among them, are in the
[CLAUDE.md of the root](../../CLAUDE.md): read it first.

## A REST client

The MCP server is a REST client (golden rule 6). It reaches mail only
through the REST API, with the client package `mailbox-client`, in
packages that cannot see the service. Anything the MCP server needs
that the API lacks is added to the API first.

## Its tools

`docs/mailbox-mcp/mcp-tools.json` holds the MCP server's tools as a
client of the token program lists them (golden rule 4), and
`docs/mailbox-mcp/mcp-tools-per-caller.json` as a client of
`passthrough` and `oauth` lists them, which take a file to attach by a
URL alone. After any change to a tool, regenerate both with
`uv run benethos-mailbox-mcp --list-tools > docs/mailbox-mcp/mcp-tools.json`
and
`uv run benethos-mailbox-mcp passthrough --list-tools > docs/mailbox-mcp/mcp-tools-per-caller.json`
and review the diff of their descriptions like code. The words of the
programs per caller stand in `BY_URL` of `tools/compose.py`. Then write the sizes
of the definitions anew with
`uv run python scripts/mailbox-mcp/sync_tool_sizes.py`, the table of
`docs/mailbox-mcp/TOOL-SIZES.md` and the total in the README, which
`tests/test_tool_sizes.py` holds.

## Writing a tool description

A description briefs the model that calls the tool, and it travels with
every request. It holds what changes the caller's decision, and nothing
else. The rules, set on 2026-11-30:

- The first sentence starts with a verb and names what the tool acts
  on. The bundle manifest shows this sentence alone, so it has to stand
  by itself.
- Say when to use the tool, and name the neighbour to use instead.
- Say what the annotations do not: the right a changing tool needs in
  the account's `can`, the limits, the failures to plan for, and what
  cannot be taken back.
- Repeat nothing the name, the input schema or the annotations already
  say, such as "It reads only".
- Stay under 700 characters. A test holds every tool to it.
- A number in a description, such as a size or a count, is held to its
  constant by a test.
- A field of an answer gets a description only where its name does not
  carry its meaning.
