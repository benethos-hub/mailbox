"""list_accounts: the accounts, and what the token may do on each."""

from __future__ import annotations

from ..rendering import answers
from ..rendering import mail as render
from . import drafts, reading, sending, writing
from .base import Tool, client

# What list_accounts reports a caller may do, in this order: what the
# tools of that kind need.
CAPABILITIES = ("read", "write", "drafts", "send", "share")
# The tools of every kind, whose needs name the kinds.
_KINDS = (*reading.TOOLS, *writing.TOOLS, *drafts.TOOLS, *sending.TOOLS)


async def list_accounts() -> list[answers.Account]:
    """List the mail accounts this token may use: id, address and what it
    may do on each, in `can` (read, write, drafts, send, share). Every other
    tool takes an account id from here, so call it first. Where you may
    send, `sending` names the limits, one entry per grant: to whom, how many
    a day and how many are left. A send passes when one of them allows it.
    `warning` marks an account where you may read mail and send it anywhere.
    `unsupported` names what an account cannot do, such as folders on a
    mailbox without them: tools for that fail there. `status` and
    `attention` mark an account that waits for a person: tell the user, do
    not retry."""
    me = await client().get_me()
    return [
        render.account(account, _capabilities(account.operations))
        for account in me.accounts
    ]


def _capabilities(operations: frozenset[str]) -> list[str]:
    """Which kinds of tool ``operations`` unlock."""
    kinds = {tool.kind for tool in _KINDS if tool.kind and tool.needs & operations}
    return [kind for kind in CAPABILITIES if kind in kinds]


TOOLS = (Tool(list_accounts, "List accounts", frozenset(), open_world=False),)
