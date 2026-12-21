"""A user's own addresses the MCP server may fetch a file to attach from.

Two ways change a list, each on a page of the UI alone and each after
the password once more, and a code or a passkey where the one who
changes it has a second factor (``AuthService.reconfirm``): the holder
of ``set_own_attach_urls`` sets their own (``set_own``), an
administrator who may update the user sets the user's (``set_for``).
The API reads a list and changes none. Each address follows the rules
``rules.fetch_addresses`` holds, and a change is recorded in the audit
as a change of that user, by whoever made it. What a caller may fetch
from in effect, the installation's list and the user's together, is
``of_caller``, which ``GET /v1/me`` answers.
"""

from __future__ import annotations

from collections.abc import Callable

from ...data.models import User
from ...data.storage import UserRepository
from ...errors import NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..auth import Answer, AuthService
from ..rights import Access
from .rules import UserRules, fetch_addresses


class AttachUrlService:
    def __init__(
        self,
        users: UserRepository,
        activity: ActivityLog,
        installation: Callable[[], list[str]],
        auth: AuthService,
        rules: UserRules,
    ) -> None:
        self._users = users
        self._activity = activity
        # The setting attach_urls as it applies now, read at each call.
        self._installation = installation
        self._auth = auth
        self._rules = rules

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

    def needs_code(self, access: Access) -> bool:
        """Whether the caller confirms a change with a code or a passkey
        of its second factor as well."""
        return self._auth.has_second_factor(access.user_id)

    def own(self, access: Access) -> list[str]:
        """The caller's own list."""
        access.require("set_own_attach_urls")
        return self._users.get(access.user_id).attach_urls

    async def set_own(
        self,
        access: Access,
        urls: list[str],
        password: str,
        code: str = "",
        answer: Answer | None = None,
    ) -> User:
        """The caller's own list set to ``urls``, each once in its order,
        after the caller's proof. Only the caller's own: no other user is
        reached through it."""
        access.require("set_own_attach_urls")
        user = self._users.get(access.user_id)
        return await self._set(access, user, urls, password, code, answer)

    async def set_for(
        self,
        access: Access,
        user_id: str,
        urls: list[str],
        password: str,
        code: str = "",
        answer: Answer | None = None,
    ) -> User:
        """The list of user ``user_id`` set to ``urls`` by a caller who may
        update that user, after the caller's own proof."""
        user = self._rules.managed(access, "update_user", user_id)
        return await self._set(access, user, urls, password, code, answer)

    async def _set(
        self,
        access: Access,
        user: User,
        urls: list[str],
        password: str,
        code: str,
        answer: Answer | None,
    ) -> User:
        # A list that breaks a rule is refused before the proof is asked,
        # so a mistyped address costs no attempt.
        kept = fetch_addresses(urls)
        await self._auth.reconfirm(access, password, code, answer)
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
