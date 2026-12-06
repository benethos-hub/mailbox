"""The agent contract: what an agent declares and implements, what it may
reach, and the registry that finds the agents. See
docs/mailbox-agents/concept/agent-contract.md."""

from __future__ import annotations

from .actions import (
    REVERSED_BY,
    STAGE_ALLOWS,
    Action,
    ActionRequest,
    ForwardForm,
    HeldFor,
    Included,
)
from .actor import PASSED_BY, Actor, list_version
from .agent import (
    KEYWORD_FORM,
    Agent,
    HandOverRule,
    Limits,
    Route,
    Shown,
    ShownAction,
    TracePart,
    Trigger,
    label_of,
    state_name,
)
from .chains import ChainFound, chain_problems, circles
from .classifier import Classifier
from .context import (
    NO_ALIKE,
    Alike,
    AlikeTerms,
    Context,
    Items,
    Model,
    Neighbour,
    Reader,
)
from .exemplars import NO_EXEMPLARS, Exemplar, Exemplars
from .lists import CheckedRule, ListRule, On, RuleList, load_list
from .paths import folder_path, from_top
from .placed import Placed
from .prompts import load_prompt
from .registry import discover, load_agent
from .waiting import is_pattern, waits_for

__all__ = [
    "KEYWORD_FORM",
    "NO_ALIKE",
    "NO_EXEMPLARS",
    "PASSED_BY",
    "REVERSED_BY",
    "STAGE_ALLOWS",
    "Action",
    "Actor",
    "ActionRequest",
    "ChainFound",
    "CheckedRule",
    "Agent",
    "Alike",
    "AlikeTerms",
    "Exemplar",
    "Exemplars",
    "ForwardForm",
    "HeldFor",
    "Included",
    "HandOverRule",
    "Classifier",
    "Context",
    "Items",
    "ListRule",
    "Limits",
    "Model",
    "Neighbour",
    "On",
    "Placed",
    "Reader",
    "Route",
    "RuleList",
    "Shown",
    "ShownAction",
    "TracePart",
    "Trigger",
    "chain_problems",
    "circles",
    "discover",
    "folder_path",
    "from_top",
    "is_pattern",
    "list_version",
    "load_list",
    "load_agent",
    "load_prompt",
    "label_of",
    "state_name",
    "waits_for",
]
