"""The settings every program of the MCP server shares: whether it is a
catalogue, where it serves over HTTP, its log, how often it asks what a
token may do, and the service it reaches."""

from __future__ import annotations

from typing import Any

from pydantic import (
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from benethos_mailbox_common.settings import files

from .config import PREFIX, SERVICE, LogLevel

# What a catalogue heeds, by their fields: those of serving. Its bearer
# token still guards it over HTTP.
_OF_SERVING = frozenset(
    {
        "catalogue",
        "transport",
        "host",
        "port",
        "path",
        "allowed_hosts",
        "allowed_origins",
        "log_level",
        "bearer_token",
        "bearer_token_file",
    }
)
_TRUTH = TypeAdapter(bool)


class Base(files.FileSettings):
    """The settings of every program, prefix ``MAILBOX_MCP_``, and the
    service's address by the names the client reads. An empty value
    counts as not set."""

    model_config = {
        "env_prefix": PREFIX,
        "env_ignore_empty": True,
        "populate_by_name": True,
    }

    # Lists every tool as the program lists them and runs none but
    # server_status: for a directory that reads the tool list in a sandbox.
    # It asks no service, and the program's other settings are not heeded
    # but those of serving, nor checked. First, so a check of another may
    # read it.
    catalogue: bool = False
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    path: str = "/mcp"
    # Comma-separated Host and Origin values as clients send them, e.g.
    # mcp.example.org: a port only where it is not the scheme's own, as in
    # 127.0.0.1:8000.
    allowed_hosts: files.Names = Field(default_factory=list)
    allowed_origins: files.Names = Field(default_factory=list)
    log_level: LogLevel = "INFO"
    # How often the server asks what a token may do. 0: only at start.
    rights_seconds: int = Field(default=60, ge=0)
    # How many files it fetches to attach at once, for every caller
    # together. One more is refused at once.
    attach_fetches_at_once: int = Field(default=8, ge=1)
    # None: the client's default address.
    service_url: str | None = Field(default=None, alias=SERVICE["service_url"])
    service_allow_http: bool = Field(default=False, alias=SERVICE["service_allow_http"])

    @model_validator(mode="before")
    @classmethod
    def _of_serving_alone(cls, given: Any) -> Any:
        """A catalogue without what it does not heed, so no such setting
        stops its start: a file that is not there, a folder of another
        machine, an interval out of bounds."""
        if not isinstance(given, dict):
            return given
        try:
            catalogue = _TRUTH.validate_python(given.get("catalogue", False))
        except ValidationError:
            return given
        if not catalogue:
            return given
        return {name: each for name, each in given.items() if name in _OF_SERVING}

    @field_validator("path")
    @classmethod
    def _a_path(cls, value: str) -> str:
        if not value.startswith("/") or "?" in value or "#" in value:
            raise ValueError("a path starts with / and holds no ? or #")
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value
