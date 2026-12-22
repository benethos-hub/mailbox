"""The batch of the users list (docs/mailbox-service/UI.md 4.1): one change
to several users, every one of them or none."""

from __future__ import annotations

from dataclasses import dataclass

from ...data.models import User
from ...data.storage import UserRepository
from ...errors import BadRequestError, MailboxServiceError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..rights import Access
from .changing import Planned, UserChanges
from .rules import UserRules, named

# What a batch of the users list does to each ticked user.
BATCH_ACTIONS = ("disable", "enable", "give_role", "take_role")
# How many users one batch changes at most.
MOST_USERS = 100


@dataclass(frozen=True, slots=True)
class Refused:
    """A user a batch could not change: its name and why."""

    name: str
    reason: str


@dataclass(frozen=True, slots=True)
class BatchOutcome:
    """What a batch did: the users it changed, or each one it could not
    change, and then it changed none. A user that was as asked already is
    in neither. ``gone``: how many of the ids are no user, such as one
    deleted since the list was shown. Then it changed none as well."""

    changed: list[User]
    refused: list[Refused]
    gone: int = 0


class UserBatch:
    def __init__(
        self,
        users: UserRepository,
        changes: UserChanges,
        rules: UserRules,
        activity: ActivityLog,
    ) -> None:
        self._users = users
        self._changes = changes
        self._rules = rules
        self._activity = activity

    def run(
        self,
        access: Access,
        user_ids: list[str],
        action: str,
        role: str | None = None,
    ) -> BatchOutcome:
        """One change to each of several users, as ``update_user`` makes
        it: within the caller's rights, recorded per user. Every user is
        changed or none (docs/mailbox-service/UI.md 4.1): a user it cannot change is
        named with the reason, and recorded, and nothing changes. ``action`` is one of
        ``BATCH_ACTIONS``, the role ones with ``role``.

        Nothing is recorded for a caller without the right and for an id
        that is no user (decided 2026-12-22): what is posted would fill the
        audit with texts of the caller's choosing."""
        access.require("update_user")
        role = _checked(action, role)
        ids = _batch(user_ids)
        users = {user.id: user for user in self._users.list()}
        gone = sum(1 for user_id in ids if user_id not in users)
        planned: list[Planned] = []
        refused: list[Refused] = []
        for user_id in ids:
            if user_id not in users:
                continue
            try:
                one = self._plan_one(access, user_id, action, role)
            except MailboxServiceError as exc:
                name = users[user_id].name
                refused.append(Refused(name, exc.message))
                self._activity.record(
                    said.UserChangeRefused(
                        by=Actor.of(access),
                        user_id=user_id,
                        user_name=name,
                        action=action,
                        role=role or None,
                        reason=exc.message,
                    )
                )
            else:
                if one.changed:
                    planned.append(one)
        if refused or gone:
            return BatchOutcome(changed=[], refused=refused, gone=gone)
        self._rules.require_an_administrator(replaced=[p.after for p in planned])
        with self._activity.atomic():
            for one in planned:
                self._changes.make(access, one)
        return BatchOutcome(changed=[p.after for p in planned], refused=[])

    def _plan_one(
        self, access: Access, user_id: str, action: str, role: str
    ) -> Planned:
        """The change of one user in a batch. Nothing in ``changed`` when
        it was as asked already."""
        if action in ("disable", "enable"):
            return self._changes.plan(access, user_id, disabled=action == "disable")
        user = self._rules.managed(access, "update_user", user_id)
        roles = [r for r in user.roles if r != role]
        if action == "give_role":
            roles.append(role)
        if sorted(roles) == sorted(user.roles):
            return Planned(user, user, ())
        return self._changes.plan(access, user_id, roles=roles)


def _checked(action: str, role: str | None) -> str:
    """The role of the batch, empty for one that needs none."""
    if action not in BATCH_ACTIONS:
        raise BadRequestError("choose what to do with the ticked users")
    if action not in ("give_role", "take_role"):
        return ""
    if not role:
        raise BadRequestError("choose a role")
    named("a role", role)
    # As it is spelled: a role stored before is found by its own id.
    return role.strip()


def _batch(user_ids: list[str]) -> list[str]:
    """The ids of the batch, each once."""
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        raise BadRequestError("tick at least one user")
    if len(ids) > MOST_USERS:
        raise BadRequestError(f"a batch changes {MOST_USERS} users at most")
    return ids
