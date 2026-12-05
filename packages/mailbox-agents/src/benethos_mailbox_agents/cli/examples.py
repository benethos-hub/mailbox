"""``examples``: the examples an agent compares a mail with.

``rebuild`` embeds the examples of an agent anew under the embedding model
``EMBEDDING_MODEL`` names now, with their categories and no chat call, as
after a change of the embedding model. It writes the state, so it takes
the lock as ``backfill`` does and is refused beside a running worker. It
prints counts alone. See docs/mailbox-agents/concept/runtime.md.
"""

from __future__ import annotations

import argparse
import asyncio

from ..contract import load_agent
from ..errors import ConfigError
from ..llm.gateway import Gateway
from ..runtime.reader import ReadOnlyMailbox
from ..runtime.rebuild import rebuild as rebuilding
from ..settings import PREFIX, Settings
from .session import now, session

__all__ = ["add", "rebuild"]


def add(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The command ``examples`` and its action."""
    examples = sub.add_parser(
        "examples", help="the examples an agent compares a mail with"
    )
    actions = examples.add_subparsers(dest="action", metavar="action", required=True)
    found = actions.add_parser(
        "rebuild",
        help="embed the examples anew under the embedding model in use, with "
        "their categories and no chat call. Stop the agent first.",
    )
    found.add_argument("--agent", required=True, help="the agent, such as counting")
    found.set_defaults(handler=rebuild)


def rebuild(args: argparse.Namespace, settings: Settings) -> int:
    if not settings.embedding_model:
        raise ConfigError(f"{PREFIX}EMBEDDING_MODEL is not set")
    return asyncio.run(_rebuild(args.agent, settings, settings.embedding_model))


async def _rebuild(name: str, settings: Settings, alias: str) -> int:
    async with session(load_agent(name), settings) as found:
        if not isinstance(found.gateway, Gateway) or not found.agent.exemplars.spaces():
            print(f"{found.agent.label}: keeps no examples")
            return 0
        # It reads mail and writes what is kept: only from a service that
        # matches, as a pass.
        await found.mailbox.ensure_matching()
        counts = await rebuilding(
            agent=found.agent,
            store=found.store,
            reader=ReadOnlyMailbox(found.mailbox),
            embedder=found.gateway,
            alias=alias,
            now=now,
        )
        print(
            f"{found.agent.label}: {counts.rebuilt} rebuilt, {counts.gone} gone, "
            f"{counts.skipped} skipped, {counts.left} left"
        )
        return 0
