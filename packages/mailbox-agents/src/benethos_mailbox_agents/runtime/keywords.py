"""A keyword set or taken off: what the executor checks and plans for it.
:mod:`.actions` decides, :mod:`.kinds` names this module for the two
actions of a keyword."""

from __future__ import annotations

from ..contract import Action, ActionRequest, Agent
from ..errors import ActionRefusedError
from ..records import MailMessage
from .outcomes import Plan

__all__ = ["admissible", "plan"]


def admissible(agent: Agent, request: ActionRequest) -> None:
    """Refuse a keyword that is not one of the agent's own."""
    if not request.keyword or request.keyword not in agent.keywords():
        raise ActionRefusedError("an agent sets and takes off its own keywords only")


def plan(request: ActionRequest, message: MailMessage) -> Plan | None:
    """The keyword with the keywords the message carries before, or None
    when it carries it already, or not, as asked."""
    keyword = request.keyword or ""  # never empty, admissible checked it
    if (request.action is Action.ADD_KEYWORD) == message.has_keyword(keyword):
        return None
    return Plan(keyword, {"keywords": list(message.keywords)}, keyword)
