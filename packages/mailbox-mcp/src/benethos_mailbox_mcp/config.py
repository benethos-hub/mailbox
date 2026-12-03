"""The settings of the MCP server: the command line, else the environment,
else the optional settings file, else the defaults (CONCEPT 7.4). Where
the file is, and the settings read with it."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import quote, unquote, urlsplit

from pydantic import (
    BeforeValidator,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)

from benethos_mailbox_common.paths import folders
from benethos_mailbox_common.settings import files

APP = "benethos-mailbox-mcp"
# The layout of the repository, relative to the working directory.
ENV_FILE = f"config/{APP}/.env"
# Names another settings file, as --env-file does on the command line.
ENV_FILE_VARIABLE = "MAILBOX_MCP_ENV_FILE"
PREFIX = "MAILBOX_MCP_"

Transport = Literal["stdio", "streamable-http"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

# The hosts an address may name over plain http: this machine.
LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True, slots=True)
class Address:
    """A URL taken apart: an address of ``MAILBOX_MCP_ATTACH_URLS``, or a
    URL a tool is given, held to those. The host in small letters, the
    port also where the URL leaves it out, the path decoded once and cut
    into its segments."""

    scheme: str
    host: str
    port: int
    path: tuple[str, ...]

    def covers(self, other: Address) -> bool:
        """Whether ``other`` lies under this address, compared part by
        part and the path segment by segment, never as text."""
        return (self.scheme, self.host, self.port) == (
            other.scheme,
            other.host,
            other.port,
        ) and other.path[: len(self.path)] == self.path

    def __str__(self) -> str:
        """The address with its port written out, as it is compared:
        ``http://127.0.0.1:80/v1/links/``."""
        host = f"[{self.host}]" if ":" in self.host else self.host
        path = "".join(f"/{quote(part, safe='')}" for part in self.path)
        return f"{self.scheme}://{host}:{self.port}{path}/"


def address(value: str, *, query: bool = False) -> Address:
    """``value`` taken apart, else ValueError with the rule it breaks, never
    the value. http or https, a host, no user name and no fragment, a query
    only where ``query`` allows it. The path holds no backslash, no ``.``
    or ``..`` segment, no empty one but at its end, and no ``%`` once
    decoded."""
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError("an address holds no blank or control character")
    try:
        found = urlsplit(value)
        port = found.port
    except ValueError:
        raise ValueError("not an address") from None
    scheme = found.scheme.lower()
    if scheme not in _PORTS or not found.hostname:
        raise ValueError("an address is http or https and names a host")
    if "@" in found.netloc:
        raise ValueError("an address names no user")
    if "#" in value:
        raise ValueError("an address has no fragment")
    if "?" in value and not query:
        raise ValueError("an address has no query")
    return Address(
        scheme, found.hostname, port or _PORTS[scheme], _segments(found.path)
    )


def _segments(path: str) -> tuple[str, ...]:
    """The segments of a URL's ``path``, cut where it is written with a
    ``/`` and then each decoded once. A ``/`` written encoded is no
    separator to a server that routes on the path as sent, so it is
    refused."""
    if path and not path.startswith("/"):
        raise ValueError("not an address")
    parts = [unquote(part) for part in path.split("/")[1:]]
    if any("%" in part or "\\" in part for part in parts):
        raise ValueError("a path holds no backslash and no %, once decoded")
    if any("/" in part for part in parts):
        raise ValueError("a path holds no / written encoded")
    if parts and parts[-1] == "":
        parts.pop()
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("a path holds no empty, . or .. segment")
    return tuple(parts)


def attach_folders(value: str) -> list[str]:
    """The folders of ``MAILBOX_MCP_ATTACH_DIRS``: between commas, a folder
    with a comma in its name in double quotes by the rules of csv, a double
    quote in it doubled. Blanks around each taken off, an empty one left
    out. A tab or a line break is refused: a settings file makes them of
    ``\\t`` and ``\\n`` in a value written in double quotes."""
    if any(char in value for char in "\t\r\n"):
        raise ValueError(
            "a folder holds no tab or line break: in a settings file, write"
            " the folders without double quotes around the whole value"
        )
    rows = list(csv.reader([value], skipinitialspace=True))
    return [each.strip() for each in (rows[0] if rows else []) if each.strip()]


def _folders_listed(value: object) -> object:
    """A text from the environment or a file as ``attach_folders``, a list given
    in code or on the command line as it is, an empty text in it left out:
    ``Path("")`` would be the working directory."""
    if isinstance(value, str):
        return attach_folders(value)
    if isinstance(value, list):
        return [each for each in value if not isinstance(each, str) or each.strip()]
    return value


# A list of folders, read by ``attach_folders``.
Folders = Annotated[list[Path], files.NoDecode, BeforeValidator(_folders_listed)]


class Settings(files.FileSettings):
    """Every setting of the MCP server, prefix ``MAILBOX_MCP_``, and the
    service's address and token by the names the client reads. An empty
    value counts as not set."""

    model_config = {
        "env_prefix": PREFIX,
        "env_ignore_empty": True,
        "populate_by_name": True,
    }

    transport: Transport = "stdio"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    path: str = "/mcp"
    # Comma-separated Host and Origin values, e.g. mcp.example.org:443.
    allowed_hosts: files.Names = Field(default_factory=list)
    allowed_origins: files.Names = Field(default_factory=list)
    log_level: LogLevel = "INFO"
    # How often the server asks what its token may do. 0: only at start.
    rights_seconds: int = Field(default=60, ge=0)
    # Lists every tool and runs none, without a service or a token: for a
    # directory that reads the tool list in a sandbox. Never with a token.
    catalogue: bool = False
    # The one token callers over HTTP bring. None: no guard. Or from a
    # file, a container secret, never both.
    bearer_token: SecretStr | None = None
    bearer_token_file: Path | None = None
    # None: the client's default address.
    service_url: str | None = Field(default=None, alias="MAILBOX_SERVICE_URL")
    service_token: SecretStr | None = Field(default=None, alias="MAILBOX_SERVICE_TOKEN")
    service_token_file: Path | None = Field(
        default=None, alias="MAILBOX_SERVICE_TOKEN_FILE"
    )
    service_allow_http: bool = Field(default=False, alias="MAILBOX_SERVICE_ALLOW_HTTP")
    # The folders a tool may attach a file from, by its path, comma
    # separated. Empty: no path is read.
    attach_dirs: Folders = Field(default_factory=list)
    # Comma-separated addresses a tool may fetch a file to attach from,
    # each a scheme, a host, a port and the start of a path. Empty: no URL
    # is fetched.
    attach_urls: files.Names = Field(default_factory=list)

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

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
            _read(value)
        return value

    @field_validator("attach_dirs")
    @classmethod
    def _folders_of_their_own(cls, value: list[Path]) -> list[Path]:
        """Each folder resolved, ``~`` too, and each once, in the order
        given. None the root of a file system or the home folder, which
        hold far more than may leave. An error names the entry by its
        number, never its path."""
        found: list[Path] = []
        for number, each in enumerate(value, start=1):
            folder = _folder_of_its_own(each, number)
            if folder not in found:
                found.append(folder)
        return found

    @field_validator("attach_urls")
    @classmethod
    def _addresses(cls, value: list[str]) -> list[str]:
        """Each address as ``address`` takes it apart, no query, and http
        only for this machine."""
        for each in value:
            found = address(each)
            if found.scheme == "http" and found.host not in LOOPBACK:
                raise ValueError("http only for 127.0.0.1, ::1 or localhost")
        return value

    @property
    def attach_addresses(self) -> tuple[Address, ...]:
        """The addresses of ``attach_urls``, taken apart."""
        return tuple(address(each) for each in self.attach_urls)

    @model_validator(mode="after")
    def _from_files(self) -> Self:
        if self.bearer_token_file is not None:
            self.bearer_token = SecretStr(_read(self.bearer_token_file))
        if self.service_token_file is not None:
            self.service_token = SecretStr(_read(self.service_token_file))
        return self


def _folder_of_its_own(value: Path, number: int) -> Path:
    """``value`` resolved, a folder that exists and is not the root of a
    file system, the home folder or a folder that holds it."""
    try:
        folder = value.expanduser().resolve()
        home = Path.home().resolve()
    except (OSError, RuntimeError):
        raise ValueError(f"folder {number} cannot be found") from None
    if not folder.is_dir():
        raise ValueError(f"folder {number} is not a folder that exists")
    if folder.parent == folder or home.is_relative_to(folder):
        raise ValueError(
            f"folder {number}: a folder of its own, not the root of a drive"
            " or the home folder"
        )
    return folder


def _read(path: Path) -> str:
    """The token in the file at ``path``, without the blanks around it."""
    try:
        found = files.secret_file(path)
    except (OSError, UnicodeDecodeError):
        raise ValueError("the file cannot be read") from None
    if not found:
        raise ValueError("the file holds no token")
    return found


def config_folder() -> Path:
    """The config folder of the operating system for this user."""
    return folders.system_folders(APP).config


def settings_file(env_file: Path | None = None) -> Path | None:
    """The file to read, first found first: ``env_file``, else the one
    ``MAILBOX_MCP_ENV_FILE`` names, which must exist. Else ``ENV_FILE`` in
    the working directory, else ``.env`` in the config folder of the
    operating system, when they exist."""
    env_file = folders.named_file(env_file, ENV_FILE_VARIABLE)
    if env_file is not None:
        if not env_file.is_file():
            raise FileNotFoundError(f"settings file {env_file} not found")
        return env_file.resolve()
    for candidate in (Path(ENV_FILE), config_folder() / ".env"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def load_settings(env_file: Path | None, **given: object) -> Settings:
    """The settings, ``given`` on the command line first. A value of None
    in ``given`` was not given."""
    named = {name: value for name, value in given.items() if value is not None}
    return files.load(Settings, env_file, **_rebased(env_file, named))


class _Paths(files.FileSettings):
    """The settings that hold a path, read as they are written, so a
    relative one can count from the settings file before the settings are
    checked: a token's file is read while they are."""

    model_config = {
        "env_prefix": PREFIX,
        "env_ignore_empty": True,
        "populate_by_name": True,
    }

    bearer_token_file: str | None = None
    service_token_file: str | None = Field(
        default=None, alias="MAILBOX_SERVICE_TOKEN_FILE"
    )
    attach_dirs: str | None = None


def _rebased(env_file: Path | None, given: dict[str, object]) -> dict[str, object]:
    """``given`` with each relative path it does not name counted
    from the folder of ``env_file``. Without a file, and in the layout of
    the repository, paths count from the working directory and ``given``
    stays as it is."""
    if env_file is None or env_file.resolve() == Path(ENV_FILE).resolve():
        return given
    found = files.load(_Paths, env_file)
    moved = dict(given)
    for key in ("bearer_token_file", "service_token_file"):
        value = getattr(found, key)
        if key in given or not value or Path(value).is_absolute():
            continue
        # By the alias where there is one: given by the field's name, an
        # older pydantic-settings lets the file's value under the alias win.
        moved[Settings.model_fields[key].alias or key] = env_file.parent / value
    if "attach_dirs" not in given and found.attach_dirs:
        moved["attach_dirs"] = _each_rebased(found.attach_dirs, env_file.parent)
    return moved


def _each_rebased(value: str, base: Path) -> object:
    """The folders of ``value``, each relative one counted from ``base``.
    A value ``attach_folders`` refuses stays as it is, for the settings to
    refuse with their rule."""
    try:
        listed = attach_folders(value)
    except ValueError:
        return value
    return [
        Path(each) if Path(each).expanduser().is_absolute() else base / each
        for each in listed
    ]


def variable(name: str) -> str:
    """The name in the environment and the file of a setting, by its
    field or the name it is read by."""
    return files.env_name(Settings, name)
