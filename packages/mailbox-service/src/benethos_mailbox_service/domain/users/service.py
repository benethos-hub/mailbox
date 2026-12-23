"""Users: made, read, changed and deleted within the caller's rights,
and what each may do in effect. The rules every change keeps are in
``rules``."""

from __future__ import annotations

from dataclasses import replace

from benethos_mailbox_common.values import secret

from ...data.models import Grant, Page, User
from ...data.storage import (
    RoleRepository,
    TokenRepository,
    UserRepository,
    WebhookRepository,
)
from ...errors import ConflictError
from .. import paging
from ..activity import HOST, ActivityLog, Actor
from ..activity import users as said
from ..auth import AuthService
from ..rights import ADMIN_SERVICE, Access
from .attach_urls import AttachUrlService
from .batch import BatchOutcome, UserBatch
from .changing import UserChanges
from .connections import ConnectionService
from .effective import CallerConnection, Effective, EffectiveRights
from .passwords import OneTimePassword, PasswordService
from .rules import UserRules, described, named

BY_NAME = paging.Order[User]("u_", lambda u: (u.name.casefold(), u.id))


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
        self._changes = UserChanges(users, auth, rules, activity)
        self._batch = UserBatch(users, self._changes, rules, activity)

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
        """What the caller itself may do, for its own page. No right needed:
        every signed-in user may read it, as ``own_user``."""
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
        self._changes.require_free(name)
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
        self._changes.require_free(name)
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
        planned = self._changes.plan(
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
            self._changes.make(access, planned)
        return planned.after

    def change_users(
        self,
        access: Access,
        user_ids: list[str],
        action: str,
        role: str | None = None,
    ) -> BatchOutcome:
        """One change to each of several users: ``UserBatch.run``."""
        return self._batch.run(access, user_ids, action, role)

    async def delete_user(self, access: Access, user_id: str) -> int:
        """The user gone with its credentials and its webhooks, and how
        many webhooks those were."""
        user = self._rules.managed(access, "delete_user", user_id)
        if user_id == access.user_id:
            raise ConflictError("a user cannot delete itself")
        self._rules.require_an_administrator(deleted=user_id)
        with self._activity.atomic():
            self._tokens.delete_for_user(user_id)
            self._auth.passwords.delete(user_id)
            self._auth.remove_second_factor(user_id)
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
        return removed
