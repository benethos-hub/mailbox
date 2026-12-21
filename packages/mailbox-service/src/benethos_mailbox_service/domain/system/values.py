"""The values of the settings the database rules
(docs/mailbox-service/concept/settings.md): as a row holds them, as the
checks of the start take them and as a line of a settings file writes
them, and the state a set of rows makes of the settings of the start.

The settings of one step, the app of a provider, are read and checked
together. A secret among them is sealed by the vault in a table of its
own: its row holds no value, and it is shown and recorded as ``set`` or
``not set`` alone.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any, Protocol

from pydantic import SecretStr, ValidationError

from benethos_mailbox_common.settings import files

from ...config import Settings
from ...data.storage import Sealed, Source, StoredSetting
from ...errors import (
    BadRequestError,
    ConflictError,
    CredentialError,
    SetupRequiredError,
)
from .register import CHANGEABLE, ENTRIES, SECRET_FILES, STEPS, variable

# The settings that change with others in a step.
IN_STEP: frozenset[str] = frozenset(name for names in STEPS.values() for name in names)

# What keeps a stored secret from being read: the vault cannot open it.
UNSEALABLE = (CredentialError, SetupRequiredError)


class Seals(Protocol):
    """The vault, as the settings need it: a secret sealed and opened
    under the label that names its setting."""

    def seal(self, label: str, value: SecretStr) -> Sealed: ...

    def unseal(self, label: str, sealed: Sealed) -> SecretStr: ...


def label(name: str) -> str:
    """The label a secret of the settings is sealed under."""
    return f"setting:{name}"


def is_secret(name: str) -> bool:
    return name in SECRET_FILES


def applying(
    start: Settings,
    source: Source,
    rows: dict[str, StoredSetting],
    seals: Seals | None,
) -> tuple[Settings, tuple[str, ...]]:
    """The settings of ``start`` with the changeable ones as ``rows`` hold
    them, when the database is their source, and the names of the rows
    the checks of the start refuse or the vault cannot open, which are
    left out. The rows are held to the checks as a whole, as they were
    saved, so two values that hold only together are read. When the
    whole is refused, each row alone against the start."""
    if source != "database":
        return start, ()
    read, unread = _read(start, rows)
    update, refused = _held(start, read)
    unread.extend(refused)
    for names in STEPS.values():
        if not any(name in rows for name in names):
            # Not taken yet, as before the keys exist: the configuration's.
            continue
        try:
            values = stored_step(names, rows, seals)
            whole = checked(start, values)
        except (BadRequestError, ValueError, *UNSEALABLE):
            unread.extend(names)
            continue
        update.update({name: getattr(whole, name) for name in values})
    return start.model_copy(update=update), tuple(sorted(unread))


def _read(
    start: Settings, rows: dict[str, StoredSetting]
) -> tuple[dict[str, Any], list[str]]:
    """The value of each changeable setting outside a step as ``rows``
    hold it, and the names of the rows that cannot be read."""
    read: dict[str, Any] = {}
    unread: list[str] = []
    for name in sorted(CHANGEABLE - IN_STEP):
        row = rows.get(name)
        try:
            if ENTRIES[name].adds:
                stored = value_of(row) if row is not None and row.value else []
                value = list(dict.fromkeys([*getattr(start, name), *entries(stored)]))
            else:
                value = value_of(row) if row is not None else default_of(name)
        except (BadRequestError, ValueError):
            unread.append(name)
            continue
        read[name] = value
    return read, unread


def _held(start: Settings, read: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """``read`` held to the checks of the start as a whole, as it was
    saved. When the whole is refused, each value alone against the start,
    and the names of those refused."""
    try:
        whole = checked(start, read)
    except BadRequestError:
        pass
    else:
        return {name: getattr(whole, name) for name in read}, []
    held: dict[str, Any] = {}
    refused: list[str] = []
    for name, value in read.items():
        try:
            held[name] = getattr(checked(start, {name: value}), name)
        except (BadRequestError, ValueError):
            refused.append(name)
    return held, refused


def taken(name: str, rows: dict[str, StoredSetting]) -> bool:
    """Whether the database rules ``name``: an app is taken once a row of
    it is stored, which waits for the keys when it has a secret."""
    step = ENTRIES[name].step
    return step is None or any(each in rows for each in STEPS[step])


def stored_step(
    names: Iterable[str], rows: dict[str, StoredSetting], seals: Seals | None
) -> dict[str, Any]:
    """The settings of a step as ``rows`` hold them. A secret is opened by
    the vault, the file it may be read from is none: the database rules
    it."""
    values: dict[str, Any] = {}
    for name in names:
        row = rows.get(name)
        if is_secret(name):
            values[SECRET_FILES[name]] = None
            if row is None or row.sealed is None:
                values[name] = None
            elif seals is None:
                raise SetupRequiredError("no vault opens a secret of the settings")
            else:
                values[name] = seals.unseal(label(name), row.sealed)
        else:
            values[name] = value_of(row) if row is not None else default_of(name)
    return values


def configured_secret(start: Settings, name: str) -> SecretStr | None:
    """The secret the configuration names for ``name``, from its file if
    one is named, None when it names none."""
    path = getattr(start, SECRET_FILES[name])
    if path is not None:
        try:
            return SecretStr(files.secret_file(path))
        except OSError:
            raise ConflictError(
                f"the file {variable(SECRET_FILES[name])} names cannot be read"
            ) from None
    value: SecretStr | None = getattr(start, name)
    return value if value is not None and value.get_secret_value() else None


def held_outside(start: Settings, name: str) -> str | None:
    """Where the configuration still holds the secret ``name``, as a word
    of the answer: the variable that names it or its file."""
    if getattr(start, SECRET_FILES[name]) is not None:
        return f"the file {variable(SECRET_FILES[name])} names"
    if name in start.model_fields_set:
        return variable(name)
    return None


def value_of(row: StoredSetting) -> Any:
    return default_of(row.name) if row.value is None else json.loads(row.value)


def default_of(name: str) -> Any:
    """The default of ``name``."""
    return Settings.model_fields[name].get_default(call_default_factory=True)


def checked(settings: Settings, values: dict[str, Any]) -> Settings:
    """``settings`` with ``values``, held to every check of the start. A
    refusal names the setting and its rule, as the start does."""
    try:
        return Settings.model_validate({**settings.model_dump(), **values})
    except ValidationError as exc:
        problems = "; ".join(files.problems(Settings, exc))
        raise BadRequestError(f"wrong settings: {problems}") from None


def entries(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise BadRequestError("a list of entries is a list of texts")
    return list(value)


def as_json(value: Any) -> Any:
    """A value as JSON holds it."""
    if isinstance(value, Iterable) and not isinstance(value, str):
        return [str(item) for item in value]
    return value


def written(value: Any) -> str:
    """A value as a line of a settings file writes it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, Iterable) and not isinstance(value, str):
        return json.dumps(as_json(value))
    return str(value)


def said(settings: Settings, name: str) -> str:
    """The value of ``name`` as the record of a change names it: a secret
    ``set`` or ``not set``, never its text."""
    value = getattr(settings, name)
    if is_secret(name):
        return "not set" if value is None else "set"
    return written(value)
