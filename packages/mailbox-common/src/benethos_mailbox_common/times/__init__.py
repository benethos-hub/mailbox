"""Time zones by their names, the forms a time is shown in, and a time
a person typed, read in their zone. The standard library only, with the
zone data of the extra ``times`` where the system has none. Callers
import the modules from here,
``from benethos_mailbox_common.times import zones``."""

from __future__ import annotations

from . import shown, typed, zones

__all__ = ["shown", "typed", "zones"]
