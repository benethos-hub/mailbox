"""The settings the service reads while it runs, in groups, each with
the value that applies and where it comes from."""

from __future__ import annotations

from dataclasses import dataclass

# A value as the service names it. None for a secret.
SettingValue = bool | int | float | str | tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class ServiceSetting:
    """One setting: ``variable`` names it in the environment, ``type`` is
    ``integer``, ``number``, ``boolean``, ``text``, ``list`` or ``secret``.
    A secret's ``value`` is None, ``set`` says whether it is given.
    ``origin`` is ``default``, or ``outside`` when the environment or the
    settings file of the service names it."""

    name: str
    variable: str
    label: str
    help: str
    type: str
    value: SettingValue
    set: bool
    origin: str
    minimum: float | None = None
    exclusive_minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class SettingsGroup:
    """Settings that belong together, ``title`` in a few words."""

    name: str
    title: str
    settings: tuple[ServiceSetting, ...]


@dataclass(frozen=True, slots=True)
class ServiceSettings:
    """The groups, in the order the service names them."""

    groups: tuple[SettingsGroup, ...]
