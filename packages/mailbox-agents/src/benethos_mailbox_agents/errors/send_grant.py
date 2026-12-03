"""The error ``SendGrantError``."""

from __future__ import annotations

from .config import ConfigError

__all__ = ["SendGrantError"]


class SendGrantError(ConfigError):
    """The user of an agent that sends forwards holds a grant that is not
    narrowed to the addresses it sends to, or lacks a right a send needs,
    or the user of an agent that hands attachments on lacks the right to
    link them. Unlike another setting that is wrong, it ends the loop: a pass after
    it would send too widely or fail the same way, forever."""

    code = "send_grant"
