"""The state file: its tables, the old steps of its file and its
revisions, one database per agent on the storage of mailbox-common. See
docs/mailbox-agents/concept/state.md."""

from __future__ import annotations

from . import instances
from .actions import ActionRow, OpenSend
from .catalogue import LOGIN, READER, Found, Server, states_on
from .days import Day, DayAction, DayDecision, Done, Unchecked
from .examples import Example
from .instances import Files, Instance, OnServer, Servers, Source, StateFile
from .listing import Narrowed, Position
from .messages import STATES, MessageRow, State
from .migrations import MIGRATIONS
from .results import (
    NO_INSTANCE,
    NOT_DECIDED,
    NOT_READABLE,
    Result,
    Results,
    result_of,
)
from .revisions import SCHEMA_VERSION
from .shape import SHAPE
from .store import Migrated, Store, Waiting, earlier_file, path_for

__all__ = [
    "LOGIN",
    "MIGRATIONS",
    "NOT_DECIDED",
    "NOT_READABLE",
    "NO_INSTANCE",
    "READER",
    "SCHEMA_VERSION",
    "SHAPE",
    "STATES",
    "ActionRow",
    "Day",
    "DayAction",
    "DayDecision",
    "Done",
    "Example",
    "Files",
    "Found",
    "Instance",
    "MessageRow",
    "OpenSend",
    "Migrated",
    "Narrowed",
    "OnServer",
    "Position",
    "Result",
    "Results",
    "Server",
    "Servers",
    "Source",
    "State",
    "StateFile",
    "Store",
    "Unchecked",
    "Waiting",
    "earlier_file",
    "instances",
    "path_for",
    "result_of",
    "states_on",
]
