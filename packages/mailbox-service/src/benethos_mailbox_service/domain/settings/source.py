"""Where the settings that change come from
(docs/mailbox-service/concept/settings.md 7.10): the database made their
source with the values the configuration names, at the first start of an
installation or by an import, and the configuration made it again.
"""

from __future__ import annotations

from dataclasses import dataclass

from ...data.storage import StoredSetting
from ...errors import ConflictError
from ..activity import SERVICE, Actor
from ..activity import system as told
from .register import CHANGEABLE
from .state import Applied, StoredState
from .values import IN_STEP, Read, as_json, line_of, value_of


@dataclass(frozen=True, slots=True)
class Imported:
    """What an import took, and what it took over a stored value.
    ``outside``: where the configuration still holds a secret it took,
    for the operator to remove it there."""

    taken: tuple[str, ...]
    overwritten: tuple[str, ...]
    outside: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UsedFile:
    """What the way back to the configuration leaves to do. ``lines``: the
    line a settings file needs for each setting whose value changes by it.
    ``unread``: the settings whose row this version cannot read, so no
    line says what it held."""

    lines: tuple[str, ...]
    unread: tuple[str, ...] = ()


class SettingsSource:
    """The source of the settings of ``state``, and its change."""

    def __init__(self, state: StoredState) -> None:
        self._state = state

    def take_once(self) -> None:
        """At the start of a service: a row for each changeable setting
        that has none, with the value the configuration names or the
        default. Then one line for each the configuration names with
        another value than the one that applies."""
        applied = self._state.fresh()
        if applied.source != "database":
            return
        rows = [
            self._state.from_configuration(name)
            for name in sorted(CHANGEABLE - IN_STEP)
            if name not in applied.rows
        ]
        missing, outside = self._state.apps.missing(applied.rows, applied.settings)
        rows += missing
        if rows:
            self._state.together(applied, rows)
            taken = tuple(row.name for row in rows if row.origin == "outside")
            self._state.store.write(rows, at=applied.counter)
            if taken:
                self._state.activity.record(
                    told.SettingsTaken(by=SERVICE, taken=taken, outside=tuple(outside))
                )
            applied = self._state.fresh()
        named_otherwise = [
            name
            for name in sorted(CHANGEABLE - IN_STEP)
            if (named := self._state.named(name)) is not None
            and as_json(named) != as_json(getattr(applied.settings, name))
        ]
        named_otherwise += self._state.apps.named_otherwise(applied.settings)
        for name in sorted(named_otherwise):
            self._state.activity.record(
                told.SettingNamedOtherwise(by=SERVICE, setting=name)
            )

    def import_others(self) -> tuple[str, ...]:
        """The settings an import would take over another stored value."""
        applied = self._state.base()
        stored = self._state.stored(applied.rows)
        others = [
            name
            for name in sorted(CHANGEABLE - IN_STEP)
            if self._otherwise(applied, stored, name)
        ]
        others += self._state.apps.imported(applied.rows, stored, False).others
        return tuple(sorted(others))

    def _otherwise(self, applied: Applied, stored: Read, name: str) -> bool:
        """Whether the row of ``name`` holds another value than the one an
        import takes. A row this version cannot read does."""
        row = applied.rows.get(name)
        if row is None or name in stored.unread:
            return row is not None
        named = self._state.named(name)
        return named is not None and as_json(value_of(row)) != as_json(named)

    def import_settings(self, by: Actor, *, overwrite: bool = False) -> Imported:
        """The database made the source, with each changeable setting the
        configuration names. A stored value the configuration names
        otherwise, and one this version cannot read, is named and nothing
        changes, unless ``overwrite``. What comes out is held to the checks
        as a whole."""
        applied = self._state.base()
        stored = self._state.stored(applied.rows)
        rows: list[StoredSetting] = []
        others: list[str] = []
        for name in sorted(CHANGEABLE - IN_STEP):
            otherwise = self._otherwise(applied, stored, name)
            if otherwise:
                others.append(name)
            elif name in applied.rows and self._state.named(name) is None:
                continue
            rows.append(self._state.from_configuration(name))
        apps = self._state.apps.imported(applied.rows, stored, overwrite)
        rows += apps.rows
        others = sorted([*others, *apps.others])
        if others and not overwrite:
            raise ConflictError(
                "the database holds other values for "
                f"{', '.join(others)}: import with the word to overwrite them"
            )
        self._state.together(applied, rows)
        done = Imported(
            tuple(row.name for row in rows if row.origin == "outside"),
            tuple(others),
            tuple(apps.outside),
        )
        with self._state.activity.atomic():
            self._state.store.write(rows, source="database", at=applied.counter)
            self._state.activity.record(
                told.SettingsImported(
                    by=by, taken=done.taken, overwritten=done.overwritten
                )
            )
        self._state.moved()
        return done

    def use_file(self, by: Actor) -> UsedFile:
        """The configuration made the source again. The rows stay."""
        applied = self._state.base()
        if applied.source != "database":
            raise ConflictError("the settings come from the configuration already")
        lines = [
            line_of(applied.settings, name)
            for name in sorted(CHANGEABLE - IN_STEP)
            if as_json(getattr(applied.settings, name))
            != as_json(getattr(self._state.start, name))
        ]
        lines += self._state.apps.file_lines(applied.settings)
        with self._state.activity.atomic():
            self._state.store.write([], source="configuration", at=applied.counter)
            self._state.activity.record(told.SettingsSourceChanged(by=by))
        self._state.moved()
        return UsedFile(tuple(lines), applied.unread)
