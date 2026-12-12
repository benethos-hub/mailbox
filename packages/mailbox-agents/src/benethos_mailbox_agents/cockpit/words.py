"""The words of the cockpit for what an agent does: who made a
decision, an action carried out, as the overview counts it, and an
action as a plan, recorded but not carried out. A value in no table
shows as the state keeps it."""

from __future__ import annotations

__all__ = [
    "DECIDERS",
    "MEANS",
    "PLANS",
    "STEPS",
    "decided_by",
    "done_as",
    "planned_as",
    "step_named",
]

# Who made a decision, by the source the state keeps: the rules of the
# agent alone, or the model.
DECIDERS = {"baseline": "the rules", "model": "the model"}
# The steps whose name the state keeps in a word of the code, as a page
# names them. Any other step shows by its name.
STEPS = {"baseline": "the rules alone"}

# What each action carried out means, as the pages say it.
MEANS = {
    "add_keyword": "Keyword set",
    "remove_keyword": "Keyword taken off",
    "move_to_folder": "Moved to the folder",
    "create_folder": "Folder made",
    "draft_forward": "Forward drafted",
    "send_forward": "Forward sent",
    "hand_over": "Handed over",
}
# What each action is called as a plan, recorded and not carried out.
PLANS = {
    "add_keyword": "Set keyword",
    "remove_keyword": "Take off keyword",
    "move_to_folder": "Move to the folder",
    "create_folder": "Make folder",
    "draft_forward": "Draft forward",
    "send_forward": "Send forward",
    "hand_over": "Hand over",
}


def decided_by(source: str) -> str:
    """Who made a decision of ``source``, in words."""
    return DECIDERS.get(source, source)


def step_named(step: str) -> str:
    """A step of a message, as a page names it."""
    return STEPS.get(step, step)


def done_as(action: str) -> str:
    """``action`` carried out, in words."""
    return MEANS.get(action, action)


def planned_as(action: str) -> str:
    """``action`` as a plan, in words."""
    return PLANS.get(action, action)
