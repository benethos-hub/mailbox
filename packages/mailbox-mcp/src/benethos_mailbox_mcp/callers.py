"""Who a tool runs for: the caller, with the REST client of its token,
the tools it is offered and what the service said of that token.

The server keeps what holds for the whole instance apart, in
``instance``: its transport, its start, where files may be attached
from, and the service as it last saw it. Everything that holds for one
token is a caller's.
"""

from __future__ import annotations

from dataclasses import dataclass

from .client import MailboxClient


@dataclass(slots=True, eq=False)
class Caller:
    """One token and what the server knows of it while it runs.

    ``client`` calls the REST API with the token. ``shown`` names the tools
    it is offered, in the order of ``TOOLS``. ``token_valid`` reads yes, no
    or unknown, as ``server_status`` tells it. ``refused`` holds once the
    service refused the token, ``trouble`` the reason last logged for a
    service that could not be asked, and ``asked_at`` the
    ``anyio.current_time()`` it was last asked what the token may do."""

    client: MailboxClient | None = None
    shown: tuple[str, ...] = ()
    token_valid: str = "unknown"
    refused: bool = False
    trouble: str | None = None
    asked_at: float | None = None
