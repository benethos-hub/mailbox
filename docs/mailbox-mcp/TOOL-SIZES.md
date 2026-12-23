# Tool sizes

What the tools of the MCP server cost a client: the size of each
definition, which a client loads in every session. What the tools do
stands in the [README](../../packages/mailbox-mcp/README.md#tools) of the
MCP server. Each program lists its own definitions, recorded in full in
`mcp-tools-<program>.json`, and has a table of its own in
[tool-sizes/](tool-sizes/).

## What a tool costs

Every client loads the definition of every tool it is offered in every
session, whether the model calls the tool or not, so a longer description
costs something in each conversation. A table counts each entry of
`tools/list` as the server sends it, in characters of compact JSON: the
name, the title, the description, the input and output schema and the
hints. The column Description counts the tool's own description alone,
and the descriptions of its arguments stand in its schema. That is the
number `scripts/mailbox-mcp/sync_tool_sizes.py` writes and
`tests/test_tool_sizes.py` holds, so a changed description, argument or
title needs the script run again:

    uv run python scripts/mailbox-mcp/sync_tool_sizes.py

Each table counts the catalogue, the list `--list-tools` prints, which
offers every tool. A server whose token may do less offers fewer tools,
and its client loads less.

The tokens are an estimate, the characters divided by four, a rule of
thumb for English text. They are no count by a model's tokenizer. A model
counts in its own tokens, and the client decides how much of a definition
reaches it, so the estimate gives the order of size and not the bill.

## Per program

The total of each program, and its table one by one:

<!-- tool-sizes-totals: written by scripts/mailbox-mcp/sync_tool_sizes.py -->

| Program | Tools | Characters | Tokens, estimated |
|---------|------:|------------:|------------------:|
| [`token`](tool-sizes/token.md) | 20 | 50,467 | 12,617 |
| [`passthrough`](tool-sizes/passthrough.md) | 20 | 50,140 | 12,535 |
| [`oauth`](tool-sizes/oauth.md) | 20 | 50,140 | 12,535 |

<!-- /tool-sizes-totals -->

## The server info on every answer

The tables count the tool list alone. On the protocol of 2026-07-28 the
MCP library adds the server's info to the `_meta` of every result, as
`io.modelcontextprotocol/serverInfo`, and the info holds the server's
icon, a PNG of 64 by 64 pixels as a `data:` URI of about 7,200
characters. Every answer on that revision so grows by about 7.3 KB:
measured on 2026-12-19, a call of `server_status` answered 7,623 bytes,
of which 7,356 were the server info and 113 the tool's own text. The
earlier revisions name the info in the answer to `initialize` alone.
