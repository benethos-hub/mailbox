"""The result of another agent on one message, read from its state: the
newest decision it holds, told in the shape a peer is told, or missing
with its reason as a code. The state is opened read-only through the
seam of :mod:`.instances`, for one read. See
docs/mailbox-agents/concept/agent-handover.md.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import ValidationError

from ..errors import MailboxAgentError
from ..records import Classified, Decision, MessageRef
from .instances import Instance, Source, every

__all__ = [
    "NOT_DECIDED",
    "NOT_READABLE",
    "NO_INSTANCE",
    "Result",
    "Results",
    "result_of",
]

# Why a result is missing, besides the code of the error that kept a
# state from being read.
NO_INSTANCE = "no_instance"
NOT_DECIDED = "not_decided"
# A decision in a shape this version does not read, as another version
# of that agent may store it.
NOT_READABLE = "not_readable"
# How long the instances found are taken as they are before a label not
# among them has them looked for again, in seconds.
FRESH = 60.0


@dataclass(frozen=True, slots=True)
class Result:
    """What an agent or instance named by ``label`` decided on a message:
    ``told`` when its state holds a decision, else ``missing`` with a code.
    Never a quote and never a detail of the decision."""

    label: str
    told: Classified | None = None
    missing: str | None = None


def result_of(instance: Instance | None, label: str, ref: MessageRef) -> Result:
    """The newest decision the state of ``instance`` holds for ``ref``, as
    the agent ``label``. Its fields always go along, with whether each
    quote was found. A state that cannot be read is missing with the code
    of its error, one that holds no decision as :data:`NOT_DECIDED`, one
    whose decision does not fit the shape read here as
    :data:`NOT_READABLE`."""
    if instance is None:
        return Result(label, missing=NO_INSTANCE)
    try:
        with instance.open() as store:
            steps = [step for step in store.steps(ref) if step.step == "decision"]
    except MailboxAgentError as exc:
        return Result(label, missing=exc.code)
    if not steps:
        return Result(label, missing=NOT_DECIDED)
    newest = steps[-1]
    try:
        decision = Decision.model_validate(newest.result)
    except ValidationError:
        return Result(label, missing=NOT_READABLE)
    told = Classified.of(label, newest.prompt_version, decision, fields=True)
    return Result(label, told=told)


class Results:
    """The results of other agents, each instance found among those of
    ``sources`` by the agent and instance its state names in its profile,
    wherever it lies. The instances are looked for again when a label is
    not among them, at most once a minute."""

    def __init__(self, sources: Sequence[Source]) -> None:
        self._sources = sources
        self._known: dict[str, Instance] = {}
        self._looked: float | None = None

    def result(self, label: str, ref: MessageRef) -> Result:
        """What the agent or instance ``label`` decided on ``ref``."""
        return result_of(self._instance(label), label, ref)

    def _instance(self, label: str) -> Instance | None:
        stale = self._looked is None or time.monotonic() - self._looked > FRESH
        if label not in self._known and stale:
            self._known = _labelled(self._sources)
            self._looked = time.monotonic()
        return self._known.get(label)


def _labelled(sources: Sequence[Source]) -> dict[str, Instance]:
    """The instances of ``sources`` by the label of the agent their state
    names. One that cannot be read, or names none yet, is left out."""
    found: dict[str, Instance] = {}
    for instance in every(sources):
        try:
            with instance.open() as store:
                profile = store.profile()
        except MailboxAgentError:
            continue
        if profile is None:
            continue
        name = profile.agent
        label = f"{name}/{profile.instance}" if profile.instance else name
        found.setdefault(label, instance)
    return found
