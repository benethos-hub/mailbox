"""The caller, users, roles and passwords."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from pydantic import BaseModel, Field, SecretStr

from ....data.models import (
    SERVICE_DESCRIPTION,
    AccountStatus,
    Capability,
    Grant,
    Marks,
    User,
)
from ....domain.auth import MAX_NAME, SignInState
from ....domain.users import MAX_DESCRIPTION


class MeSending(BaseModel):
    """One grant that allows sending from the account. A send passes when
    one of them accepts every recipient and has sends left."""

    recipients: list[str] | None = Field(
        description="Send only to these: an address, `*@domain`. Null: to anyone."
    )
    max_sends_per_day: int | None = Field(
        description="Mails in any 24 hours under this grant. Null: no limit."
    )
    sends_left: int | None = Field(
        description=(
            "How many more the limit allows now: it less the mails the caller "
            "sent from the account in the last 24 hours. Null: no limit."
        )
    )


class MeAccount(BaseModel):
    """An account the caller may act on."""

    id: str
    email: str
    display_name: str | None = None
    operations: list[str] = Field(
        description="What the caller can do on it: the operations its "
        "rights allow there that the account can do as well, as in `Account`"
    )
    warnings: list[str] = Field(
        default_factory=list,
        description=(
            "`read_and_send_anywhere`: the caller may read mail here and send "
            "it to any address, which a mail with injected instructions could "
            "use to carry data out. Narrow sending with a grant's `recipients`."
        ),
    )
    sending: list[MeSending] = Field(
        default_factory=list,
        description="One entry per grant that allows sending here. Empty: none.",
    )
    capabilities: list[Capability] = Field(
        default_factory=list,
        description=(
            "What the account can do beyond reading its inbox, as in "
            "`Account`. An operation that needs one it lacks answers `501`."
        ),
    )
    marks: Marks = Field(
        default_factory=Marks,
        description="The marks it reads and writes, as in `Account`.",
    )
    status: AccountStatus = Field(
        default=AccountStatus.CONNECTED,
        description=(
            "`needs_reauth`: someone has to sign in to the provider again. "
            "`unreachable`: the provider cannot be reached."
        ),
    )
    last_sync_at: datetime | None = Field(
        default=None,
        description=(
            "The last sync pass that succeeded, null for none since the "
            "service started or where none runs."
        ),
    )
    attention: bool = Field(
        default=False,
        description=(
            "Whether a person should look: the account is not connected or "
            "its last sync pass failed. Calls on it may fail until then."
        ),
    )


class MeConnection(BaseModel):
    """The connected app a caller came through."""

    app_id: str = Field(description="The app's id at the authorization server")
    app_name: str = Field(description="The name the app gave itself, else its id")
    resources: list[str] = Field(
        description=(
            "The addresses the app's token was made for, of those the "
            "service takes tokens for"
        )
    )


class Me(BaseModel):
    """The caller and its effective rights."""

    user_id: str
    name: str
    accounts: list[MeAccount] = Field(
        description="Every account the caller may act on, with its operations"
    )
    operations: list[str] = Field(
        description="Operations of the service, bound to no account"
    )
    connection: MeConnection | None = Field(
        default=None,
        description=(
            "The connected app the caller came through, null for an API "
            "token or a session of the UI"
        ),
    )
    attach_urls: list[str] = Field(
        default_factory=list,
        description=(
            "The addresses the MCP server may fetch a file to attach from "
            "for the caller: those of the installation first, then the "
            "user's own, each once. A URL is allowed with the scheme, host "
            "and port of one and a path beneath its own, segment by segment."
        ),
    )
    description: str | None = Field(
        default=None, description="The user's description. Null while none is set."
    )


class PermissionCatalogue(BaseModel):
    groups: dict[str, list[str]] = Field(
        description="Group name to the operations it allows"
    )
    service: list[str] = Field(
        description=(
            "The groups of the service. They and `admin` are named in a user's "
            "or a role's `service`, the other groups in a grant's `allow`. "
            "`audit` is in both: in a grant its operations on accounts, in "
            "`service` `list_activity`."
        )
    )


# A user's description as it is sent.
DESCRIPTION_DESCRIPTION = (
    "One line of what the user is or is for, without the spaces around it: "
    f"at most {MAX_DESCRIPTION} characters, no line break, control "
    "character or invisible mark."
)


# The roles a user is given.
ROLES_DESCRIPTION = (
    "The ids of the roles the user holds. A template, a role whose grants "
    "name no account, is not given: 409. One the user holds already stays."
)


class UserCreate(BaseModel):
    name: str
    roles: list[str] = Field(default_factory=list, description=ROLES_DESCRIPTION)
    service: list[str] = Field(default_factory=list, description=SERVICE_DESCRIPTION)
    grants: list[Grant] = Field(default_factory=list)
    ui_sign_in: bool = Field(
        default=False,
        description=(
            "May sign in to the configuration UI. Without: an API user, "
            "tokens only. A password is then set in the UI or with "
            "`POST /v1/users/{user_id}/password`."
        ),
    )
    description: str | None = Field(
        default=None,
        description=DESCRIPTION_DESCRIPTION + " An empty text or null: none.",
    )


class UserUpdate(BaseModel):
    name: str | None = None
    roles: list[str] | None = Field(default=None, description=ROLES_DESCRIPTION)
    service: list[str] | None = Field(default=None, description=SERVICE_DESCRIPTION)
    grants: list[Grant] | None = None
    disabled: bool | None = Field(
        default=None, description="Not for the caller itself."
    )
    ui_sign_in: bool | None = Field(
        default=None,
        description=(
            "Not for the caller itself. Switched off, the user's password and "
            "its second factor are deleted and its UI sessions end. Its "
            "tokens keep working. Refused with `403` for a caller that came "
            "through a connected app."
        ),
    )
    description: str | None = Field(
        default=None,
        description=(
            DESCRIPTION_DESCRIPTION + " An empty text takes it away, null keeps it."
        ),
    )


class RoleCreate(BaseModel):
    id: str = Field(
        description=(
            "The role's name, without the spaces around it: at most "
            f"{MAX_NAME} characters, no line break, control character or "
            "invisible mark, no /, "
            "and not ., .. or new."
        )
    )
    service: list[str] = Field(default_factory=list, description=SERVICE_DESCRIPTION)
    grants: list[Grant] = Field(default_factory=list)


class RoleReplace(BaseModel):
    service: list[str] = Field(default_factory=list, description=SERVICE_DESCRIPTION)
    grants: list[Grant] = Field(default_factory=list)


class UserInfo(User):
    """A user, with how it signs in to the UI. Never the password."""

    has_password: bool = Field(description="Whether the user has a password for the UI")
    must_change: bool = Field(
        description=(
            "Whether the password is one set for the user, a one-time "
            "password among them, to be changed at the next sign-in"
        )
    )
    last_sign_in_at: datetime | None = Field(
        description="The last sign-in to the UI, null for none yet"
    )
    second_factor: bool = Field(
        description=(
            "Whether the UI sign-in asks for the second factor after the "
            "password: a code of an authenticator app, a passkey or a "
            "recovery code. The user sets one up in the UI."
        )
    )

    @classmethod
    def of(cls, user: User, state: SignInState) -> UserInfo:
        return cls.model_validate({**user.model_dump(), **asdict(state)})


class PasswordSet(BaseModel):
    password: SecretStr | None = Field(
        default=None,
        description=(
            "The new password. Without it the service makes a one-time "
            "password and answers it."
        ),
    )


class PasswordSetResult(BaseModel):
    password: str | None = Field(
        description=(
            "The one-time password the service made, shown this once. Null "
            "when the request named the password."
        )
    )
    must_change: bool = Field(
        default=True, description="The user changes it at its next sign-in."
    )
