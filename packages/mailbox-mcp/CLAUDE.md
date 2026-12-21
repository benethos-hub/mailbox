# Working guidelines for the MCP server

The rules that hold for `mailbox-mcp` alone. The rules for the whole
repository, the golden rules among them, are in the
[CLAUDE.md of the root](../../CLAUDE.md): read it first.

## A REST client

The MCP server is a REST client (golden rule 6). It reaches mail only
through the REST API, with the client package `mailbox-client`, in
packages that cannot see the service. Anything the MCP server needs
that the API lacks is added to the API first.

## Its log

The source of a line of the log is its module: one logger per module,
`logging.getLogger(__name__)`, never a name written out, as the
service's rule says (`docs/mailbox-service/LOGGING.md` 3 and 6). Only
`cli/log.py` names other loggers, those of the libraries it holds at
WARNING. `tests/test_logging.py` holds the package to it.

## Its tools

Each program has a record of its tools as a client of it lists them
(golden rule 4): `docs/mailbox-mcp/mcp-tools-token.json`,
`docs/mailbox-mcp/mcp-tools-passthrough.json` and
`docs/mailbox-mcp/mcp-tools-oauth.json`. `passthrough` and `oauth` take
a file to attach by a URL alone, and their words for it stand in
`BY_URL` of `tools/compose.py`. After any change to a tool, regenerate
each record with its program:

    uv run benethos-mailbox-mcp token --list-tools > docs/mailbox-mcp/mcp-tools-token.json
    uv run benethos-mailbox-mcp passthrough --list-tools > docs/mailbox-mcp/mcp-tools-passthrough.json
    uv run benethos-mailbox-mcp oauth --list-tools > docs/mailbox-mcp/mcp-tools-oauth.json

and review the diff of their descriptions like code. Then write the
sizes of the definitions anew with
`uv run python scripts/mailbox-mcp/sync_tool_sizes.py`: the table of
each program in `docs/mailbox-mcp/tool-sizes/`, the three totals in
`docs/mailbox-mcp/TOOL-SIZES.md` and each program's total in the
README, which `tests/test_tool_sizes.py` holds.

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
