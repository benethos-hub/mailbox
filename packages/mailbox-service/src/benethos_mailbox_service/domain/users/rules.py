"""What every change to users and roles keeps (PERMISSIONS.md).

No escalation: a caller can only hand out rights it holds itself, and can
only manage a user whose rights it holds itself. A change never leaves
the service without an enabled administrator who can sign in to the UI.
A connected app makes no way to sign in and removes none, so none it had
a hand in outlives its connection.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence

from benethos_mailbox_common.values import text

from ...common.names import breaks_line
from ...common.urls import allowed_fetch_address
from ...data.models import (
    FOLDER_CONTROLS,
    LONGEST_FETCH_ADDRESS,
    MOST_FETCH_ADDRESSES,
    Grant,
    Role,
    User,
)
from ...data.storage import RoleRepository, UserRepository
from ...errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from ..auth import MAX_NAME
from ..rights import Access, permissions

# The operations that make or remove a way to sign in and nothing else:
# refused to a connected app, for every user, its own included. Another
# one that does so among other things asks ``require_no_connection`` where
# it does.
SIGN_IN_WAYS = frozenset(
    {
        "create_token",
        "set_password",
        "remove_second_factor",
        "remove_totp_device",
        "remove_passkey",
    }
)


def require_no_connection(access: Access) -> None:
    """Refuses a connected app, before a password, a token or a second
    factor of a user is made or deleted, whatever the operation is
    called."""
    if access.connection is not None:
        raise ForbiddenError("a connected app cannot make or remove a way to sign in")


class UserRules:
    """The rules, over the users and roles stored now."""

    def __init__(self, users: UserRepository, roles: RoleRepository) -> None:
        self._users = users
        self._roles = roles

    def managed(self, access: Access, operation: str, user_id: str) -> User:
        """The user the caller does ``operation`` on: with the right to it,
        and holding every right the user has. A connected app is refused
        what makes or removes a way to sign in."""
        if operation in SIGN_IN_WAYS:
            require_no_connection(access)
        access.require(operation)
        user = self._users.get(user_id)
        self.require_covers_user(access, user)
        return user

    def description_of(self, user_id: str) -> str | None:
        """The description of the user, none for a caller no stored user
        stands behind."""
        try:
            return self._users.get(user_id).description
        except NotFoundError:
            return None

    def require_covers_user(self, access: Access, user: User) -> None:
        if not self.covers_user(access, user):
            raise ForbiddenError("cannot grant or manage rights the caller lacks")

    def covers_user(self, access: Access, user: User) -> bool:
        """Whether the caller holds every right ``user`` has, directly and
        through its roles: what managing that user asks for."""
        roles = [role for role in user.roles if self._exists(role)]
        grants, service = self.role_rights(roles)
        return access.covers([*user.grants, *grants], [*user.service, *service])

    def check_grantable(
        self,
        access: Access,
        user: User,
        grants: list[Grant] | None = None,
        service: list[str] | None = None,
        held: Sequence[Grant] = (),
    ) -> None:
        """The caller covers the user's rights and roles. ``grants`` and
        ``service``, the rights given now, all of them unless said, name
        known rights of the right kind. ``held``: the grants the user has
        now."""
        validate(
            user.grants if grants is None else grants,
            user.service if service is None else service,
            held=held,
        )
        role_grants, role_service = self.role_rights(user.roles)
        require_covers(
            access, [*user.grants, *role_grants], [*user.service, *role_service]
        )

    def require_an_administrator(
        self,
        *,
        replaced: Sequence[User] = (),
        deleted: str | None = None,
        role: Role | None = None,
    ) -> None:
        """Refuse a change that would leave no enabled administrator who
        can sign in to the UI, where there was one (PERMISSIONS.md 8.3).
        The way back would be the host's ``users set-password`` alone.
        ``replaced`` are the users as the change leaves them, together."""
        users = self._users.list()
        roles = {r.id: r for r in self._roles.list()}
        if not _administrators(users, roles):
            return
        new = {u.id: u for u in replaced}
        after = [new.get(u.id, u) for u in users if u.id != deleted]
        if role is not None:
            roles = {**roles, role.id: role}
        if not _administrators(after, roles):
            raise ConflictError(
                "no enabled administrator who can sign in to the UI would be left"
            )

    def role_rights(self, role_ids: Iterable[str]) -> tuple[list[Grant], list[str]]:
        """The grants and the service rights of the roles together."""
        grants: list[Grant] = []
        service: list[str] = []
        # By the stored ids: one an earlier rule took stays what it is, and
        # one no store can write is asked of none.
        known = {role.id: role for role in self._roles.list()}
        for role_id in role_ids:
            role = known.get(role_id)
            if role is None:
                if text.has_control(role_id):
                    raise BadRequestError("a role id holds a control character")
                raise BadRequestError(f"unknown role: {role_id}")
            grants.extend(role.grants)
            service.extend(role.service)
        return grants, service

    def require_givable(self, held: Iterable[str], roles: Iterable[str]) -> None:
        """No role of ``roles`` the user did not hold (``held``) is a
        template: a template is loaded into a user's grants, never given.
        One held already stays until it is taken away."""
        before = set(held)
        for role_id in roles:
            if role_id in before:
                continue
            try:
                role = self._roles.get(role_id)
            except NotFoundError:
                continue
            if is_template(role):
                raise ConflictError(
                    f"role {role_id} is a template: it is loaded into a "
                    "user's grants, not given"
                )

    def holders(self, role_id: str) -> list[User]:
        """The users that hold a role."""
        return [user for user in self._users.list() if role_id in user.roles]

    def _exists(self, role_id: str) -> bool:
        try:
            self._roles.get(role_id)
        except NotFoundError:
            return False
        return True


def require_covers(
    access: Access, grants: list[Grant], service: Iterable[str] = ()
) -> None:
    if not access.covers(grants, service):
        raise ForbiddenError("cannot grant or manage rights the caller lacks")


def named(what: str, name: str, field: str = "name") -> str:
    """The name as it is kept: without the spaces around it, on one line,
    its letters composed (Unicode NFC). A name stored before keeps its
    characters until it is changed. A refusal names the ``field`` it was
    given as."""
    name = unicodedata.normalize("NFC", name.strip())
    if not name:
        raise BadRequestError(f"{what} needs a name", field)
    if len(name) > MAX_NAME:
        raise BadRequestError(
            f"the name of {what} has {MAX_NAME} characters at most", field
        )
    broken = breaks_line(f"the name of {what}", name)
    if broken is not None:
        raise BadRequestError(broken, field)
    return name


# The length of a user's description, one line of what it is or is for.
MAX_DESCRIPTION = 200


def described(description: str) -> str | None:
    """A user's description as it is kept: without the spaces around it,
    none when nothing is left, on one line and at most
    ``MAX_DESCRIPTION`` characters. A refusal names the rule, never the
    text."""
    description = description.strip()
    if not description:
        return None
    if len(description) > MAX_DESCRIPTION:
        raise BadRequestError(
            f"the description of a user has {MAX_DESCRIPTION} characters at most",
            "description",
        )
    broken = breaks_line("the description of a user", description)
    if broken is not None:
        raise BadRequestError(broken, "description")
    return description


def fetch_addresses(values: Iterable[str]) -> list[str]:
    """``values`` as a user's own addresses a file may be fetched from:
    each without the spaces around it, held to the rules the MCP server
    compares a URL by, kept once in its order. A refusal names the rule,
    never the value."""
    kept: list[str] = []
    for value in values:
        if len(value.strip()) > LONGEST_FETCH_ADDRESS:
            raise BadRequestError(
                f"attach_urls: an address has {LONGEST_FETCH_ADDRESS} characters "
                "at most",
                "attach_urls",
            )
        try:
            each = allowed_fetch_address(value.strip())
        except ValueError as exc:
            raise BadRequestError(f"attach_urls: {exc}", "attach_urls") from None
        if each not in kept:
            kept.append(each)
    if len(kept) > MOST_FETCH_ADDRESSES:
        raise BadRequestError(
            f"attach_urls: a user has {MOST_FETCH_ADDRESSES} addresses at most",
            "attach_urls",
        )
    return kept


def validate(
    grants: Iterable[Grant],
    service: Iterable[str],
    *,
    role: bool = False,
    held: Sequence[Grant] = (),
) -> None:
    """Rights on accounts in grants, rights of the service in ``service``:
    a name in the wrong place answers 400, it is never moved silently. A
    grant of a user names an account or ``*``. One of a ``role`` may name
    none: it gives nothing then, and the role is loaded as a template
    (PERMISSIONS.md 2). ``held``: the grants stored now. One of them that
    sends to nobody, or names a folder an earlier rule took, stays as it
    is, none is given (decided 2026-12-22)."""
    permissions.check_service(service)
    for grant in grants:
        if not grant.accounts and not role:
            raise BadRequestError("a grant needs at least one account or '*'")
        kept = grant in held
        if not kept and any(map(FOLDER_CONTROLS.search, grant.accounts)):
            raise BadRequestError("an account id holds a control character")
        # A folder is named by its server: what a name given here may not
        # hold, such as a soft hyphen, one there may (decided 2026-12-22).
        if not kept and any(map(FOLDER_CONTROLS.search, grant.folders or [])):
            raise BadRequestError("a folder of a grant holds a control character")
        if not kept and grant.recipients == []:
            raise BadRequestError(
                "recipients is empty, which sends to nobody: name an address, "
                "*@domain or *, or leave it out to send to anyone"
            )
        permissions.check_grant(grant.allow)


def is_template(role: Role) -> bool:
    """Whether ``role`` is a template (PERMISSIONS.md 2): it has a grant,
    no grant names an account, and it holds no right of the service. A
    template is loaded into a user's grants, and nobody holds it. A role
    with no grant is an empty role, not a template."""
    return (
        bool(role.grants)
        and not role.service
        and not any(grant.accounts for grant in role.grants)
    )


def _administrators(users: Iterable[User], roles: dict[str, Role]) -> list[str]:
    """The enabled users with ``admin`` who may sign in to the UI."""
    return [
        user.id
        for user in users
        if not user.disabled
        and user.ui_sign_in
        and Access.for_user(user, roles).is_admin()
    ]
