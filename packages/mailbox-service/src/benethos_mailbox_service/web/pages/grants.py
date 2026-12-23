"""Rights in a form: the service rights and the rows of the grant editor,
read back into a list of names and into grants.

The service rights are ``service`` (groups or ``admin``) and
``service_more`` (further operation names). A grant row ``i`` carries
``g<i>_accounts`` (account ids or ``*``), ``g<i>_allow`` (groups),
``g<i>_more`` (further operation names), ``g<i>_recipients`` (one pattern
per line), ``g<i>_max`` (sends per day), ``g<i>_folders`` (one folder per
line, empty for every folder), ``g<i>_expires`` (a local date and time,
empty for never), ``g<i>_loaded`` (the role a load brought it from),
``g<i>_nobody`` (a stored grant that sends to nobody stays so) and
``g<i>_remove``. ``grants`` says how many rows the form has. A row with
neither accounts nor rights is the empty one for adding and is left out.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Any

from pydantic import ValidationError
from starlette.datastructures import FormData

from benethos_mailbox_common.times import typed

from ...data.models import Account, Grant, Role
from ...domain.rights import permissions
from .forms import FormError, first_problem, text_of, texts_of, whole_number

# The groups a grant names, and the rights of the service.
GROUP_NAMES = tuple(
    name for name in permissions.GROUPS if not permissions.is_service(name)
)
SERVICE_NAMES = (permissions.ADMIN, *permissions.SERVICE_GROUPS)

# The groups the MCP server works with, and the tools each opens there, as
# the tool table of the MCP server's README documents them. A test compares
# the two, and the MCP server's tests compare that table with its tools.
MCP_TOOLS: dict[str, tuple[str, ...]] = {
    "mail.read": (
        "list_folders",
        "search_messages",
        "get_message",
        "get_thread",
        "whats_new",
        "get_attachment",
    ),
    "mail.write": ("update_messages", "create_folder", "update_folder"),
    "drafts": ("list_drafts", "create_draft", "update_draft", "delete_draft"),
    "send": ("send_message", "send_draft", "list_outbox", "cancel_send"),
    "mail.share": ("share_attachment",),
}

# The rows of the rights in the editor: a caption and its groups.
GROUP_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Used by the MCP server", tuple(MCP_TOOLS)),
    (
        "Not used by the MCP server",
        tuple(name for name in GROUP_NAMES if name not in MCP_TOOLS),
    ),
)


def group_hint(name: str) -> str:
    """The tooltip of a group in a grant: its operations, and its MCP tools
    if any."""
    hint = ", ".join(permissions.of_scope(name, permissions.ON_AN_ACCOUNT))
    if name == permissions.ADMIN:
        hint = "every right on every account"
    if name in MCP_TOOLS:
        hint += ". MCP tools: " + ", ".join(MCP_TOOLS[name])
    elif name == "accounts.read":
        hint += ". The MCP server does not need it: it reads its accounts from /v1/me"
    return hint


def service_hint(name: str) -> str:
    """The tooltip of a right of the service: its operations."""
    if name == permissions.ADMIN:
        return "every right, on every account as well"
    return ", ".join(permissions.of_scope(name, permissions.SERVICE))


_SPLIT = re.compile(r"[\s,;]+")

# What a grant that sends must name, when a template or a load brought it.
_NO_RECIPIENTS = "may send: name the addresses in Send only to."

# The field of a row a refused part of a grant belongs to.
_FIELD_OF = {
    "accounts": "accounts",
    "allow": "allow",
    "recipients": "recipients",
    "max_sends_per_day": "max",
    "folders": "folders",
    "expires_at": "expires",
}

# What a row says that holds limits and nothing they apply to.
_LIMITS_ALONE = "it holds limits alone. Choose its accounts and rights, or empty it"

# Rows one editor may hold. The count comes from the form, so it is
# checked before anything loops over it.
MAX_ROWS = 100


class GrantFormError(FormError):
    """A grant row that is not a valid grant. ``row`` counts the rows as
    the editor shows them, from 0, and ``name`` is the field's own: the
    page opens that row alone and marks the field."""

    def __init__(self, row: int, name: str, reason: str, joined: str = ": ") -> None:
        super().__init__(f"Grant {row + 1}{joined}{reason}", f"g{row}_{name}")


@dataclass(frozen=True)
class GrantRow:
    """One grant as the editor shows it."""

    accounts: list[str]
    groups: list[str]
    more: str
    recipients: str
    # As the field shows it, empty for no limit.
    max_per_day: str
    # As the field shows it, local time to the minute, empty for never.
    expires: str = ""
    # The end as it is stored, to the second: kept while the field shows it.
    ends: str = ""
    # One folder per line, empty for every folder.
    folders: str = ""
    # The role a load brought it from, empty for none.
    loaded: str = ""
    # Stored without any recipient, so it sends to nobody: kept until it
    # is unticked, an empty field alone means anyone.
    nobody: bool = False
    # The first row of the import just made: it takes the cursor.
    fresh: bool = False

    @property
    def gives(self) -> bool:
        """Whether it names an account or a right."""
        return bool(self.accounts or self.groups or self.more)

    @property
    def limits(self) -> bool:
        """Whether a limit is typed."""
        return bool(self.recipients or self.max_per_day or self.expires or self.folders)


EMPTY_ROW = GrantRow([], [], "", "", "")


@dataclass(frozen=True)
class RoleTemplate:
    """A filled form of the New role page (PERMISSIONS.md 8.7): nothing
    is stored until it is saved, and every field can be changed."""

    id: str
    title: str
    summary: str
    service: tuple[str, ...]
    grants: tuple[Grant, ...]
    # Every grant that sends must name its recipients.
    recipients_required: bool = False


ROLE_TEMPLATES: dict[str, RoleTemplate] = {
    t.id: t
    for t in (
        RoleTemplate(
            "reader",
            "Reader",
            "reads mail on the accounts you choose",
            (),
            (Grant(accounts=[], allow=["mail.read"]),),
        ),
        RoleTemplate(
            "agent",
            "Agent",
            "reads, sorts and drafts on the accounts you choose, never sends: "
            "what the MCP server needs",
            (),
            (Grant(accounts=[], allow=["mail.read", "mail.write", "drafts"]),),
        ),
        RoleTemplate(
            "sender",
            "Sender",
            "sends from the accounts you choose, to the recipients you name, "
            "a few a day",
            (),
            (Grant(accounts=[], allow=["send"], max_sends_per_day=10),),
            recipients_required=True,
        ),
        RoleTemplate(
            "operator",
            "Operator",
            "connects and manages every account, reads its audit, manages webhooks",
            ("accounts.connect", "webhooks.manage"),
            (
                Grant(
                    accounts=["*"], allow=["accounts.read", "accounts.manage", "audit"]
                ),
            ),
        ),
    )
}


def _sends(allow: list[str]) -> bool:
    """Whether these rights send a mail, by a group or by a single
    operation. A name that is no right does not: the domain refuses it."""
    operations = permissions.expand_known(allow).operations
    return not operations.isdisjoint({"send_message", "send_draft"})


def require_recipients(grants: list[Grant]) -> None:
    """Refuse a grant that sends to anyone: what a template asks for."""
    for row, grant in enumerate(grants):
        if _sends(grant.allow) and not grant.recipients:
            raise GrantFormError(row, "recipients", _NO_RECIPIENTS, " ")


@dataclass(frozen=True)
class ServiceRow:
    """The service rights as the editor shows them: groups to tick, the
    rest as single operations."""

    groups: list[str]
    more: str


def service_of(names: list[str]) -> ServiceRow:
    """The editor's service rights for ``names``."""
    return ServiceRow(
        groups=[name for name in names if name in SERVICE_NAMES],
        more=" ".join(name for name in names if name not in SERVICE_NAMES),
    )


def read_service(form: FormData) -> list[str]:
    """The service rights a submitted editor holds."""
    names = texts_of(form, "service")
    names += _words(text_of(form, "service_more"))
    return list(dict.fromkeys(names))


def typed_service(form: FormData) -> ServiceRow:
    """The service rights as they were submitted, unchecked."""
    return service_of(read_service(form))


def rows_of(grants: list[Grant], zone: tzinfo) -> list[GrantRow]:
    """The editor's rows for ``grants``, their end in ``zone``, and an
    empty one to add a grant."""
    return [*(_row_of(grant, zone) for grant in grants), EMPTY_ROW]


def _row_of(grant: Grant, zone: tzinfo) -> GrantRow:
    """The row that shows ``grant``."""
    ends = grant.expires_at
    return GrantRow(
        accounts=list(grant.accounts),
        groups=[name for name in grant.allow if name in GROUP_NAMES],
        more=" ".join(name for name in grant.allow if name not in GROUP_NAMES),
        recipients="\n".join(grant.recipients or []),
        max_per_day=(
            str(grant.max_sends_per_day) if grant.max_sends_per_day is not None else ""
        ),
        expires=typed.to_field(ends, zone) if ends is not None else "",
        ends=ends.isoformat() if ends is not None else "",
        folders="\n".join(grant.folders or []),
        nobody=grant.recipients == [],
    )


def _words(value: str) -> list[str]:
    """The names a field holds, between blanks, commas and lines."""
    return [name for name in _SPLIT.split(value) if name]


def typed_rows(form: FormData) -> list[GrantRow]:
    """The rows as they were submitted, unchecked: a refused editor shows
    them again. Removed and empty rows are left out."""
    return [*(row for _, row in _typed(form)), EMPTY_ROW]


def _typed(form: FormData) -> Iterator[tuple[int, GrantRow]]:
    """Each row of the form as typed, with its index in the form, up to
    ``MAX_ROWS``. Removed rows and those that hold nothing are left
    out."""
    for index in range(min(_count(form), MAX_ROWS)):
        prefix = f"g{index}_"
        if form.get(prefix + "remove"):
            continue
        row = GrantRow(
            accounts=texts_of(form, prefix + "accounts"),
            groups=texts_of(form, prefix + "allow"),
            more=text_of(form, prefix + "more"),
            recipients=_entries(form, prefix + "recipients"),
            max_per_day=text_of(form, prefix + "max"),
            expires=text_of(form, prefix + "expires"),
            ends=text_of(form, prefix + "ends"),
            folders=_entries(form, prefix + "folders"),
            loaded=text_of(form, prefix + "loaded"),
            nobody=bool(form.get(prefix + "nobody")),
            fresh=bool(form.get(prefix + "fresh")),
        )
        if row.gives or row.limits:
            yield index, row


def _entries(form: FormData, key: str) -> str:
    """The entries of a list of a row, one per line: a field each, or the
    lines of one field."""
    lines = (
        line.strip() for value in texts_of(form, key) for line in value.splitlines()
    )
    return "\n".join(line for line in lines if line)


def _count(form: FormData) -> int:
    """How many rows the form says it has."""
    try:
        return int(str(form.get("grants") or "0"))
    except ValueError:
        return 0


def account_choices(accounts: list[Account], rows: list[GrantRow]) -> list[Any]:
    """The accounts a grant may name: every account the caller sees, and
    ids an existing grant names that it does not see (kept as they are)."""
    known = {account.id: account.email for account in accounts}
    for row in rows:
        for account_id in row.accounts:
            if account_id != "*" and account_id not in known:
                known[account_id] = account_id
    return sorted(known.items(), key=lambda item: item[1].lower())


def read_grants(form: FormData, zone: tzinfo) -> list[Grant]:
    """The grants a submitted editor holds, their end read in ``zone``."""
    count = _count(form)
    if count > MAX_ROWS:
        raise FormError(f"an editor holds {MAX_ROWS} grants at most")
    grants = []
    # The rows are counted as the editor shows them again: removed and
    # empty ones are left out there too.
    for shown, (_, row) in enumerate(_typed(form)):
        if not row.gives:
            # Limits alone: dropped, the page would say "Saved." and the
            # limits would be gone (decided 2026-12-22).
            raise GrantFormError(shown, "accounts", _LIMITS_ALONE)
        accounts = row.accounts
        allow = row.groups + _words(row.more)
        recipients = _words(row.recipients)
        # A grant a load brought names whom it sends to (PERMISSIONS.md 8.7).
        if row.loaded and _sends(allow) and not recipients:
            raise GrantFormError(shown, "recipients", _NO_RECIPIENTS, " ")
        limit = row.max_per_day
        per_day = whole_number(limit) if limit else None
        if limit and per_day is None:
            raise GrantFormError(shown, "max", "sends per day must be a number")
        # A folder's name may hold spaces: one per line.
        folders = [line.strip() for line in row.folders.splitlines() if line.strip()]
        try:
            expires_at = _end_of(row, zone)
        except typed.NotATimeError:
            raise GrantFormError(
                shown, "expires", "valid until must be a date and a time"
            ) from None
        except typed.NoSuchTimeError as skipped:
            raise GrantFormError(shown, "expires", f"valid until {skipped}") from None
        try:
            grants.append(
                Grant(
                    accounts=accounts,
                    allow=allow,
                    recipients=recipients or ([] if row.nobody else None),
                    max_sends_per_day=per_day,
                    folders=folders or None,
                    expires_at=expires_at,
                )
            )
        except ValidationError as exc:
            problem = exc.errors()[0]
            where = str(problem["loc"][0]) if problem["loc"] else ""
            if where == "recipients" and len(problem["loc"]) > 1:
                reason = f"{problem['input']} is not an address, *@domain or *"
            else:
                reason = first_problem(exc)
            name = _FIELD_OF.get(where, "accounts")
            raise GrantFormError(shown, name, reason) from None
    return grants


def _end_of(row: GrantRow, zone: tzinfo) -> datetime | None:
    """The end of a row: the one stored while the field still shows it,
    else the one typed. The field shows no seconds, and an hour a zone
    passes twice reads alike both times."""
    try:
        stored = datetime.fromisoformat(row.ends) if row.ends else None
    except ValueError:
        stored = None
    if stored is not None and stored.utcoffset() is not None:
        if typed.to_field(stored, zone) == row.expires:
            return stored
    return typed.typed_time(row.expires, zone)


def with_role(form: FormData, role: Role, template: bool = False) -> FormData:
    """``form`` with the grants of ``role`` added as further rows, each
    marked with the role, without its accounts and without an end, and
    the role's service rights ticked (PERMISSIONS.md 8.7). A ``template``
    of the code keeps its accounts and marks no row. What the form held
    stays. Nothing is stored."""
    pairs = [
        (k, v)
        for k, v in form.multi_items()
        if k not in _LOAD_FIELDS and not k.endswith("_fresh")
    ]
    index = min(_count(form), MAX_ROWS)
    first = index
    for grant in role.grants:
        if not grant.allow:
            continue
        prefix = f"g{index}_"
        row = _row_of(grant, UTC)
        pairs += [(prefix + "allow", name) for name in row.groups]
        pairs += [
            (prefix + "more", row.more),
            (prefix + "recipients", row.recipients),
            (prefix + "max", row.max_per_day),
            (prefix + "folders", row.folders),
        ]
        if template:
            pairs += [(prefix + "accounts", account) for account in grant.accounts]
        else:
            pairs.append((prefix + "loaded", role.id))
        if index == first:
            pairs.append((prefix + "fresh", "1"))
        index += 1
    ticked = texts_of(form, "service")
    more = _words(text_of(form, "service_more"))
    for name in role.service:
        if name in SERVICE_NAMES and name not in ticked:
            pairs.append(("service", name))
        elif name not in SERVICE_NAMES and name not in more:
            more.append(name)
    pairs += [("service_more", " ".join(more)), ("grants", str(index))]
    return FormData(pairs)


# What a load sets anew: the rows the form has, the further service
# rights, and the role it was asked for.
_LOAD_FIELDS = frozenset({"grants", "service_more", "load", "fill"})


def with_template(form: FormData, template: RoleTemplate) -> FormData:
    """``form`` with a template of the code added as an import adds a
    role: its grants as further rows with their accounts, its service
    rights ticked, what was typed kept, an empty name taken from it. The
    form then names the template, but keeps one that wants its
    recipients named."""
    role = Role(
        id=template.id, service=list(template.service), grants=list(template.grants)
    )
    held = ROLE_TEMPLATES.get(str(form.get("template") or ""))
    keep = held if held is not None and held.recipients_required else template
    added = with_role(form, role, template=True).multi_items()
    named = text_of(form, "id") or template.id
    pairs = [(k, v) for k, v in added if k not in ("template", "id")]
    return FormData([*pairs, ("id", named), ("template", keep.id)])
