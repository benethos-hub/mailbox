# Tool sizes of `passthrough`

The program `passthrough` serves over HTTP, each client with an API
token of its own. It takes a file to attach by its content or a URL,
never by a path, and says so in the descriptions of the three tools
that attach. What each size counts, and the estimate of the tokens, stands
in the overview, [TOOL-SIZES.md](../TOOL-SIZES.md). Every definition
in full: [mcp-tools-passthrough.json](../mcp-tools-passthrough.json),
the list `benethos-mailbox-mcp passthrough --list-tools` prints.

<!-- tool-sizes: written by scripts/mailbox-mcp/sync_tool_sizes.py -->

| Tool | Description | Definition | Tokens, estimated |
|------|------------:|-----------:|------------------:|
| `list_accounts` | 636 | 2,076 | 519 |
| `list_folders` | 329 | 1,469 | 367 |
| `search_messages` | 509 | 5,459 | 1,365 |
| `get_message` | 528 | 1,219 | 305 |
| `get_thread` | 543 | 1,432 | 358 |
| `whats_new` | 463 | 2,198 | 550 |
| `get_attachment` | 687 | 1,839 | 460 |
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
| **20 tools** | 9,847 | **50,140** | **12,535** |

<!-- /tool-sizes -->
