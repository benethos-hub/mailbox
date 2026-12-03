"""The agent contract: what an agent declares and implements, what it may
reach, and the registry that finds the agents. See
docs/mailbox-agents/concept/agent-contract.md."""

from __future__ import annotations

from .actions import (
    FORMER_STAGES,
    REVERSED_BY,
    STAGE_ALLOWS,
    Action,
    ActionRequest,
    ForwardForm,
    Included,
)
from .actor import PASSED_BY, Actor, list_version
from .agent import (
    KEYWORD_FORM,
    Agent,
    HandOverRule,
    Limits,
    Requires,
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
from .context import Context, Items, Model, Reader
from .paths import folder_path, from_top
from .placed import Placed
from .prompts import load_prompt
from .registry import discover, load_agent
from .waiting import is_pattern, waits_for

__all__ = [
    "FORMER_STAGES",
    "KEYWORD_FORM",
    "PASSED_BY",
    "REVERSED_BY",
    "STAGE_ALLOWS",
    "Action",
    "Actor",
    "ActionRequest",
    "ChainFound",
    "Agent",
    "ForwardForm",
    "Included",
    "HandOverRule",
    "Classifier",
    "Context",
    "Items",
    "Limits",
    "Model",
    "Placed",
    "Reader",
    "Requires",
    "Route",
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
    "load_agent",
    "load_prompt",
    "label_of",
    "state_name",
    "waits_for",
]
