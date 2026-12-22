"""The process of one agent: its start, its state file, its metrics, its
stop."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

from ..activity import Activity, Failure


@dataclass(frozen=True, slots=True, kw_only=True)
class Started(Activity):
    name: ClassVar[str] = "started"

    version: str
    stage: str

    def says(self) -> str:
        return f"started version {self.version} in stage {self.stage}"


@dataclass(frozen=True, slots=True, kw_only=True)
class DecidesAnew(Activity):
    """The agent acts in ``stage`` under a prompt version or a model alias
    that differs from its last start: no evaluation of the earlier one says
    anything of it. Written once, at the start that finds it so."""

    name: ClassVar[str] = "decides_anew"
    level: ClassVar[int] = logging.WARNING

    stage: str
    prompt: str
    prompt_before: str
    model: str
    model_before: str

    def says(self) -> str:
        changed = []
        if self.prompt != self.prompt_before:
            changed.append(f"prompt version {self.prompt} after {self.prompt_before}")
        if self.model != self.model_before:
            changed.append(f"model {self.model} after {self.model_before}")
        return (
            f"starts in stage {self.stage} with {' and '.join(changed)}: "
            "evaluate it, in stage shadow until then"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Stopped(Activity):
    name: ClassVar[str] = "stopped"

    reason: str

    def says(self) -> str:
        return "stopped"

    def why(self) -> str | None:
        return self.reason


@dataclass(frozen=True, slots=True, kw_only=True)
class Migrated(Activity):
    """The state file was made, or brought from schema ``before`` to
    ``after``. The notes are the steps' own, words of code."""

    name: ClassVar[str] = "migrated"

    before: int
    after: int
    notes: tuple[str, ...]

    def says(self) -> str:
        if self.before == 0:
            return f"made its state file at schema {self.after}"
        return f"migrated its state file from schema {self.before} to {self.after}"

    def why(self) -> str | None:
        return ", ".join(self.notes) or None


@dataclass(frozen=True, slots=True, kw_only=True)
class DatabaseClosed(Activity):
    """At the start on a server: the database closed to every other role
    where the agent's role owns it, CONNECT taken from ``revoked`` roles
    it no longer names, and the read given to ``readers`` roles. No name
    of a role."""

    name: ClassVar[str] = "database_closed"

    owner: bool
    readers: int
    revoked: int

    def says(self) -> str:
        if self.owner:
            return (
                f"closed its database to every other role, {self.readers} may"
                f" read it, {self.revoked} no longer"
            )
        return (
            f"gave {self.readers} roles the read of its database, which it"
            " does not own, so others may connect to it"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class MetricsServing(Activity):
    name: ClassVar[str] = "metrics_serving"

    port: int

    def says(self) -> str:
        return f"began serving metrics on port {self.port}"


@dataclass(frozen=True, slots=True, kw_only=True)
class A2AServing(Activity):
    name: ClassVar[str] = "a2a_serving"

    port: int

    def says(self) -> str:
        return f"began serving peers over A2A on port {self.port}"


@dataclass(frozen=True, slots=True, kw_only=True)
class CockpitServing(Activity):
    name: ClassVar[str] = "cockpit_serving"

    port: int
    named: bool

    def says(self) -> str:
        return f"began serving its pages on port {self.port}"

    def why(self) -> str | None:
        if self.named:
            return None
        return "ids only, as no mailbox service is set"


@dataclass(frozen=True, slots=True, kw_only=True)
class CockpitFailed(Failure):
    """A page of the cockpit met an error no page expects. The page says
    so, the line names the error by its class alone."""

    name: ClassVar[str] = "cockpit_failed"

    def says(self) -> str:
        return "failed to answer a page"
