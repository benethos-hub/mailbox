"""The settings of the token program: the server calls the service with
its one token, and every caller uses the tools of that token."""

from __future__ import annotations

from pathlib import Path
from typing import Self

from pydantic import (
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)

from benethos_mailbox_common.settings import files
from benethos_mailbox_common.values import urls

from ...settings import (
    Base,
    Folders,
    Transport,
    attach_addresses,
    config,
    folders_of_their_own,
    read_token,
    variable,
)


class TokenSettings(Base):
    """The shared settings, and those of the one token: the token of
    the service, the guard over HTTP, the catalogue, the files a tool
    may attach."""

    transport: Transport = "stdio"
    # Lists every tool and runs none, without a service or a token: for a
    # directory that reads the tool list in a sandbox. Never with a token.
    catalogue: bool = False
    # The one token callers over HTTP bring. None: no guard. Or from a
    # file, a container secret, never both.
    bearer_token: SecretStr | None = None
    bearer_token_file: Path | None = None
    service_token: SecretStr | None = Field(
        default=None, alias=config.SERVICE["service_token"]
    )
    service_token_file: Path | None = Field(
        default=None, alias=config.SERVICE["service_token_file"]
    )
    # The folders a tool may attach a file from, by its path, comma
    # separated. Empty: no path is read.
    attach_dirs: Folders = Field(default_factory=list)
    # Comma-separated addresses a tool may fetch a file to attach from,
    # each a scheme, a host, a port and the start of a path. Empty: no URL
    # is fetched.
    attach_urls: files.Names = Field(default_factory=list)

    @field_validator("bearer_token", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        """A token of blanks guards nothing: it counts as none."""
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("bearer_token_file", "service_token_file")
    @classmethod
    def _one_way(cls, value: Path | None, info: ValidationInfo) -> Path | None:
        """A token from a file that can be read and holds one, and not
        beside the token itself. The error names the setting, never what
        the file holds."""
        token = (info.field_name or "").removesuffix("_file")
        if value is not None:
            if info.data.get(token) is not None:
                raise ValueError(f"set {variable(token)} or this, not both")
            read_token(value)
        return value

    @field_validator("attach_dirs")
    @classmethod
    def _folders_of_their_own(cls, value: list[Path]) -> list[Path]:
        return folders_of_their_own(value)

    @field_validator("attach_urls")
    @classmethod
    def _addresses(cls, value: list[str]) -> list[str]:
        return attach_addresses(value)

    @property
    def attach_addresses(self) -> tuple[urls.FetchAddress, ...]:
        """The addresses of ``attach_urls``, taken apart."""
        return tuple(urls.fetch_address(each) for each in self.attach_urls)

    @model_validator(mode="after")
    def _from_files(self) -> Self:
        if self.bearer_token_file is not None:
            self.bearer_token = SecretStr(read_token(self.bearer_token_file))
        if self.service_token_file is not None:
            self.service_token = SecretStr(read_token(self.service_token_file))
        return self
