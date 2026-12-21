"""What stops a program at its start for a setting it does not take:
``MAILBOX_MCP_CALLERS``, which chose the way before each way became a
program, and a setting only another program has. Each reason names the
setting and the program, never a value."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping

from ..settings import APP, CALLERS, variable

# The source the log has always named.
logger = logging.getLogger("benethos_mailbox_mcp.cli")

# The program each value of MAILBOX_MCP_CALLERS named, as a way.
WAYS = {"fixed": "token", "passthrough": "passthrough", "oauth": "oauth"}


def callers_refused(program: str, callers: str | None) -> str | None:
    """Why ``MAILBOX_MCP_CALLERS`` stops ``program``, else None. Where it
    names the program started, the start goes on, and ``callers_noted``
    says it is gone: an installation before the programs stays valid."""
    wanted = WAYS.get(callers or "", program)
    name = variable(CALLERS)
    if callers is not None and callers not in WAYS:
        return (
            f"{name} is no setting any more: name the program as the first "
            f"argument, {APP} token, {APP} passthrough or {APP} oauth"
        )
    if wanted != program:
        return (
            f"{name} names the {wanted} program, which this is not: start "
            f"{APP} {wanted}, and unset {name}"
        )
    return None


def callers_noted() -> None:
    """One warning that ``MAILBOX_MCP_CALLERS``, naming the program
    started, is no setting any more."""
    logger.warning(
        "%s is no setting any more: the program is named by its sub-command. Unset it.",
        variable(CALLERS),
    )


def foreign_refused(
    program: str, found: Collection[str], fields: Mapping[str, Collection[str]]
) -> str | None:
    """Why a setting set but not one of ``program``'s stops it, else
    None: ``found`` are the settings set that ``program`` does not take,
    ``fields`` the settings of each program."""
    for name in sorted(found):
        takers = [other for other, own in fields.items() if name in own]
        return (
            f"{variable(name)} is a setting of the {' or '.join(takers)} "
            f"program, not of the {program} program: unset it, or start "
            f"{APP} {takers[0]}"
        )
    return None
