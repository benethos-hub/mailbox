"""A user's own addresses the MCP server may fetch a file to attach from.

A list is saved as a whole on a page of the UI alone, after the password
once more, and a code or a passkey where the one who saves it has a
second factor (``AuthService.reconfirm``): the holder of
``set_own_attach_urls`` saves their own (``set_own``), an administrator
who may update the user saves the user's (``set_for``). A list the user
holds already asks nothing and saves nothing. The API reads a list and
changes none. Each address follows the rules
``rules.fetch_addresses`` holds, and a change is recorded in the audit
as a change of that user, by whoever made it. What a caller may fetch
from in effect, the installation's list and the user's together, is
``of_caller``, which ``GET /v1/me`` answers.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ...common.urls import allowed_fetch_address
from ...data.models import User
from ...data.storage import UserRepository
from ...errors import NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..auth import AuthService, Proof
from ..rights import Access
from .rules import UserRules, fetch_addresses


@dataclass(frozen=True, slots=True)
class AddressReview:
    """What a save of a list would change, before the proof is asked:
    the list as it would be kept, the addresses it adds and those it
    takes out. ``changed`` also where only the order differs."""

    urls: list[str]
    added: list[str]
    removed: list[str]
    changed: bool


@dataclass(frozen=True, slots=True)
class SavedAddresses:
    """A list as saved: its addresses, and whether it changed. One the
    user held already asked no proof."""

    urls: list[str]
    changed: bool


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
        each address once. For every kind of caller, no right needed. An
        address kept by an earlier version that breaks a rule of this one
        is left out: the page of the list still shows it."""
        try:
            own = self._users.get(access.user_id).attach_urls
        except NotFoundError:
            own = []
        return list(dict.fromkeys([*self.installation(), *filter(_holds, own)]))

    def needs_code(self, access: Access) -> bool:
        """Whether the caller confirms a change with a code or a passkey
        of its second factor as well."""
        return self._auth.has_second_factor(access.user_id)

    def own(self, access: Access) -> list[str]:
        """The caller's own list."""
        access.require("set_own_attach_urls")
        return self._users.get(access.user_id).attach_urls

    def review_own(self, access: Access, urls: list[str]) -> AddressReview:
        """What saving ``urls`` as the caller's own list would change. An
        address that breaks a rule is refused here already."""
        access.require("set_own_attach_urls")
        return _review(self._users.get(access.user_id), urls)

    def review_for(
        self, access: Access, user_id: str, urls: list[str]
    ) -> AddressReview:
        """The same for the list of user ``user_id``."""
        return _review(self._rules.managed(access, "update_user", user_id), urls)

    async def set_own(
        self, access: Access, urls: list[str], proof: Proof
    ) -> SavedAddresses:
        """The caller's own list as ``urls``, after the caller's proof.
        Only the caller's own: no other user is reached through it."""

        def own(now: Access) -> User:
            now.require("set_own_attach_urls")
            return self._users.get(now.user_id)

        return await self._set(access, own, urls, proof)

    async def set_for(
        self, access: Access, user_id: str, urls: list[str], proof: Proof
    ) -> SavedAddresses:
        """The list of user ``user_id`` as ``urls``, by a caller who may
        update that user, after the caller's own proof."""

        def managed(now: Access) -> User:
            return self._rules.managed(now, "update_user", user_id)

        return await self._set(access, managed, urls, proof)

    async def _set(
        self,
        access: Access,
        reached: Callable[[Access], User],
        urls: list[str],
        proof: Proof,
    ) -> SavedAddresses:
        """``reached``: the user whose list it is, for a caller with the
        right to it."""
        user = reached(access)
        # An address that breaks a rule is refused before the proof is
        # asked, so a mistake costs no attempt. An empty field is no entry.
        kept = fetch_addresses(url for url in urls if url.strip())
        if kept == user.attach_urls:
            return SavedAddresses(kept, changed=False)
        rights = self._auth.rights_after(access)
        await self._auth.reconfirm(access, proof.password, proof.code, proof.answer)
        # The proof takes most of a second: the user and the right to it are
        # read again, and the list alone is written, so what an administrator
        # changed meanwhile stays.
        user = reached(rights())
        updated = user.model_copy(update={"attach_urls": kept})
        with self._activity.atomic():
            self._users.set_attach_urls(user.id, kept)
            self._activity.record(
                said.UserChanged(
                    by=Actor.of(access), user=updated, changed=("attach_urls",)
                )
            )
        return SavedAddresses(kept, changed=True)


def _holds(url: str) -> bool:
    """Whether ``url`` follows the rules of an address to fetch from."""
    try:
        allowed_fetch_address(url)
    except ValueError:
        return False
    return True


def _review(user: User, urls: list[str]) -> AddressReview:
    # An empty field is no entry, as for a save.
    kept = fetch_addresses(url for url in urls if url.strip())
    held = user.attach_urls
    return AddressReview(
        urls=kept,
        added=[url for url in kept if url not in held],
        removed=[url for url in held if url not in kept],
        changed=kept != held,
    )
