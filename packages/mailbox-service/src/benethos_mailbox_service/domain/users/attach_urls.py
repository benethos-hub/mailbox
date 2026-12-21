"""A user's own addresses the MCP server may fetch a file to attach from,
for the holder of ``set_own_attach_urls``.

Each holder reads and sets their own list alone, by the rules of an
administrator's change on the user (``rules.fetch_addresses``), and the
change is recorded in the audit as a change of that user, with the user
as the actor. An administrator sets any user's list through
``UserService``. What a caller may fetch from in effect, the
installation's list and the user's together, is ``of_caller``, which
``GET /v1/me`` answers.
"""

from __future__ import annotations

from collections.abc import Callable

from ...data.models import User
from ...data.storage import UserRepository
from ...errors import NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..rights import Access
from .rules import fetch_addresses


class AttachUrlService:
    def __init__(
        self,
        users: UserRepository,
        activity: ActivityLog,
        installation: Callable[[], list[str]],
    ) -> None:
        self._users = users
        self._activity = activity
        # The setting attach_urls as it applies now, read at each call.
        self._installation = installation

    def installation(self) -> list[str]:
        """The setting ``attach_urls`` as it applies now."""
        return list(self._installation())

    def of_caller(self, access: Access) -> list[str]:
        """Where the caller may have a file fetched from: the setting
        ``attach_urls`` as it applies now first, then the user's own list,
        each address once. For every kind of caller, no right needed."""
        try:
            own = self._users.get(access.user_id).attach_urls
        except NotFoundError:
            own = []
        return list(dict.fromkeys([*self.installation(), *own]))

    def own(self, access: Access) -> list[str]:
        """The caller's own list."""
        access.require("set_own_attach_urls")
        return self._users.get(access.user_id).attach_urls

    def set_own(self, access: Access, urls: list[str]) -> User:
        """The caller's own list set to ``urls``, each once in its order.
        Only the caller's own: no other user is reached through it."""
        access.require("set_own_attach_urls")
        user = self._users.get(access.user_id)
        kept = fetch_addresses(urls)
        if kept == user.attach_urls:
            return user
        updated = user.model_copy(update={"attach_urls": kept})
        with self._activity.atomic():
            self._users.save(updated)
            self._activity.record(
                said.UserChanged(
                    by=Actor.of(access), user=updated, changed=("attach_urls",)
                )
            )
        return updated
