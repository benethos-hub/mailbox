"""One change of a user: checked within the caller's rights, then made
in the caller's transaction. What ``update_user`` and a batch of the
users list share."""

from __future__ import annotations

from dataclasses import dataclass

from ...data.models import Grant, User
from ...data.storage import UserRepository
from ...errors import ConflictError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..auth import AuthService
from ..rights import Access
from .rules import UserRules, described, named, require_no_connection


@dataclass(frozen=True)
class Planned:
    """A change of a user, checked and not made yet."""

    before: User
    after: User
    # The fields that differ.
    changed: tuple[str, ...]


class UserChanges:
    def __init__(
        self,
        users: UserRepository,
        auth: AuthService,
        rules: UserRules,
        activity: ActivityLog,
    ) -> None:
        self._users = users
        self._auth = auth
        self._rules = rules
        self._activity = activity

    def plan(
        self,
        access: Access,
        user_id: str,
        *,
        name: str | None = None,
        roles: list[str] | None = None,
        service: list[str] | None = None,
        grants: list[Grant] | None = None,
        disabled: bool | None = None,
        ui_sign_in: bool | None = None,
        description: str | None = None,
    ) -> Planned:
        """The change ``update_user`` makes, checked within the caller's
        rights, but for the administrator left: that one counts every user
        a change touches."""
        user = self._rules.managed(access, "update_user", user_id)
        if user.ui_sign_in and ui_sign_in is False:
            # It deletes the password and the second factor.
            require_no_connection(access)
        if name is not None:
            name = named("a user", name)
            self.require_free(name, user_id)
        if user_id == access.user_id:
            if disabled:
                raise ConflictError("a user cannot disable itself")
            if ui_sign_in is False:
                raise ConflictError("a user cannot take its own UI sign-in")
        changes: dict[str, object] = {
            key: value
            for key, value in {
                "name": name,
                "roles": roles,
                "service": service,
                "grants": grants,
                "disabled": disabled,
                "ui_sign_in": ui_sign_in,
            }.items()
            if value is not None
        }
        if description is not None:
            changes["description"] = described(description)
        updated = user.model_copy(update=changes)
        # Only rights given now must be known. A stored one may name a
        # right a release renamed, and grants nothing by it.
        self._rules.check_grantable(
            access, updated, grants or [], service or [], held=user.grants
        )
        self._rules.require_givable(user.roles, updated.roles)
        changed = tuple(
            key for key in changes if getattr(user, key) != getattr(updated, key)
        )
        return Planned(user, updated, changed)

    def make(self, access: Access, planned: Planned) -> None:
        """A planned change, inside the caller's transaction."""
        user, updated = planned.before, planned.after
        self._users.save(updated)
        if planned.changed:
            self._activity.record(
                said.UserChanged(
                    by=Actor.of(access), user=updated, changed=planned.changed
                )
            )
        if user.ui_sign_in and not updated.ui_sign_in:
            self._auth.passwords.delete(user.id)
            self._auth.remove_second_factor(user.id)
            self._activity.record(said.MadeApiUser(by=Actor.of(access), user=user))

    def require_free(self, name: str, user_id: str | None = None) -> None:
        """A person signs in with the name: one user per name, whatever
        the case."""
        taken = self._auth.user_named(name)
        if taken is not None and taken.id != user_id:
            raise ConflictError(f"a user named {taken.name} exists", "name")
