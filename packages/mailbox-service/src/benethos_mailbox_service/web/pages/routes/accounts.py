"""Accounts: list, connect from the address (docs/mailbox-service/UI.md, 6.1), change,
verify, remove."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import SecretStr
from starlette.datastructures import FormData

from benethos_mailbox_common.log import redact
from benethos_mailbox_common.mail import marks

from ....data.models import Account, AccountStatus, Capability, ProviderType
from ....domain.accounts import (
    AccountService,
    Rename,
    SeenNames,
    connection_of,
    connections,
    takes_server_name,
)
from ....domain.discovery import connectable, sign_in_possible, sign_ins
from ....domain.rights import Access
from ....domain.system import StatusService
from ....errors import MailboxServiceError, ProviderAuthError
from ...errors import status_of
from ...services import Accounts, Discoverer, Status, get_accounts, get_oauth
from ...urls import oauth_callback
from ..deps import Actor, Viewer
from ..filters import Field, filter_bar
from ..forms import REFUSED, failing, text_of, whole_number
from ..navigation import opens_mail, outboxes
from ..refusals import in_page_words
from ..session import is_reload, take_once
from ..templates import PAGE_SIZE, back, page_links, render, render_part
from ..words import options, provider_options, word
from .oauth import CONNECT_ADDRESS

router = APIRouter()

# Connection settings a form may carry, as the kinds of account describe
# them (UNIFORM U6), and which of them are numbers.
_FIELDS = {f.name: f for c in connections() for f in c.fields}
SETTING_FIELDS = tuple(_FIELDS)
NUMBERS = {name for name, field in _FIELDS.items() if field.number}

# What an account can do, in the order shown: its word for a person and
# the tooltip that says it. It tells why a button is missing on its mail
# pages. The rest is not for a person.
CAN = {
    Capability.SEARCH: ("search", "Lists filter by text, sender, date and more"),
    Capability.THREADS: ("conversations", "Mail is grouped by its conversation"),
    Capability.READ_STATE: ("read state", "Mail is marked read and unread"),
    Capability.STARS: ("stars", "Mail is starred"),
    Capability.KEYWORDS: ("keywords", "Mail carries keywords of your own"),
    Capability.FOLDERS: ("folders", "Folders are made, renamed and removed"),
    Capability.MOVE: ("move", "Mail moves between folders"),
    Capability.LABELS: ("several folders", "A mail lies in several folders at once"),
    Capability.TRASH: ("trash", "A deleted mail goes to the trash"),
    Capability.DRAFTS: ("drafts", "Drafts are kept on the server"),
    Capability.SEND: ("send", "Mail is sent from the account"),
    Capability.PUSH: ("push", "New mail arrives within seconds, without polling"),
    Capability.SENDER_CHECK: (
        "sender check",
        "A message says whether its sender passed the checks of the server",
    ),
}


def _can(account: Account) -> list[tuple[str, str]]:
    """What the account can do, in words, each with its tooltip."""
    return [shown for able, shown in CAN.items() if able in account.capabilities]


def _marks(account: Account) -> list[str]:
    """The marks the account sets, in words (UNIFORM U3)."""
    return [mark.word for mark in marks.marks_of(account.marks.written)]


def _settings(form: FormData) -> dict[str, str | int | bool]:
    """The filled-in connection fields. Empty ones are left out."""
    found: dict[str, str | int | bool] = {}
    for key in SETTING_FIELDS:
        value = text_of(form, key)
        if not value:
            continue
        number = whole_number(value) if key in NUMBERS else None
        found[key] = value if number is None else number
    return found


def _submitted(
    form: FormData, stored: Mapping[str, object] = MappingProxyType({})
) -> dict[str, str | int | bool | None]:
    """The settings the form sent, ``None`` for a field sent empty. A field
    the form did not send is left out and changes nothing, and so does a
    choice that shows its default where nothing is ``stored``. The domain
    compares them with the stored ones."""
    submitted: dict[str, str | int | bool | None] = {
        key: value
        for key, value in _settings(form).items()
        if key in stored or not _FIELDS[key].choices or value != _FIELDS[key].default
    }
    for key in SETTING_FIELDS:
        if key in form and not text_of(form, key):
            submitted[key] = None
    return submitted


@dataclass(frozen=True, slots=True)
class AccountForm:
    """An account's editor as it was submitted, the password left out."""

    display_name: str
    settings: dict[str, str]

    @classmethod
    def of(cls, form: FormData) -> AccountForm:
        return cls(
            display_name=text_of(form, "display_name"),
            settings={key: text_of(form, key) for key in SETTING_FIELDS},
        )


def _credentials(form: FormData) -> dict[str, SecretStr]:
    """The secret typed into the password field: an API token where the
    form signs in with one (JMAP), else a password."""
    value = text_of(form, "password", strip=False)
    field = "token" if text_of(form, "auth") == "token" else "password"
    return {field: SecretStr(value)} if value else {}


@router.get("/accounts")
async def list_accounts(
    request: Request, caller: Viewer, accounts: Accounts, service: Status
) -> HTMLResponse:
    # A kind the installation does not offer stays a choice once chosen.
    chosen = [
        p for p in ProviderType if p.value == request.query_params.get("provider")
    ]
    bar = filter_bar(
        request,
        (
            Field("provider", "Provider", "select", provider_options(chosen)),
            Field("status", "Status", "select", options("account_status")),
        ),
        search=Field("address", "Address"),
    )
    problem = ""
    try:
        provider = (
            ProviderType(bar.value("provider")) if bar.value("provider") else None
        )
        status = AccountStatus(bar.value("status")) if bar.value("status") else None
    except ValueError:
        provider, status, problem = None, None, "Filter: unknown provider or status"
    found = accounts.page(
        caller,
        limit=PAGE_SIZE,
        cursor=request.query_params.get("cursor"),
        address=bar.value("address") or None,
        provider=provider,
        status=status,
    )
    table: dict[str, Any] = {
        "bar": bar,
        "accounts": found.items,
        "healths": service.healths(caller, found.items),
        # The account page's links in each row, where the caller may.
        "readable": {a.id for a in found.items if opens_mail(caller, a.id)},
        "auditable": {a.id for a in found.items if caller.allows("list_sends", a.id)},
        "outboxes": outboxes(caller, (a.id for a in found.items)),
        "pages": page_links(request, found.next_cursor),
        "can_create": caller.allows("create_account"),
    }
    if is_reload(request):
        # The table reloads itself, with the same filter and page.
        return render_part(request, "partials/accounts_table.html", **table)
    return render(
        request,
        "pages/accounts.html",
        page="accounts",
        problem=problem,
        **table,
    )


@router.get("/accounts/new")
async def new_account(request: Request, caller: Viewer) -> HTMLResponse:
    caller.require("create_account")
    # The address of a sign-in at a provider that failed, kept for the field.
    return _connect_page(request, take_once(request, CONNECT_ADDRESS) or "")


def _connect_page(
    request: Request, email: str, status_code: int = 200, **context: Any
) -> HTMLResponse:
    """The connect page: the address, and what follows from it."""
    context.setdefault("discovery", None)
    context.setdefault("retry", None)
    return render(
        request,
        "pages/account_new.html",
        page="accounts",
        status_code=status_code,
        email=email,
        oauth_providers=_oauth_providers(request),
        in_browser=_in_browser(request, *get_oauth(request).providers()),
        with_code=_with_code(request, *get_oauth(request).providers()),
        connections={p.value: connection_of(p) for p in ProviderType},
        by_hand=[
            c
            for c in connections()
            if c.by_hand and get_accounts(request).offers(ProviderType(c.kind))
        ],
        **context,
    )


def _in_browser(request: Request, *providers: ProviderType) -> set[str]:
    """The providers whose sign-in in the browser can come back here. The
    others sign in with a code only."""
    oauth = get_oauth(request)
    return {
        p.value for p in providers if oauth.in_browser(p, oauth_callback(request, p))
    }


def _with_code(request: Request, *providers: ProviderType) -> set[str]:
    """The providers that offer a sign-in with a code."""
    oauth = get_oauth(request)
    return {p.value for p in providers if oauth.with_code(p)}


def _oauth_providers(request: Request) -> list[str]:
    """The providers an account can sign in with here, e.g. microsoft."""
    return [p.value for p in get_oauth(request).providers()]


@router.post("/accounts/discover")
async def discover(request: Request, caller: Actor, discovery: Discoverer) -> Response:
    """The ways to connect an address. A POST, so the address stays out of
    access logs, answered with the page itself: a lookup changes nothing."""
    form = await request.form()
    email = text_of(form, "email")
    with failing(
        "/ui/accounts/new",
        again=lambda err: _connect_page(request, email, REFUSED),
    ):
        found = await discovery.discover(caller, email)
    return _connect_page(
        request,
        email,
        discovery=found,
        usable=connectable(found.candidates),
        sign_ins=sign_ins(found.candidates, _oauth_providers(request)),
        sign_in_possible=sign_in_possible(found.candidates),
    )


@router.post("/accounts")
async def create_account(
    request: Request, caller: Actor, accounts: Accounts
) -> Response:
    """The servers are tried before anything is stored. A refusal shows
    the page again with what was typed, the password left out."""
    form = await request.form()
    email = text_of(form, "email")
    settings = _settings(form)
    display_name = text_of(form, "display_name")
    try:
        provider = ProviderType(str(form.get("provider") or ""))
    except ValueError:
        return back(request, "/ui/accounts/new", error="Unknown provider.")
    try:
        account = await accounts.create(
            caller,
            provider,
            email,
            display_name or None,
            settings,
            _credentials(form),
        )
    except MailboxServiceError as exc:
        refused = isinstance(exc, ProviderAuthError)
        retry = {
            "provider": provider.value,
            "settings": settings,
            "display_name": display_name,
            "error": redact.redact(in_page_words(exc.message)),
            # The field to mark: the secret the provider refused, or the
            # setting that cannot be. None for any other failure.
            "field": "password" if refused else _setting_of(exc),
            # Refused at the provider, the servers were right: their fold
            # stays closed. Not reached, or refused here, they are opened.
            "servers_open": not refused,
        }
        return _connect_page(request, email, status_of(exc), retry=retry)
    return back(request, f"/ui/accounts/{account.id}", f"{account.email} connected.")


def _setting_of(exc: MailboxServiceError) -> str | None:
    """The setting of the form a refusal names, None without one."""
    return exc.field if exc.field in SETTING_FIELDS else None


@router.get("/accounts/{account_id}")
async def account(
    request: Request,
    caller: Viewer,
    account_id: str,
    accounts: Accounts,
    status: Status,
) -> HTMLResponse:
    """With ``?suggest=1`` the names receiving servers wrote into the
    newest mails, for whoever may change the account. Without it the page
    reads nothing from the mailbox."""
    names = None
    if (
        request.query_params.get("suggest") == "1"
        and caller.allows("update_account", account_id)
        and caller.allows("list_server_names", account_id)
        and takes_server_name(accounts.get(caller, account_id).provider)
    ):
        try:
            names = await accounts.server_names(caller, account_id)
        except MailboxServiceError as exc:
            return _account_page(
                request,
                caller,
                account_id,
                accounts,
                status,
                err=in_page_words(exc.message),
            )
    return _account_page(request, caller, account_id, accounts, status, names=names)


def _account_page(
    request: Request,
    caller: Access,
    account_id: str,
    accounts: AccountService,
    status: StatusService,
    form: FormData | None = None,
    err: str | None = None,
    names: SeenNames | None = None,
) -> HTMLResponse:
    """An account's page. With ``form`` its editor shows what was typed,
    the password left out. ``names``: the receiving servers' names the
    newest mails carry, where a person asked for them."""
    found = accounts.get(caller, account_id)
    return render(
        request,
        "pages/account.html",
        page="accounts",
        status_code=REFUSED if err else 200,
        err=err,
        typed=AccountForm.of(form) if form is not None else None,
        account=found,
        can_read=opens_mail(caller, account_id),
        can_audit=caller.allows("list_sends", account_id),
        can_update=caller.allows("update_account", account_id),
        can_verify=caller.allows("verify_account", account_id),
        can_delete=caller.allows("delete_account", account_id),
        signs_in_with_oauth=accounts.signs_in_with_oauth(found.provider),
        in_browser=_in_browser(request, found.provider),
        with_code=_with_code(request, found.provider),
        connection=connection_of(found.provider),
        can=_can(found),
        sets_marks=_marks(found),
        sync=status.sync_of(caller, account_id),
        takes_server_name=takes_server_name(found.provider),
        can_list_names=caller.allows("list_server_names", account_id),
        names=names,
    )


@router.post("/accounts/{account_id}")
async def update_account(
    request: Request,
    caller: Actor,
    account_id: str,
    accounts: Accounts,
    status: Status,
) -> Response:
    form = await request.form()
    here = f"/ui/accounts/{account_id}"
    rename = None
    if "display_name" in form:
        rename = Rename(AccountForm.of(form).display_name or None)
    typed_secret = bool(_credentials(form))

    with failing(
        here,
        again=lambda err: _account_page(
            request, caller, account_id, accounts, status, form, err
        ),
    ):
        stored = accounts.get(caller, account_id).settings
        try:
            await accounts.update(
                caller,
                account_id,
                settings=_submitted(form, stored),
                credentials=_credentials(form),
                rename=rename,
            )
        except ProviderAuthError as exc:
            # The provider refused the secret just typed: its field says so.
            exc.field = "password" if typed_secret else None
            raise
    return back(request, here, "Saved.")


@router.post("/accounts/{account_id}/verify")
async def verify_account(
    request: Request, caller: Actor, account_id: str, accounts: Accounts
) -> Response:
    here = f"/ui/accounts/{account_id}"
    with failing(here):
        checked = await accounts.verify(caller, account_id)
    return back(
        request,
        here,
        f"Signed in to the provider. Status: {word('account_status', checked.status)}.",
    )


@router.post("/accounts/{account_id}/delete")
async def delete_account(
    request: Request, caller: Actor, account_id: str, accounts: Accounts
) -> Response:
    with failing(f"/ui/accounts/{account_id}"):
        await accounts.delete(caller, account_id)
    return back(request, "/ui/accounts", "Account removed from the service.")
