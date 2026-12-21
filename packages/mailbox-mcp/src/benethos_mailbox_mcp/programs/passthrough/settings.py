"""The settings of the pass-through program: each caller brings an API
token of the service, over streamable HTTP alone."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ...settings import Base


class PassthroughSettings(Base):
    """The shared settings. Over HTTP alone, since over stdio no caller
    brings a token, and a caller's rights are asked for again after
    ``rights_seconds``, never only at the start."""

    transport: Literal["streamable-http"] = "streamable-http"
    rights_seconds: int = Field(default=60, ge=1)
    # How many of the files fetched at once are one caller's.
    attach_fetches_per_caller: int = Field(default=2, ge=1)
