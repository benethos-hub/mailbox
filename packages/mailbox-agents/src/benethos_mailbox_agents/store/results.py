"""The result of another agent on one message, read from its state: the
newest decision it holds, told in the shape a peer is told, or missing
with its reason as a code. The state is opened read-only through the
seam of :mod:`.instances`, for one read. See
docs/mailbox-agents/concept/agent-handover.md.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..errors import MailboxAgentError
from ..records import LABEL, Classified, Decision, MessageRef
from .instances import Instance

__all__ = ["NOT_DECIDED", "NO_INSTANCE", "Result", "result_of"]

# Why a result is missing, besides the code of the error that kept a
# state from being read.
NO_INSTANCE = "no_instance"
NOT_DECIDED = "not_decided"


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
    of its error, one that holds no decision as :data:`NOT_DECIDED`."""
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
    decision = Decision.model_validate(newest.result)
    found = {item.field: item.found is True for item in decision.evidence}
    return Result(
        label,
        told=Classified(
            agent=label,
            version=newest.prompt_version,
            label=decision.label,
            source=decision.source,
            fields=dict(decision.fields),
            found={LABEL: found.get(LABEL, True)}
            | {name: found.get(name, True) for name in decision.fields},
            refused=decision.refused,
        ),
    )
