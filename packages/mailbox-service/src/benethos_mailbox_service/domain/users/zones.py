"""The time zone a user chose for the UI, for themself alone.

Each user reads and sets their own: no right beyond being signed in is
needed, and nobody sets another's. Whoever may read a user reads its
zone as well. Not recorded in the audit, as it is
no act of administration, and not part of the user the API answers
with. None while the user has chosen none: the UI then takes the zone
of the browser.
"""

from __future__ import annotations

from benethos_mailbox_common.times import zones

from ...data.storage import UserRepository
from ...errors import BadRequestError
from ..rights import Access


class ZoneService:
    def __init__(self, users: UserRepository) -> None:
        self._users = users

    def names(self) -> list[str]:
        """The zones to choose from, sorted."""
        return zones.zone_names()

    def zone_of(self, access: Access) -> str | None:
        """The zone the caller chose, None for none."""
        return self._users.zone_of(access.user_id)

    def zone_of_user(self, access: Access, user_id: str) -> str | None:
        """The zone a user chose, None for none, for whoever may read it."""
        access.require("get_user")
        return self._users.zone_of(user_id)

    def set_zone(self, access: Access, name: str) -> str | None:
        """The caller's zone set to ``name``, or to none for an empty one.
        A name the zone data does not know is refused."""
        if name:
            try:
                zones.zone_named(name)
            except ValueError as refused:
                raise BadRequestError(str(refused), "zone") from None
        chosen = name or None
        self._users.set_zone(access.user_id, chosen)
        return chosen
