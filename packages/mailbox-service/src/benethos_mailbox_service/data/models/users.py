"""Callers of the API: users, roles, their grants and tokens."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field

# A part of a recipient holds no control character, as the address of a
# send does not (sending.py), so a grant names nothing it could never match.
_PART = r"[^\s@*\x00-\x1f\x7f-\x9f]+"
RECIPIENT_PATTERN = rf"^(\*|\*@{_PART}|{_PART}@{_PART})$"
# How many entries a list of a grant holds at most, and how long an entry
# of those without a pattern is.
MOST_ACCOUNTS = 1000
MOST_RIGHTS = 200
MOST_RECIPIENTS = 100
MOST_FOLDERS = 100
LONGEST_ENTRY = 200
# A user's own addresses to fetch a file from (decided 2026-12-22): read
# with every request of the user, so the list has a bound of its own.
MOST_FETCH_ADDRESSES = 50
LONGEST_FETCH_ADDRESS = 2000
_Entry = Annotated[str, Field(max_length=LONGEST_ENTRY)]


# Rights of the service, in the ``service`` list of a user or a role.
SERVICE_DESCRIPTION = (
    "Rights of the service, bound to no account: `accounts.connect`, "
    "`users.read`, `users.manage`, `webhooks.manage`, `audit`, `metrics`, "
    "`settings.manage`, `attach.own`, `admin`, or single operations of "
    "them. `audit` here reads the audit of administration, in a grant "
    "the sends of accounts. `admin` is every right."
)


class Grant(BaseModel):
    """Rights on accounts: operation or group names, account ids or ``*``.
    ``recipients`` and ``max_sends_per_day`` narrow sending under this grant.
    Rights of the service belong in ``service``, not in a grant."""

    accounts: list[_Entry] = Field(
        max_length=MOST_ACCOUNTS,
        description=(
            "Account ids, or `*` for every account, also later ones. A grant "
            "of a user names at least one. In a role it may name none: the "
            "grant gives nothing then, and a role whose grants name none is "
            "a template, loaded into a user's grants and never given."
        ),
    )
    allow: list[_Entry] = Field(max_length=MOST_RIGHTS)
    recipients: list[Annotated[str, Field(pattern=RECIPIENT_PATTERN)]] | None = Field(
        default=None,
        max_length=MOST_RECIPIENTS,
        description=(
            "Send only to these: an address, `*@domain` or `*`. Null: to "
            "anyone. An empty list is refused: it would send to nobody."
        ),
    )
    max_sends_per_day: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Mails the user may send from one account in any 24 hours under "
            "this grant. Null: no limit."
        ),
    )
    folders: (
        list[Annotated[str, Field(min_length=1, max_length=LONGEST_ENTRY)]] | None
    ) = Field(
        default=None,
        min_length=1,
        max_length=MOST_FOLDERS,
        description=(
            "Reading, writing and deleting mail only in these folders and "
            "their subfolders: a role such as `inbox`, or a folder's name or "
            "id. Moves stay among them. Deleting to the trash is allowed "
            "from them, reading the trash only when it is listed. Null: "
            "every folder."
        ),
    )
    expires_at: AwareDatetime | None = Field(
        default=None,
        description=(
            "When the grant ends, with a time zone. Null: never. An expired "
            "grant grants nothing and stays until it is removed."
        ),
    )


class User(BaseModel):
    """Someone or something that calls the API."""

    id: str
    name: str
    roles: list[str] = Field(default_factory=list)
    service: list[str] = Field(default_factory=list, description=SERVICE_DESCRIPTION)
    grants: list[Grant] = Field(default_factory=list)
    disabled: bool = False
    ui_sign_in: bool = Field(
        default=False,
        description=(
            "Whether the user may sign in to the configuration UI with a "
            "password. Without it, the user works with tokens only."
        ),
    )
    attach_urls: list[str] = Field(
        default_factory=list,
        description=(
            "The user's own addresses the MCP server may fetch a file to "
            "attach from, beside those of the installation. Each is https, or "
            "http for 127.0.0.1, ::1 and localhost alone, with no user, query "
            "or fragment, at most 50 of 2,000 characters each. Read here, "
            "changed on the pages of the UI alone, with the password once more."
        ),
    )
    description: str | None = Field(
        default=None,
        description=(
            "One line of what the user is or is for, at most 200 characters. "
            "Null while none is set."
        ),
    )


class Role(BaseModel):
    """A named, reusable set of grants and service rights. A role with
    grants that name no account and no right of the service is a template:
    it is loaded into a user's grants, and nobody holds it."""

    id: str
    service: list[str] = Field(default_factory=list, description=SERVICE_DESCRIPTION)
    grants: list[Grant] = Field(default_factory=list)


class TotpDevice(BaseModel):
    """A TOTP device of a user's second factor: an authenticator app with
    a secret of its own. Never the secret."""

    id: str
    name: str = Field(
        description="Unique among the user's authenticator apps, e.g. Phone"
    )
    created_at: datetime
    last_used_at: datetime | None = Field(
        default=None, description="Its last code taken, null for none yet"
    )


class Passkey(BaseModel):
    """A passkey of a user's second factor: a key pair on a device or in a
    password manager. Only the public key is stored, and never shown."""

    id: str
    name: str = Field(description="Unique among the user's passkeys, e.g. Laptop")
    created_at: datetime
    last_used_at: datetime | None = Field(
        default=None, description="Its last signature taken, null for none yet"
    )


class SecondFactor(BaseModel):
    """The second factor of a user's UI sign-in: the devices of each
    method, and the recovery codes they share."""

    totp: list[TotpDevice] = Field(
        description=(
            "Authenticator apps (TOTP), oldest first. A code of any of them "
            "signs in. Empty: none."
        )
    )
    passkeys: list[Passkey] = Field(
        default_factory=list,
        description="Passkeys, oldest first. Any of them signs in. Empty: none.",
    )
    recovery_codes_left: int = Field(
        description="Recovery codes not used yet, one set for every method"
    )


class ApiToken(BaseModel):
    """An API token of a user. Only the SHA-256 hash of the token is kept."""

    id: str
    user_id: str
    name: str
    token_hash: str
    created_at: datetime
    expires_at: datetime | None = None
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
