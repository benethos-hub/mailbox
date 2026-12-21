"""A catalogue: a server that lists every tool and runs none but
``server_status``, and ``tools_json``, which writes that list."""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer

from ..errors import ToolError
from ..settings import variable
from ..tools import TOOLS, Running
from .instance import Instance, names
from .server import Offering, register
from .wording import by_url

CATALOGUE = (
    f"This server only lists its tools ({variable('catalogue')}) and calls "
    f"none. Start it with {variable('service_token')} and without "
    f"{variable('catalogue')} to use them."
)
# The same for the programs per caller, which keep no token of their own.
CATALOGUE_PER_CALLER = (
    f"This server only lists its tools ({variable('catalogue')}) and calls "
    f"none. Start it without {variable('catalogue')} to use them, each "
    "caller with a token of its own."
)


def build_catalogue(*, transport: str = "stdio", per_caller: bool = False) -> MCPServer:
    """A server that lists every tool and runs none but ``server_status``,
    for a directory that reads the tool list in a sandbox without a
    service or a token. It reaches no service: it has no client and asks
    for no rights. ``per_caller``: the tools as a program per caller lists
    them."""
    held = Instance(running=Running(transport))
    held.one.shown = names(list(TOOLS))
    server = Offering(worded=by_url if per_caller else None)
    said = CATALOGUE_PER_CALLER if per_caller else CATALOGUE
    register(server, held, wrap=functools.partial(_listed_only, said=said))
    return server


async def tools_json(per_caller: bool = False) -> str:
    """Every tool as a client lists it, as JSON: names, descriptions,
    schemas and hints. ``docs/mailbox-mcp/mcp-tools.json`` holds it as
    the token program lists them, ``mcp-tools-per-caller.json`` beside it
    as the programs per caller do, so a change to a tool shows in the diff
    of a pull request."""
    listed = await build_catalogue(per_caller=per_caller).list_tools()
    dumped = [
        tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        for tool in listed
    ]
    return json.dumps(dumped, indent=2) + "\n"


def _listed_only(
    fn: Callable[..., Any], held: Instance, *, said: str
) -> Callable[..., Any]:
    """The tool as a catalogue lists it, with its own signature, refusing
    every call with ``said``. It needs nothing of its server ``held``."""

    @functools.wraps(fn)
    async def run(*args: Any, **kwargs: Any) -> Any:
        raise ToolError(said)

    return run
