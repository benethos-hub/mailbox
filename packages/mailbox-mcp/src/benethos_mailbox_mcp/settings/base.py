"""The settings every program of the MCP server shares: whether it is a
catalogue, where it serves over HTTP, its log, how often it asks what a
token may do, and the service it reaches."""

from __future__ import annotations

from pydantic import Field, field_validator

from benethos_mailbox_common.settings import files

from .config import PREFIX, SERVICE, LogLevel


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
    # but those of serving. First, so a check of another may read it.
    catalogue: bool = False
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    path: str = "/mcp"
    # Comma-separated Host and Origin values, e.g. mcp.example.org:443.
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

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value
