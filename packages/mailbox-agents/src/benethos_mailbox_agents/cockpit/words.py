"""The words of the cockpit for what an agent does: who made a
decision, an action carried out, as the overview counts it, and an
action as a plan, recorded but not carried out. A value in no table
shows as the state keeps it. And the colour of the tag of an end."""

from __future__ import annotations

__all__ = [
    "DECIDERS",
    "END_TAGS",
    "MEANS",
    "PLANS",
    "SENT_ONLY",
    "STEPS",
    "decided_by",
    "done_as",
    "end_tag",
    "named_as",
    "planned_as",
    "step_named",
]

# Who made a decision, by the source the state keeps: the rules of the
# agent alone, or the model.
DECIDERS = {"baseline": "the rules", "model": "the model"}
# The steps whose name the state keeps in a word of the code, as a page
# names them. Any other step shows by its name.
STEPS = {"baseline": "the rules alone"}

# The actions that count as done only once they were sent: carried out,
# they were given to the outbox.
SENT_ONLY = frozenset({"send_forward"})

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


def named_as(action: str, executed: bool, ended: str | None) -> str:
    """``action`` in words as the overview counts it: carried out once it
    ran, and one of :data:`SENT_ONLY` once it was sent. Before that it
    reads as a plan."""
    if executed and (action not in SENT_ONLY or ended == "sent"):
        return done_as(action)
    return planned_as(action)


# The class of the tag of an end, by the end the state keeps: a send that
# went is a success, one that failed or was cancelled is not. Any other
# end, unclear, gone, no answer yet or one nobody knows, and a send that
# waits, is a warning, never a success.
END_TAGS = {"sent": "ok", "failed": "bad", "cancelled": "bad"}


def end_tag(ended: str | None) -> str:
    """The class of the tag of the end ``ended``, ``warn`` for none."""
    return END_TAGS.get(ended or "", "warn")
