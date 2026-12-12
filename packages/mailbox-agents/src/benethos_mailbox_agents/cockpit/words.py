"""The words of the cockpit for what an agent does: an action carried
out, as the overview counts it, and an action as a plan, recorded but
not carried out. An action in neither table shows as the state keeps
it."""

from __future__ import annotations

__all__ = ["MEANS", "PLANS", "done_as", "planned_as"]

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


def done_as(action: str) -> str:
    """``action`` carried out, in words."""
    return MEANS.get(action, action)


def planned_as(action: str) -> str:
    """``action`` as a plan, in words."""
    return PLANS.get(action, action)
