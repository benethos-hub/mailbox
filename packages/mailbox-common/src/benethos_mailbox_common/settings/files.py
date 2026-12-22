"""The settings of a program of Mailbox: what the command line gives,
else the environment, else a settings file, else the default (CONCEPT
7.4). A program describes them as a class of ``FileSettings``, with the
fields of pydantic and its prefix in ``model_config``, and loads them
with ``load``. Where the file is, the program decides.

The one module that imports pydantic-settings, and pydantic, which comes
with it. It comes with the extra ``settings``. Without it this module
cannot be imported, and says which extra is missing."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, TypeVar

try:
    from pydantic import BeforeValidator
    from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
except ModuleNotFoundError as missing:
    raise ModuleNotFoundError(
        "benethos_mailbox_common.settings needs the extra settings: "
        "pip install 'benethos-mailbox-common[settings]'",
        name=missing.name,
    ) from missing

# NoDecode marks a field whose value the program splits itself, such as a
# list given as names between commas, so the environment does not read it
# as JSON. Names is such a list.
__all__ = [
    "FileSettings",
    "Names",
    "NoDecode",
    "S",
    "env_name",
    "load",
    "problems",
    "secret_file",
]


class FileSettings(BaseSettings):
    """The base of a program's settings. A name the program does not know
    is left alone, so a file may hold the settings of several programs."""

    model_config = SettingsConfigDict(extra="ignore")


S = TypeVar("S", bound=FileSettings)


def _between_commas(value: object) -> object:
    """``a, b`` from the environment, a file or the command line, as
    ``["a", "b"]``. A list given in code stays as it is."""
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return value


# A list of names between commas, blanks around each taken off and an
# empty one left out.
Names = Annotated[list[str], NoDecode, BeforeValidator(_between_commas)]


def load(settings: type[S], env_file: Path | None, **given: Any) -> S:
    """``settings`` as ``given`` names them, else the environment, else
    ``env_file``, else their defaults. Without a file, or one that does
    not exist, only the environment is read. A file that is not UTF-8, as
    ``>`` of some PowerShells writes one, is a ``ValueError`` that names
    it."""
    found = env_file if env_file is not None and env_file.is_file() else None
    try:
        return settings(_env_file=found, **given)
    except UnicodeDecodeError:
        raise ValueError(f"the settings file {found} is not UTF-8") from None


def secret_file(path: Path) -> str:
    """What the file holds, the blanks and the mark of UTF-8 an editor
    puts in front taken off. An error of reading passes through: each
    program says it in its own words."""
    return path.read_text(encoding="utf-8-sig").strip()


def env_name(settings: type[FileSettings], field: str) -> str:
    """The name of a setting in the environment and the file: its alias,
    else the prefix of ``settings`` and the field in capitals. A name
    that is no field, such as an alias, comes back as it is."""
    found = settings.model_fields.get(field)
    if found is None:
        return field
    prefix = settings.model_config.get("env_prefix", "")
    return found.alias or f"{prefix}{field.upper()}"


def problems(settings: type[FileSettings], exc: Exception) -> list[str]:
    """Each problem of a validation error as ``NAME: rule``, never the
    input, which may be a secret. A problem of the settings as a whole
    carries the rule alone."""
    # pydantic's ValidationError, which this module does not import.
    errors = exc.errors(include_input=False, include_url=False)  # type: ignore[attr-defined]
    found: list[str] = []
    for error in errors:
        place = [str(part) for part in error["loc"]]
        if not place:
            found.append(error["msg"])
            continue
        name = ".".join([env_name(settings, place[0]), *place[1:]])
        found.append(f"{name}: {error['msg']}")
    return found
