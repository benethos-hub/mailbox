# Tool sizes

What the tools of the MCP server cost a client: the size of each
definition, which a client loads in every session. What the tools do
stands in the [README](../../packages/mailbox-mcp/README.md#tools) of the
MCP server, and every definition in full in
[mcp-tools.json](mcp-tools.json).

## What a tool costs

Every client loads the definition of every tool it is offered in every
session, whether the model calls the tool or not, so a longer description
costs something in each conversation. The table counts each entry of
`tools/list` as the server sends it, in characters of compact JSON: the
name, the title, the description, the input and output schema and the
hints. The column Description counts the tool's own description alone,
and the descriptions of its arguments stand in its schema. That is the
number `scripts/mailbox-mcp/sync_tool_sizes.py` writes and
`tests/test_tool_sizes.py` holds, so a changed description, argument or
title needs the script run again:

    uv run python scripts/mailbox-mcp/sync_tool_sizes.py

The table counts the catalogue, the list `--list-tools` prints, which
offers every tool. A server whose token may do less offers fewer tools,
and its client loads less.

The tokens are an estimate, the characters divided by four, a rule of
thumb for English text. They are no count by a model's tokenizer. A model
counts in its own tokens, and the client decides how much of a definition
reaches it, so the estimate gives the order of size and not the bill.

<!-- tool-sizes: written by scripts/mailbox-mcp/sync_tool_sizes.py -->

| Tool | Description | Definition | Tokens, estimated |
|------|------------:|-----------:|------------------:|
| `list_accounts` | 636 | 2,076 | 519 |
| `list_folders` | 329 | 1,469 | 367 |
| `search_messages` | 509 | 5,459 | 1,365 |
| `get_message` | 528 | 1,219 | 305 |
| `get_thread` | 543 | 1,432 | 358 |
| `whats_new` | 463 | 2,198 | 550 |
| `get_attachment` | 518 | 1,514 | 378 |
| `share_attachment` | 567 | 1,500 | 375 |
| `update_messages` | 657 | 3,153 | 788 |
| `create_folder` | 353 | 1,195 | 299 |
| `update_folder` | 430 | 1,489 | 372 |
| `list_drafts` | 247 | 1,516 | 379 |
| `create_draft` | 548 | 5,207 | 1,302 |
| `update_draft` | 632 | 5,643 | 1,411 |
| `delete_draft` | 271 | 854 | 214 |
| `send_message` | 686 | 6,641 | 1,660 |
| `send_draft` | 620 | 2,770 | 692 |
| `list_outbox` | 312 | 2,283 | 571 |
| `cancel_send` | 361 | 1,733 | 433 |
| `server_status` | 486 | 791 | 198 |
| **20 tools** | 9,696 | **50,142** | **12,536** |

<!-- /tool-sizes -->

The programs `passthrough` and `oauth` take a file to attach by its
content or a URL, never by a path, and say so in the descriptions of the
three tools that attach. They list the same tools, recorded in
[mcp-tools-per-caller.json](mcp-tools-per-caller.json), at these sizes:

<!-- tool-sizes-per-caller: written by scripts/mailbox-mcp/sync_tool_sizes.py -->

| Tool | Description | Definition | Tokens, estimated |
|------|------------:|-----------:|------------------:|
| `list_accounts` | 636 | 2,076 | 519 |
| `list_folders` | 329 | 1,469 | 367 |
| `search_messages` | 509 | 5,459 | 1,365 |
| `get_message` | 528 | 1,219 | 305 |
| `get_thread` | 543 | 1,432 | 358 |
| `whats_new` | 463 | 2,198 | 550 |
| `get_attachment` | 518 | 1,514 | 378 |
| `share_attachment` | 567 | 1,500 | 375 |
| `update_messages` | 657 | 3,153 | 788 |
| `create_folder` | 353 | 1,195 | 299 |
| `update_folder` | 430 | 1,489 | 372 |
| `list_drafts` | 247 | 1,516 | 379 |
| `create_draft` | 542 | 5,098 | 1,274 |
| `update_draft` | 626 | 5,534 | 1,384 |
| `delete_draft` | 271 | 854 | 214 |
| `send_message` | 680 | 6,532 | 1,633 |
| `send_draft` | 620 | 2,770 | 692 |
| `list_outbox` | 312 | 2,283 | 571 |
| `cancel_send` | 361 | 1,733 | 433 |
| `server_status` | 486 | 791 | 198 |
| **20 tools** | 9,678 | **49,815** | **12,454** |

<!-- /tool-sizes-per-caller -->

## The server info on every answer

The table counts the tool list alone. On the protocol of 2026-07-28 the
MCP library adds the server's info to the `_meta` of every result, as
`io.modelcontextprotocol/serverInfo`, and the info holds the server's
icon, a PNG of 64 by 64 pixels as a `data:` URI of about 7,200
characters. Every answer on that revision so grows by about 7.3 KB:
measured on 2026-12-19, a call of `server_status` answered 7,623 bytes,
of which 7,356 were the server info and 113 the tool's own text. The
earlier revisions name the info in the answer to `initialize` alone.
