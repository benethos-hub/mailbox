"""Everything about a time, one question per module: what time it is
(``clock``), which zone is meant (``zones``), how a person reads a time
(``shown``), how a program writes one (``stamps``) and what stands in a
form field (``typed``). The standard library only, with the zone data of
the extra ``times`` where the system has none.

The base group: a module of another group may import it, and it imports
no other group. Callers import the modules from here,
``from benethos_mailbox_common.times import zones``."""

from __future__ import annotations

from . import clock, shown, stamps, typed, zones

__all__ = ["clock", "shown", "stamps", "typed", "zones"]
