"""The sidebar: which entries a caller sees and which carry a dot for
what waits for a person (docs/mailbox-service/UI.md, section 3), and the breadcrumb of
the mail pages.

An entry shows only to a caller with the right its page needs. The page
checks the right again through the domain: hiding an entry is a
courtesy, not a guard.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlencode

from ...data.models import Account
from ...domain.rights import Access
from ...domain.system import Attention

# A breadcrumb: (label, link) pairs, the last one the page itself.
Trail = list[tuple[str, str | None]]


@dataclass(frozen=True)
class Entry:
    # The ``page`` a route renders with, to mark the entry active.
    key: str
    label: str
    # Its icon in the sprite, by the name in Bootstrap Icons.
    icon: str
    url: str
    # Something on the page waits for a person: a dot beside the entry.
    dot: bool = False


@dataclass(frozen=True)
class Group:
    title: str | None
    entries: list[Entry]


def opens_accounts(caller: Access) -> bool:
    """Whether the page Accounts is the caller's: it lists or connects
    one. Without it the overview lists the accounts the caller may use."""
    return caller.anywhere("list_accounts") or caller.allows("create_account")


def navigation(caller: Access, attention: Attention | None = None) -> list[Group]:
    """The groups of the sidebar, each with the entries the caller may
    open. A group without entries is left out."""
    attention = attention or Attention()
    mailboxes = []
    if opens_accounts(caller):
        mailboxes.append(
            Entry("accounts", "Accounts", "at", "/ui/accounts", attention.accounts)
        )
    if caller.anywhere("list_sends"):
        mailboxes.append(Entry("sends", "Sends", "send-check", "/ui/sends"))
    if caller.allows("list_webhooks"):
        mailboxes.append(
            Entry(
                "webhooks", "Webhooks", "broadcast", "/ui/webhooks", attention.webhooks
            )
        )
    service = []
    if caller.allows("list_users"):
        service.append(Entry("users", "Users", "people", "/ui/users"))
    if caller.allows("list_roles"):
        service.append(Entry("roles", "Roles", "person-badge", "/ui/roles"))
    if caller.allows("list_activity"):
        service.append(Entry("audit", "Audit", "journal-text", "/ui/audit"))
    if caller.allows("read_service_log"):
        service.append(Entry("log", "Log", "terminal", "/ui/log"))
    if caller.allows("get_settings"):
        service.append(Entry("settings", "Settings", "gear", "/ui/settings"))
    if caller.allows("show_recovery_key"):
        service.append(Entry("recovery", "Recovery key", "key", "/ui/recovery-key"))
    groups = [
        Group(
            None,
            [
                Entry("home", "Overview", "house", "/ui"),
                Entry("mail", "Mail search", "search", "/ui/mail"),
            ],
        ),
        Group("Mailboxes", mailboxes),
        Group("Service", service),
    ]
    return [group for group in groups if group.entries]


def own_page(caller: Access) -> str:
    """The signed-in user's page, which every user may open."""
    return f"/ui/users/{caller.user_id}"


def user_tab(user_id: str, tab: str) -> str:
    """A user's page at one of its tabs (docs/mailbox-service/ui/pages.md 3)."""
    return f"/ui/users/{user_id}?tab={tab}"


def settings_tab(user_id: str) -> str:
    """The tab Settings: on the user's own page its password, time zone
    and addresses."""
    return user_tab(user_id, "settings")


def access_tab(user_id: str) -> str:
    """The tab with the user's password, second factor and tokens."""
    return user_tab(user_id, "access")


def rights_tab(user_id: str) -> str:
    """The tab with the user's roles and grants, the form Change."""
    return user_tab(user_id, "rights")


def mail_url(account_id: str, folder_id: str | None = None) -> str:
    """The mail page of an account, at one of its folders if given."""
    here = f"/ui/accounts/{account_id}/mail"
    return f"{here}?{urlencode({'folder': folder_id})}" if folder_id else here


def message_url(account_id: str, message_id: str, listed: str | None = None) -> str:
    """The page of one message of an account, with ``listed`` the list it
    was opened from, whose Newer and Older it walks."""
    here = f"/ui/accounts/{account_id}/mail/{message_id}"
    return f"{here}?{urlencode({'list': listed})}" if listed else here


# The first pair of the ``list`` of a message opened from Mail search.
SEARCHED = "in=search"


def list_url(account_id: str, listed: str) -> str:
    """The list a message was opened from, by the value of its ``list``:
    Mail search, or a folder of the account."""
    if listed.startswith(SEARCHED):
        rest = listed[len(SEARCHED) :].lstrip("&")
        return f"/ui/mail?{rest}" if rest else "/ui/mail"
    return f"{mail_url(account_id)}?{listed}"


def opens_mail(caller: Access, account_id: str) -> bool:
    """Whether the mail page of the account is the caller's: it shows the
    folders and the messages."""
    return caller.allows("list_messages", account_id) and caller.allows(
        "list_folders", account_id
    )


def outbox_url(account_id: str) -> str:
    """The outbox page of an account."""
    return f"/ui/accounts/{account_id}/outbox"


# Any of these opens the outbox page of an account (OutboxJobs._whose).
_OUTBOX = ("list_outbox", "list_sends", "update_account")


def outboxes(caller: Access, account_ids: Iterable[str]) -> set[str]:
    """Of ``account_ids``, those whose outbox page the caller may open: a
    count of an account's sends links there, else it is text alone."""
    return {
        account_id
        for account_id in account_ids
        if any(caller.allows(op, account_id) for op in _OUTBOX)
    }


def mail_trail(
    caller: Access, account: Account, folder: tuple[str, str] | None = None
) -> Trail:
    """Accounts › the account's mail › a folder, for the pages of one
    account's mail. ``folder``: its id and name. A caller without the
    page Accounts starts at the overview, which lists its accounts."""
    trail: Trail = [
        ("Accounts", "/ui/accounts") if opens_accounts(caller) else ("Overview", "/ui"),
        (account.email, mail_url(account.id)),
    ]
    if folder is not None:
        folder_id, name = folder
        trail.append((name, mail_url(account.id, folder_id)))
    return trail
