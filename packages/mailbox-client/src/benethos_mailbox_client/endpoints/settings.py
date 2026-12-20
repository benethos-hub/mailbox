"""The settings the service reads while it runs, and two read at the
start, read into ``ServiceSettings``."""

from __future__ import annotations

from typing import Any

from ..calls import Call, path
from ..models import ServiceSetting, ServiceSettings, SettingsGroup
from ..models.settings import SettingValue


def get_settings() -> Call[ServiceSettings]:
    """The settings that apply and where each comes from. A secret says
    whether it is set, never its value. Needs the right `get_settings`,
    and the service refuses a caller that came through a connected app."""
    return Call("GET", path("settings"), _settings)


def _settings(found: dict[str, Any]) -> ServiceSettings:
    return ServiceSettings(
        groups=tuple(
            SettingsGroup(
                name=str(group["name"]),
                title=str(group["title"]),
                description=str(group["description"]),
                settings=tuple(_setting(s) for s in group["settings"]),
            )
            for group in found["groups"]
        ),
        source=str(found["source"]),
    )


def _setting(found: dict[str, Any]) -> ServiceSetting:
    choices = found.get("choices")
    fixed = found.get("fixed")
    return ServiceSetting(
        name=str(found["name"]),
        variable=str(found["variable"]),
        label=str(found["label"]),
        help=str(found["help"]),
        type=str(found["type"]),
        value=_value(found.get("value")),
        set=bool(found["set"]),
        origin=str(found["origin"]),
        changeable=bool(found["changeable"]),
        at_start=bool(found["at_start"]),
        minimum=_number(found.get("minimum")),
        exclusive_minimum=_number(found.get("exclusive_minimum")),
        maximum=_number(found.get("maximum")),
        choices=tuple(str(c) for c in choices) if choices is not None else None,
        configured=_value(found.get("configured")),
        fixed=tuple(str(f) for f in fixed) if fixed is not None else None,
    )


def _value(value: Any) -> SettingValue:
    if isinstance(value, list):
        return tuple(str(item) for item in value)
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return str(value)


def _number(value: Any) -> float | None:
    return None if value is None else float(value)
