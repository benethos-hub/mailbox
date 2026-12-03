"""What follows from a category of the chain: the actions of ``then``.

A category names what is done with its mail, each entry one action of
:data:`ACTIONS` with its value, such as ``{"keyword": "agent-bank"}``. An
action reads no mail and asks no model. It sees the decision and
:class:`Placed`, where the message lies and which keywords it carries, and
answers the requests for the executor of the runtime, which stays the lock
on what is done (decided 2026-11-25). ``categorization`` moves no mail
since 2026-12-03: the actor ``filing`` moves it by the keywords set here,
so the one action is a keyword. Another action is a subclass of
:class:`ChainAction` and an entry in :data:`ACTIONS`, without a change to
the rest of the agent. See docs/mailbox-agents/concept/agent-categorization.md.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...contract import (
    FORMER_STAGES,
    KEYWORD_FORM,
    STAGE_ALLOWS,
    Action,
    ActionRequest,
    Placed,
)

__all__ = [
    "ACTIONS",
    "MOVES",
    "ChainAction",
    "Keyword",
    "Stage",
    "held_by_stage",
]

# The stage of an entry as written. keyword is the word of the middle stage
# before 2026-11-27: it is kept as written, so the digest of a list, its
# version, stays the same, and it ranks as suggest.
Stage = Literal["shadow", "suggest", "keyword", "full"]

# The actions of then before 2026-12-03 that moved mail: a list that names
# one is refused with a message that says where moving went.
MOVES = frozenset({"move", "move_below"})


def held_by_stage(stage: Stage | None, action: Action) -> bool:
    """Whether an entry with ``stage`` holds ``action``: its stage does not
    carry the action out, by the table of the executor. A stage only lowers
    what the stage of the agent allows, it never raises it."""
    if stage is None:
        return False
    ranked = FORMER_STAGES.get(stage, stage)
    return action not in STAGE_ALLOWS[ranked]


class Params(BaseModel):
    """The value of an entry, as an action reads it."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class KeywordParams(Params):
    target: str = Field(min_length=1, max_length=100)

    @field_validator("target")
    @classmethod
    def _target(cls, value: str) -> str:
        if not KEYWORD_FORM.fullmatch(value) or not value.startswith("agent-"):
            raise ValueError(
                "a keyword is agent- and lower case letters, digits and dashes"
            )
        return value


def _target_of(params: Params) -> str:
    """The target of an entry."""
    return str(params.model_dump()["target"])


class ChainAction(ABC):
    """One action of ``then``: its name, the form of its value, and the
    actions of the contract it asks for."""

    name: ClassVar[str]
    params: ClassVar[type[Params]]
    primitives: ClassVar[frozenset[Action]]

    def parse(self, value: Any) -> dict[str, Any]:
        """The value of an entry, checked: a text is its target."""
        found = value if isinstance(value, dict) else {"target": value}
        return self.params.model_validate(found).model_dump()

    @abstractmethod
    def requests(
        self, params: Params, placed: Placed, *, held: bool, why: str
    ) -> list[ActionRequest]:
        """The requests for the executor, held when ``held``."""


class Keyword(ChainAction):
    """Set a keyword the list names."""

    name = "keyword"
    params = KeywordParams
    primitives = frozenset({Action.ADD_KEYWORD})

    def requests(
        self, params: Params, placed: Placed, *, held: bool, why: str
    ) -> list[ActionRequest]:
        target = _target_of(params)
        return [
            ActionRequest(
                Action.ADD_KEYWORD, placed.ref, keyword=target, why=why, held=held
            )
        ]


# The actions a list may name, by name.
ACTIONS: dict[str, ChainAction] = {action.name: action for action in (Keyword(),)}
