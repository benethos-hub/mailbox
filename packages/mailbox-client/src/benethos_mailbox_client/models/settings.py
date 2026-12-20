"""The settings the service reads while it runs, in groups, each with
the value that applies and where it comes from, and a group of two read
at the start."""

from __future__ import annotations

from dataclasses import dataclass

# A value as the service names it. None for a secret.
SettingValue = bool | int | float | str | tuple[str, ...] | None


@dataclass(frozen=True, slots=True)
class ServiceSetting:
    """One setting: ``variable`` names it in the environment, ``type`` is
    ``integer``, ``number``, ``boolean``, ``text``, ``list`` or ``secret``.
    A secret's ``value`` is None, ``set`` says whether it is given.
    ``origin`` is ``default``, ``outside`` when the environment or the
    settings file of the service names it, or ``changed`` while the
    service runs. ``changeable``: it can be changed while the service
    runs. ``at_start``: it is read at the start alone. ``configured``:
    the value the configuration names where another one applies.
    ``fixed``: for a list that adds to the configuration, the entries
    the configuration names, which always apply."""

    name: str
    variable: str
    label: str
    help: str
    type: str
    value: SettingValue
    set: bool
    origin: str
    changeable: bool
    at_start: bool
    minimum: float | None = None
    exclusive_minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] | None = None
    configured: SettingValue = None
    fixed: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class SettingsGroup:
    """Settings that belong together, ``title`` in a few words,
    ``description`` what they hold in a sentence."""

    name: str
    title: str
    description: str
    settings: tuple[ServiceSetting, ...]


@dataclass(frozen=True, slots=True)
class ServiceSettings:
    """The groups, in the order the service names them. ``source`` is
    where the settings that change while the service runs come from:
    ``database`` or ``configuration``."""

    groups: tuple[SettingsGroup, ...]
    source: str
