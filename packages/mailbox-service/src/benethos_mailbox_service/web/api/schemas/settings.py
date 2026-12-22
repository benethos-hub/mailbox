"""The settings that apply, as ``GET /v1/settings`` answers them."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ....domain import settings


class ServiceSetting(BaseModel):
    """One setting: one the service reads while it runs, or one read at
    the start that is shown."""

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
        description="For a secret: whether it, or the file it is read "
        "from, is given. True for every other setting, also for one "
        "without a value, whose `value` is null"
    )
    origin: Literal["default", "outside", "changed"] = Field(
        description="Where the value comes from: `default`, `outside` from "
        "the environment or the settings file of the service, or `changed` "
        "while the service runs"
    )
    changeable: bool = Field(
        description="Whether it can be changed while the service runs: the "
        "setting is one that changes there, and the database is its "
        "source. An app of a provider whose secret waits for the keys of "
        "the service is not yet"
    )
    at_start: bool = Field(
        description="Whether it is read at the start alone. It changes in "
        "the configuration, with a restart"
    )
    configured: bool | int | float | str | list[str] | None = Field(
        default=None,
        description="The value the environment or the settings file names "
        "where another one applies, null otherwise",
    )
    fixed: list[str] | None = Field(
        default=None,
        description="For a list that adds to the configuration: the entries "
        "the environment or the settings file names, which always apply",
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
    def of(cls, shown: settings.Shown) -> ServiceSetting:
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
            changeable=shown.changeable,
            at_start=shown.at_start,
            configured=shown.configured,
            fixed=list(shown.fixed) if shown.fixed is not None else None,
        )


class SettingsGroup(BaseModel):
    """Settings that belong together."""

    name: str = Field(description="The name of the group, in lower case")
    title: str = Field(description="The group in a few words")
    description: str = Field(description="What the group holds, in a sentence")
    settings: list[ServiceSetting]


class ServiceSettings(BaseModel):
    """The settings the service reads while it runs, in groups, and a
    group of two read at the start. The others it reads at the start
    alone are not listed."""

    source: Literal["database", "configuration"] = Field(
        description="Where the settings that change while the service runs "
        "come from: the `database`, or the `configuration`, the environment "
        "and the settings file"
    )
    groups: list[SettingsGroup]

    @classmethod
    def of(cls, shown: settings.ShownSettings) -> ServiceSettings:
        return cls(
            source=shown.source,
            groups=[
                SettingsGroup(
                    name=group.name,
                    title=group.title,
                    description=group.description,
                    settings=[ServiceSetting.of(shown) for shown in group.settings],
                )
                for group in shown.groups
            ],
        )
