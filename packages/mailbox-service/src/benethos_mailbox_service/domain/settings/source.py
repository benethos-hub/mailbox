"""Where the settings that change come from
(docs/mailbox-service/concept/settings.md 7.10): the database made their
source with the values the configuration names, at the first start of an
installation or by an import, and the configuration made it again.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from ...data.storage import StoredSetting
from ...errors import ConflictError
from ..activity import SERVICE, Actor
from ..activity import system as told
from .register import CHANGEABLE, variable
from .state import StoredState
from .values import IN_STEP, as_json, value_of, written


@dataclass(frozen=True, slots=True)
class Imported:
    """What an import took, and what it took over a stored value.
    ``outside``: where the configuration still holds a secret it took,
    for the operator to remove it there."""

    taken: tuple[str, ...]
    overwritten: tuple[str, ...]
    outside: tuple[str, ...] = ()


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
            self._from_configuration(name)
            for name in sorted(CHANGEABLE - IN_STEP)
            if name not in applied.rows
        ]
        missing, outside = self._state.apps.missing(applied.rows)
        rows += missing
        if rows:
            taken = tuple(row.name for row in rows if row.origin == "outside")
            self._state.store.write(rows)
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
        others = [
            name
            for name in sorted(CHANGEABLE - IN_STEP)
            if (row := applied.rows.get(name)) is not None
            and (named := self._state.named(name)) is not None
            and as_json(value_of(row)) != as_json(named)
        ]
        others += self._state.apps.named_otherwise(applied.settings, applied.rows)
        return tuple(sorted(others))

    def import_settings(self, by: Actor, *, overwrite: bool = False) -> Imported:
        """The database made the source, with each changeable setting the
        configuration names. A stored value the configuration names
        otherwise is named and nothing changes, unless ``overwrite``."""
        applied = self._state.base()
        rows: list[StoredSetting] = []
        others: list[str] = []
        for name in sorted(CHANGEABLE - IN_STEP):
            row = applied.rows.get(name)
            named = self._state.named(name)
            if named is None:
                if row is None:
                    rows.append(self._state.row(name, None, "default"))
                continue
            if row is not None and as_json(value_of(row)) != as_json(named):
                others.append(name)
                if not overwrite:
                    continue
            rows.append(self._state.row(name, json.dumps(as_json(named)), "outside"))
        taken, others_too, outside = self._state.apps.imported(
            applied.rows, applied.settings, overwrite
        )
        rows += taken
        others = sorted([*others, *others_too])
        if others and not overwrite:
            raise ConflictError(
                "the database holds other values for "
                f"{', '.join(others)}: import with the word to overwrite them"
            )
        done = Imported(
            tuple(row.name for row in rows if row.origin == "outside"),
            tuple(others),
            tuple(outside),
        )
        with self._state.activity.atomic():
            self._state.store.write(rows, source="database")
            self._state.activity.record(
                told.SettingsImported(
                    by=by, taken=done.taken, overwritten=done.overwritten
                )
            )
        self._state.moved()
        return done

    def use_file(self, by: Actor) -> list[str]:
        """The configuration made the source again. The rows stay. Answers
        the line a settings file needs for each setting whose value would
        change by it."""
        applied = self._state.base()
        if applied.source != "database":
            raise ConflictError("the settings come from the configuration already")
        lines = [
            f"{variable(name)}={written(getattr(applied.settings, name))}"
            for name in sorted(CHANGEABLE - IN_STEP)
            if as_json(getattr(applied.settings, name))
            != as_json(getattr(self._state.start, name))
        ]
        lines += self._state.apps.file_lines(applied.settings)
        with self._state.activity.atomic():
            self._state.store.write([], source="configuration")
            self._state.activity.record(told.SettingsSourceChanged(by=by))
        self._state.moved()
        return lines

    def _from_configuration(self, name: str) -> StoredSetting:
        named = self._state.named(name)
        if named is None:
            return self._state.row(name, None, "default")
        return self._state.row(name, json.dumps(as_json(named)), "outside")
