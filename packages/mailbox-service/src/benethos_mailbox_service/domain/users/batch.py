"""The batch of the users list (docs/mailbox-service/UI.md 4.1): one change
to several users, every one of them or none."""

from __future__ import annotations

from dataclasses import dataclass

from ...data.models import User
from ...data.storage import UserRepository
from ...errors import BadRequestError, MailboxServiceError, NotFoundError
from ..activity import ActivityLog, Actor
from ..activity import users as said
from ..rights import Access
from .changing import Planned, UserChanges
from .rules import UserRules

# What a batch of the users list does to each ticked user.
BATCH_ACTIONS = ("disable", "enable", "give_role", "take_role")


@dataclass(frozen=True, slots=True)
class Refused:
    """A user a batch could not change: its name and why."""

    name: str
    reason: str


@dataclass(frozen=True, slots=True)
class BatchOutcome:
    """What a batch did: the users it changed, or each one it could not
    change, and then it changed none. A user that was as asked already is
    in neither."""

    changed: list[User]
    refused: list[Refused]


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
        ``BATCH_ACTIONS``, the role ones with ``role``."""
        if action not in BATCH_ACTIONS:
            raise BadRequestError(f"no such change of users: {action}")
        if action in ("give_role", "take_role") and not role:
            raise BadRequestError("choose a role")
        if not user_ids:
            raise BadRequestError("tick at least one user")
        planned: list[Planned] = []
        refused: list[Refused] = []
        for user_id in dict.fromkeys(user_ids):
            try:
                one = self._plan_one(access, user_id, action, role or "")
            except MailboxServiceError as exc:
                name = self._name_of(user_id)
                refused.append(Refused(name, exc.message))
                self._activity.record(
                    said.UserChangeRefused(
                        by=Actor.of(access),
                        user_id=user_id,
                        user_name=name,
                        action=action,
                        role=role,
                        reason=exc.message,
                    )
                )
            else:
                if one.changed:
                    planned.append(one)
        if refused:
            return BatchOutcome(changed=[], refused=refused)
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

    def _name_of(self, user_id: str) -> str:
        try:
            return self._users.get(user_id).name
        except NotFoundError:
            return user_id
