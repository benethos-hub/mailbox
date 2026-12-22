"""The grants that follow an account: whoever connects one may manage it,
and an account removed leaves the grants of users and roles. Called where
an account comes and goes, in its atomic step and with its caller as the
actor."""

from __future__ import annotations

from ...data.models import Grant
from ...data.storage import RoleRepository, UserRepository
from ...errors import NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..rights import Access, permissions


class AccountGrants:
    def __init__(
        self, users: UserRepository, roles: RoleRepository, activity: ActivityLog
    ) -> None:
        self._users = users
        self._roles = roles
        self._activity = activity

    def connected(self, access: Access, account_id: str) -> None:
        """Whoever connects an account gets ``accounts.manage`` on it, so
        it can verify and remove what it connected (PERMISSIONS.md 8.1).
        Nothing for a caller that holds it there already, nor for one that
        is no stored user."""
        manage = permissions.GROUPS["accounts.manage"]
        if all(access.allows(op, account_id) for op in manage):
            return
        try:
            user = self._users.get(access.user_id)
        except NotFoundError:
            return
        grant = Grant(accounts=[account_id], allow=["accounts.manage"])
        updated = user.model_copy(update={"grants": [*user.grants, grant]})
        with self._activity.atomic():
            self._users.save(updated)
            self._activity.record(
                said.UserChanged(by=Actor.of(access), user=updated, changed=("grants",))
            )

    def removed(self, access: Access, account_id: str) -> None:
        """An account removed leaves the grants of users and roles: each
        grant loses its id, a grant without an account left goes, ``*``
        stays. Called in the removal's atomic step, with its caller as the
        actor. It takes away a reference to what is gone and grants
        nothing, so it needs no right of its own."""
        by = Actor.of(access)
        with self._activity.atomic():
            for user in self._users.list():
                grants = _without(user.grants, account_id)
                if grants is None:
                    continue
                updated = user.model_copy(update={"grants": grants})
                self._users.save(updated)
                self._activity.record(
                    said.UserChanged(by=by, user=updated, changed=("grants",))
                )
            for role in self._roles.list():
                grants = _without(role.grants, account_id)
                if grants is None:
                    continue
                self._roles.save(role.model_copy(update={"grants": grants}))
                self._activity.record(
                    said.RoleReplaced(
                        by=by,
                        role_id=role.id,
                        service=tuple(role.service),
                        grants=len(grants),
                    )
                )


def _without(grants: list[Grant], account_id: str) -> list[Grant] | None:
    """``grants`` with ``account_id`` taken out and a grant left without
    an account by it dropped, or None when no grant names it. A grant of a
    role that named no account before stays as it is."""
    if not any(account_id in grant.accounts for grant in grants):
        return None
    kept = []
    for grant in grants:
        if account_id not in grant.accounts:
            kept.append(grant)
            continue
        rest = [named for named in grant.accounts if named != account_id]
        if rest:
            kept.append(grant.model_copy(update={"accounts": rest}))
    return kept
