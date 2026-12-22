"""Users: made, read, changed and deleted within the caller's rights,
and what each may do in effect. The rules every change keeps are in
``rules``."""

from __future__ import annotations

from dataclasses import dataclass, replace

from benethos_mailbox_common.values import secret

from ...data.models import Grant, Page, User
from ...data.storage import (
    RoleRepository,
    TokenRepository,
    UserRepository,
    WebhookRepository,
)
from ...errors import BadRequestError, ConflictError, MailboxServiceError, NotFoundError
from .. import paging
from ..activity import HOST, ActivityLog, Actor
from ..activity import users as said
from ..auth import AuthService
from ..rights import ADMIN_SERVICE, Access, permissions
from .attach_urls import AttachUrlService
from .connections import ConnectionService
from .effective import CallerConnection, Effective, EffectiveRights
from .passwords import OneTimePassword, PasswordService
from .rules import UserRules, described, named

BY_NAME = paging.Order[User]("u_", lambda u: (u.name.casefold(), u.id))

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


@dataclass(frozen=True)
class _Planned:
    """A change of a user, checked and not made yet."""

    before: User
    after: User
    # The fields that differ.
    changed: tuple[str, ...]


class UserService:
    def __init__(
        self,
        users: UserRepository,
        roles: RoleRepository,
        tokens: TokenRepository,
        webhooks: WebhookRepository,
        auth: AuthService,
        passwords: PasswordService,
        effective: Effective,
        rules: UserRules,
        activity: ActivityLog,
        attach_urls: AttachUrlService,
        connections: ConnectionService | None = None,
    ) -> None:
        self._users = users
        self._roles = roles
        self._connections = connections
        self._tokens = tokens
        self._webhooks = webhooks
        self._auth = auth
        self._passwords = passwords
        self._effective = effective
        self._rules = rules
        self._activity = activity
        self._attach_urls = attach_urls

    # --- what a user may do ---------------------------------------------------

    def me(self, access: Access) -> EffectiveRights:
        """What the caller may do, the addresses it may have a file
        fetched from, the connection it came through, its description."""
        rights = replace(
            self._effective.rights(access, visible_to=None, roles=list(access.roles)),
            attach_urls=self._attach_urls.of_caller(access),
            description=self._rules.description_of(access.user_id),
        )
        app_id = access.connection
        if app_id is None:
            return rights
        connection = CallerConnection(
            app_id=app_id,
            app_name=access.credential_name or app_id,
            resources=list(access.resources),
        )
        return replace(rights, connection=connection)

    def covers(self, access: Access, user: User) -> bool:
        """Whether the caller holds every right of ``user``, which managing
        that user asks for beside the operation's own right."""
        return self._rules.covers_user(access, user)

    def rights_of(self, access: Access, user_id: str) -> EffectiveRights:
        """What a user may do, its direct grants and those of its roles
        together. Only accounts the caller can see are listed."""
        access.require("get_user")
        return self._rights_of(access, user_id)

    def own_rights(self, access: Access) -> EffectiveRights:
        """What the caller may do, as ``rights_of`` tells it of a user."""
        return self._rights_of(access, access.user_id)

    def _rights_of(self, access: Access, user_id: str) -> EffectiveRights:
        user = self._users.get(user_id)
        roles = {role.id: role for role in self._roles.list()}
        return self._effective.rights(
            Access.for_user(user, roles), visible_to=access, roles=user.roles
        )

    # --- setup ----------------------------------------------------------------

    async def create_admin(self, name: str) -> OneTimePassword:
        """A user with every right, and a one-time password for it, to be
        changed at the first sign-in. For the command line on the host
        only: it checks no caller."""
        name = named("a user", name)
        self._require_free(name)
        user = User(
            id=secret.new_id("usr"),
            name=name,
            service=list(ADMIN_SERVICE),
            ui_sign_in=True,
        )
        with self._activity.atomic():
            self._users.save(user)
            self._activity.record(said.UserCreated(by=HOST, user=user))
        return OneTimePassword(user, await self._passwords.one_time(user))

    # --- users ----------------------------------------------------------------

    def list_users(
        self,
        access: Access,
        *,
        name: str | None = None,
        role: str | None = None,
        disabled: bool | None = None,
        ui_sign_in: bool | None = None,
    ) -> list[User]:
        """Every user, or those whose name or description holds ``name``
        regardless of case, that hold ``role``, that are disabled or not,
        that may sign in to the UI or not."""
        access.require("list_users")
        wanted = (name or "").casefold()
        return [
            user
            for user in self._users.list()
            if wanted in f"{user.name}\n{user.description or ''}".casefold()
            and (role is None or role in user.roles)
            and (disabled is None or user.disabled == disabled)
            and (ui_sign_in is None or user.ui_sign_in == ui_sign_in)
        ]

    def page_users(
        self,
        access: Access,
        *,
        limit: int,
        cursor: str | None = None,
        name: str | None = None,
        role: str | None = None,
        disabled: bool | None = None,
        ui_sign_in: bool | None = None,
    ) -> Page[User]:
        """A page of ``list_users``, by name regardless of case."""
        found = self.list_users(
            access, name=name, role=role, disabled=disabled, ui_sign_in=ui_sign_in
        )
        return paging.page(found, BY_NAME, limit=limit, cursor=cursor)

    def get_user(self, access: Access, user_id: str) -> User:
        access.require("get_user")
        return self._users.get(user_id)

    def own_user(self, access: Access) -> User:
        """The caller itself, which every signed-in user may read, as
        ``me`` tells it what it may do."""
        return self._users.get(access.user_id)

    def create_user(
        self,
        access: Access,
        name: str,
        roles: list[str],
        grants: list[Grant],
        *,
        service: list[str] | None = None,
        ui_sign_in: bool = False,
        description: str | None = None,
    ) -> User:
        """A new user. Without ``ui_sign_in`` an API user: tokens only."""
        access.require("create_user")
        name = named("a user", name)
        self._require_free(name)
        user = User(
            id=secret.new_id("usr"),
            name=name,
            roles=roles,
            service=service or [],
            grants=grants,
            ui_sign_in=ui_sign_in,
            description=described(description or ""),
        )
        self._rules.check_grantable(access, user)
        self._rules.require_givable((), user.roles)
        with self._activity.atomic():
            self._users.save(user)
            self._activity.record(said.UserCreated(by=Actor.of(access), user=user))
        return user

    def update_user(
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
    ) -> User:
        """Switching ``ui_sign_in`` off deletes the password and the second factor,
        which ends the user's UI sessions. Nobody disables itself or takes its own UI
        sign-in. ``description`` None leaves it, an empty text takes it away."""
        planned = self._plan(
            access,
            user_id,
            name=name,
            roles=roles,
            service=service,
            grants=grants,
            disabled=disabled,
            ui_sign_in=ui_sign_in,
            description=description,
        )
        self._rules.require_an_administrator(replaced=[planned.after])
        with self._activity.atomic():
            self._make(access, planned)
        return planned.after

    def _plan(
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
    ) -> _Planned:
        """The change ``update_user`` makes, checked within the caller's
        rights, but for the administrator left: that one counts every user
        a change touches."""
        user = self._rules.managed(access, "update_user", user_id)
        if name is not None:
            name = named("a user", name)
            self._require_free(name, user_id)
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
        self._rules.check_grantable(access, updated, grants or [], service or [])
        self._rules.require_givable(user.roles, updated.roles)
        changed = tuple(
            key for key in changes if getattr(user, key) != getattr(updated, key)
        )
        return _Planned(user, updated, changed)

    def _make(self, access: Access, planned: _Planned) -> None:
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
            self._remove_factor(user.id)
            self._activity.record(said.MadeApiUser(by=Actor.of(access), user=user))

    def change_users(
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
        planned: list[_Planned] = []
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
                self._make(access, one)
        return BatchOutcome(changed=[p.after for p in planned], refused=[])

    def _plan_one(
        self, access: Access, user_id: str, action: str, role: str
    ) -> _Planned:
        """The change of one user in a batch. Nothing in ``changed`` when
        it was as asked already."""
        if action in ("disable", "enable"):
            return self._plan(access, user_id, disabled=action == "disable")
        user = self._rules.managed(access, "update_user", user_id)
        roles = [r for r in user.roles if r != role]
        if action == "give_role":
            roles.append(role)
        if sorted(roles) == sorted(user.roles):
            return _Planned(user, user, ())
        return self._plan(access, user_id, roles=roles)

    def _name_of(self, user_id: str) -> str:
        try:
            return self._users.get(user_id).name
        except NotFoundError:
            return user_id

    async def delete_user(self, access: Access, user_id: str) -> None:
        user = self._rules.managed(access, "delete_user", user_id)
        if user_id == access.user_id:
            raise ConflictError("a user cannot delete itself")
        self._rules.require_an_administrator(deleted=user_id)
        with self._activity.atomic():
            self._tokens.delete_for_user(user_id)
            self._auth.passwords.delete(user_id)
            self._remove_factor(user_id)
            # Its webhooks would post by nobody's rights, and nobody could
            # remove them.
            removed = self._webhooks.delete_for_user(user_id)
            self._users.delete(user_id)
            self._activity.record(
                said.UserDeleted(by=Actor.of(access), user=user, webhooks=removed)
            )
        # Its connected apps go with it, after it, so a server away does
        # not hold the deletion up.
        if self._connections is not None:
            await self._connections.user_deleted(access, user)

    def _remove_factor(self, user_id: str) -> None:
        """The second factor goes with the password."""
        self._auth.remove_second_factor(user_id)

    def _require_free(self, name: str, user_id: str | None = None) -> None:
        """A person signs in with the name: one user per name, whatever
        the case."""
        taken = self._auth.user_named(name)
        if taken is not None and taken.id != user_id:
            raise ConflictError(f"a user named {taken.name} exists")

    # --- an account connected ------------------------------------------------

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

    # --- an account removed --------------------------------------------------

    def account_removed(self, access: Access, account_id: str) -> None:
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
