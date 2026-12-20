"""The settings that apply, as ``GET /v1/settings`` answers them."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ....domain import system


class ServiceSetting(BaseModel):
    """One setting the service reads while it runs."""

    name: str = Field(description="The name of the setting, in lower case")
    variable: str = Field(description="The variable of the environment that names it")
    label: str = Field(description="What it sets, in a few words")
    help: str = Field(description="A line on what it does")
    type: Literal["integer", "number", "boolean", "text", "list", "secret"] = Field(
        description="What it holds. A `secret` never shows its value"
    )
    value: bool | int | float | str | list[str] | None = Field(
        description="The value that applies. Null for a secret, and for a "
        "setting without one"
    )
    set: bool = Field(
        description="Whether it has a value. For a secret: whether it, or "
        "the file it is read from, is given"
    )
    origin: Literal["default", "outside"] = Field(
        description="`default`, or `outside` when the environment or the "
        "settings file of the service names it"
    )
    minimum: float | None = Field(
        default=None, description="The least value it takes, where it has one"
    )
    exclusive_minimum: float | None = Field(
        default=None, description="The value it must be above, where it has one"
    )
    maximum: float | None = Field(
        default=None, description="The largest value it takes, where it has one"
    )
    choices: list[str] | None = Field(
        default=None, description="The values it takes, where they are fixed"
    )

    @classmethod
    def of(cls, shown: system.Shown) -> ServiceSetting:
        return cls(
            name=shown.name,
            variable=shown.variable,
            label=shown.label,
            help=shown.help,
            type=shown.kind,
            value=shown.value,
            set=shown.set,
            origin=shown.origin,
            minimum=shown.minimum,
            exclusive_minimum=shown.exclusive_minimum,
            maximum=shown.maximum,
            choices=list(shown.choices) if shown.choices is not None else None,
        )


class SettingsGroup(BaseModel):
    """Settings that belong together."""

    name: str = Field(description="The name of the group, in lower case")
    title: str = Field(description="The group in a few words")
    settings: list[ServiceSetting]


class ServiceSettings(BaseModel):
    """The settings the service reads while it runs, in groups. Those it
    reads at the start alone are not listed."""

    groups: list[SettingsGroup]

    @classmethod
    def of(cls, groups: list[system.ShownGroup]) -> ServiceSettings:
        return cls(
            groups=[
                SettingsGroup(
                    name=group.name,
                    title=group.title,
                    settings=[ServiceSetting.of(shown) for shown in group.settings],
                )
                for group in groups
            ]
        )
