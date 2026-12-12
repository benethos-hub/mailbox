"""Time zones by their names and the forms a time is shown in. The
standard library only, with the zone data of the extra ``times`` where
the system has none. Callers import the modules from here,
``from benethos_mailbox_common.times import zones``."""

from __future__ import annotations

from . import shown, zones

__all__ = ["shown", "zones"]
