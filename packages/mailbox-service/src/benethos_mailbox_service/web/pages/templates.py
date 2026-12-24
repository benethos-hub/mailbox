"""Templates of the configuration UI: the Jinja2 environment, its filters and
``render``. The only module that imports ``jinja2``.

Formatting happens in the filters here, never in a template. A missing
value shows as ``—``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from contextvars import ContextVar
from datetime import UTC, datetime, tzinfo
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlencode, urlsplit

import jinja2
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from benethos_mailbox_common.mail import addresses as readable_addresses
from benethos_mailbox_common.mail import marks
from benethos_mailbox_common.times import shown, stamps
from benethos_mailbox_common.values import text

from ... import __version__
from ...common.clock import utc_now
from ...common.urls import path_and_query
from ...data.models import Address
from ...domain.accounts import connection_of
from ...domain.auth import MAX_CODE, MAX_PASSWORD, MIN_PASSWORD
from ...domain.rights import Access
from ...domain.rights import connection_of as app_of
from ...domain.system import Attention
from ...domain.users import MAX_DESCRIPTION
from ...errors import MailboxServiceError
from ..services import get_status
from . import refusals, settings_words, words
from .navigation import navigation, own_page
from .sender import sender_tag
from .session import (
    PATH,
    Left,
    SignInRequiredError,
    found_for,
    leave_next,
    take_left,
)
from .zone import zone_of

HERE = Path(__file__).resolve().parent
TEMPLATE_DIR = HERE / "templates"
STATIC_DIR = HERE / "static"
MISSING = "—"
# Items per page of a list.
PAGE_SIZE = 50

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
# A typo in a template raises instead of rendering an empty cell.
templates.env.undefined = jinja2.StrictUndefined


# The zone of the page being rendered, set by ``render``. A macro a
# template imports sees no context of the page, so the filters read it
# here.
_ZONE: ContextVar[tzinfo] = ContextVar("ui_zone", default=UTC)


def time_zone() -> str:
    """The name of the zone the page's times are in."""
    return str(_ZONE.get())


def when(value: datetime | None) -> str:
    """Date and time to the minute in the page's zone, with the zone's
    short name."""
    if value is None:
        return MISSING
    return shown.to_minute(value, _ZONE.get())


def short_date(value: datetime | None) -> str:
    """A time in a mail list, in the page's zone: today the time of day
    alone, this year the day and the month, older the day with its year.
    ``when`` is its title."""
    if value is None:
        return MISSING
    return shown.to_short(value, _ZONE.get(), utc_now())


def ago(value: datetime | None) -> str:
    """A time in a list: under a day ago "3 minutes ago", older as
    ``when``. A time to come is ``when`` as well."""
    if value is None:
        return MISSING
    return shown.to_ago(value, _ZONE.get(), utc_now())


def moment(value: datetime) -> str:
    """A time of the log as its lines write it, ISO 8601 to the
    millisecond with the offset, in the page's zone."""
    return stamps.to_log(value, _ZONE.get())


def past(value: datetime | None) -> bool:
    """Whether a time has come: an expired grant, for example."""
    return value is not None and value <= utc_now()


def size(value: int | None) -> str:
    if value is None:
        return MISSING
    number = float(value)
    for unit in ("B", "KB", "MB"):
        if number < 1024 or unit == "MB":
            return f"{number:.0f} {unit}" if unit == "B" else f"{number:.1f} {unit}"
        number /= 1024
    return MISSING  # pragma: no cover


def address(value: Address | None) -> str:
    """``Name <email>``, or the email alone."""
    if value is None:
        return MISSING
    return readable_addresses.readable(value.name, value.email)


# An id the service makes: a prefix, an underscore and 64 hex digits.
_ID = re.compile(r"\b([a-z]{2,12}_)([0-9a-f]{64})\b")


def id_parts(value: str) -> list[tuple[str, str | None]]:
    """A sentence in parts, each id cut to its start with the whole beside
    it: (shown, whole), whole None for the text between."""
    parts: list[tuple[str, str | None]] = []
    at = 0
    for found in _ID.finditer(value):
        if found.start() > at:
            parts.append((value[at : found.start()], None))
        parts.append((f"{found.group(1)}{found.group(2)[:8]}…", found.group(0)))
        at = found.end()
    if at < len(value):
        parts.append((value[at:], None))
    return parts


def sender_name(value: Address | None) -> str:
    """The name alone, the email when there is no name: one line of a
    mail list, with :func:`address` as its title."""
    if value is None:
        return MISSING
    return (value.name or "").strip() or value.email


def addresses(values: Iterable[Address] | None) -> str:
    return ", ".join(address(v) for v in values or []) or MISSING


def or_missing(value: Any) -> Any:
    return MISSING if value is None or value == "" else value


def own_keywords(values: Iterable[str]) -> list[str]:
    """The keywords a person sets, without those of the mail protocol
    (docs/mailbox-service/UI.md, 4.4)."""
    return marks.personal(values)


def protocol_flags(values: Iterable[str]) -> list[str]:
    """The keywords of the mail protocol a person cares about, in words:
    a mark in the words of ``mailbox-common``, another as it is named
    (docs/mailbox-service/UI.md, 4.4)."""
    found = []
    for value in values:
        if not marks.protocol(value):
            continue
        mark = marks.mark_of(value)
        if mark is None:
            found.append(value.lstrip("$"))
        elif mark.shown:
            found.append(mark.word)
    return found


# The icon of each mark a list draws (``replied``), by its name in
# Bootstrap Icons.
MARK_ICONS = {marks.ANSWERED.keyword: "reply", marks.FORWARDED.keyword: "forward"}


def mark_icon(mark: marks.Mark) -> str:
    """The icon a list draws for ``mark``."""
    return MARK_ICONS[mark.keyword]


def replied(values: Iterable[str]) -> list[marks.Mark]:
    """Whether a message was answered or forwarded, as a list shows it."""
    return [m for m in marks.marks_of(values) if m in (marks.ANSWERED, marks.FORWARDED)]


def signs_in_at(provider: str) -> str:
    """Where a person signs in for an account of ``provider``, as its kind
    describes it: Google for Gmail."""
    return connection_of(provider).signs_in_at or provider.capitalize()


def segment(value: str) -> str:
    """Free text as one part of a path, e.g. a role name."""
    return quote(str(value), safe="")


templates.env.filters.update(
    when=when,
    ago=ago,
    short_date=short_date,
    past=past,
    moment=moment,
    size=size,
    address=address,
    sender_name=sender_name,
    id_parts=id_parts,
    addresses=addresses,
    or_missing=or_missing,
    own_keywords=own_keywords,
    protocol_flags=protocol_flags,
    replied=replied,
    mark_icon=mark_icon,
    segment=segment,
    # 3 accounts, 1 role: the count a list's card names.
    plural=text.plural,
    signs_in_at=signs_in_at,
    sender_tag=sender_tag,
    # The app's id of a connection's credential, None for any other.
    app_of=app_of,
    # A refusal of the domain in the pages' words (UI 4.7).
    refusal=refusals.in_page_words,
    setting_value=settings_words.value_words,
    after_change=settings_words.after_change,
    after_setting=settings_words.after,
)
# Where passkeys work, one sentence for every place that says so.
PASSKEYS_ELSEWHERE = (
    "Passkeys work where the UI is opened at a name over HTTPS, or at "
    "localhost. Open it at the public address of the service to use them."
)

templates.env.globals.update(
    APP_NAME="Mailbox",
    ADDRESS_SETTINGS=settings_words.ADDRESSES,
    PASSKEYS_ELSEWHERE=PASSKEYS_ELSEWHERE,
    VERSION=__version__,
    # The limits the domain checks, for the fields of the forms.
    MAX_CODE=MAX_CODE,
    MAX_DESCRIPTION=MAX_DESCRIPTION,
    MIN_PASSWORD=MIN_PASSWORD,
    MAX_PASSWORD=MAX_PASSWORD,
    time_zone=time_zone,
    # The words of the pages for the values of the API.
    word=words.word,
    provider_word=words.provider_word,
    right_word=words.right_word,
)


def render(
    request: Request,
    template: str,
    *,
    page: str,
    status_code: int = 200,
    dots: Attention | None = None,
    **context: Any,
) -> HTMLResponse:
    """A page, with what the layout needs: the active navigation entry, the
    entries the caller may open and their dots, the session's CSRF token,
    who is signed in, the zone its times are in, and what a form left
    (``Left``), under the names of ``_shown_as``. What a refusal names
    and the page lacks, a dialog or a marked field, is left out of it:
    the error then stands at the top alone.
    ``dots``: the dots, where the page read them already."""
    found = found_for(request)
    session = found.session if found is not None else None
    access = found.access if found is not None else None
    attention = dots
    if attention is None and access is not None:
        attention = _attention(request, access)
    context.update(
        page=page,
        csrf=session.csrf if session is not None else "",
        me=access,
        nav=navigation(access, attention) if access is not None else [],
        own_page=own_page(access) if access is not None else None,
        # For the account menu: whether a code follows the password.
        factor_on=session is not None and session.factor is not None,
        zone=zone_of(request),
    )
    for name, value in _shown_as(take_left(request)).items():
        if context.get(name) is None:
            context[name] = value
    context["err_marked"] = bool(context["err_field"])
    response = _respond(request, template, context, status_code)
    unseen = _unseen(bytes(response.body), context)
    if unseen:
        response = _respond(request, template, {**context, **unseen}, status_code)
    return response


def render_part(request: Request, template: str, **context: Any) -> HTMLResponse:
    """A part of a page that reloads itself (docs/mailbox-service/ui/pages.md 5):
    without the layout, and without what the session keeps to show
    once, which waits for the next whole page."""
    found = found_for(request)
    context.update(
        me=found.access if found is not None else None, zone=zone_of(request)
    )
    return _respond(request, template, context, 200)


def _respond(
    request: Request, template: str, context: dict[str, Any], status_code: int
) -> HTMLResponse:
    zone = _ZONE.set(context["zone"])
    try:
        # Rendered here, while the zone is set.
        response: HTMLResponse = templates.TemplateResponse(
            request, template, context, status_code=status_code
        )
    finally:
        _ZONE.reset(zone)
    return response


def _shown_as(left: Left) -> dict[str, Any]:
    """What a form left, by the names the templates read it as."""
    return {
        "msg": left.message,
        "err": left.error,
        "codes_left": left.codes_left,
        "open_dialog": left.dialog,
        "open_first": left.first,
        "err_field": left.field,
        "left_typed": left.typed,
    }


def _unseen(body: bytes, context: dict[str, Any]) -> dict[str, Any]:
    """What a refusal names that the page does not show: a dialog that is
    gone meanwhile, whose error then stands at the top, and a field that
    no control of the page marks. Text on a page is escaped, so neither
    is found in it."""
    if not context["err"]:
        return {}
    unseen: dict[str, Any] = {}
    dialog = context["open_dialog"]
    if dialog and f'<dialog class="ask form-dialog" id="{escape(dialog)}"' not in (
        body.decode()
    ):
        unseen["open_dialog"] = None
    if context["err_marked"] and b'aria-invalid="true"' not in body:
        unseen["err_marked"] = False
    return unseen


def _attention(request: Request, access: Access) -> Attention | None:
    """The dots of the sidebar, None when they cannot be told: a page
    and the error page still open without them."""
    try:
        return get_status(request).attention(access)
    except MailboxServiceError:
        return None


def is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def leave(request: Request, redirect: Response) -> Response:
    """``redirect``, which htmx follows as a whole page."""
    if is_htmx(request):
        return Response(
            status_code=204, headers={"HX-Redirect": redirect.headers["location"]}
        )
    return redirect


def redirect_to(request: Request, target: str) -> Response:
    """To ``target``: a 303, which htmx follows as a whole page."""
    return leave(request, RedirectResponse(target, status_code=303))


def back(
    request: Request,
    path: str,
    message: str | None = None,
    error: str | None = None,
    left: Left | None = None,
) -> Response:
    """Post/Redirect/Get: the browser lands on a GET, a reload repeats
    nothing. The message waits in the session for the next page, never in
    the URL, so a link cannot put words into the UI, and so does what a
    refused form ``left`` beside its error. Many paths carry an id from
    the URL, so this is where every one of them stays in the UI."""
    try:
        if left is not None or message or error:
            leave_next(request, left or Left(message=message, error=error))
    except SignInRequiredError:
        pass  # signed out meanwhile: the sign-in page says so
    return RedirectResponse(local_path(path, PATH), status_code=303)


def local_path(value: str | None, fallback: str) -> str:
    """Where to go after a form: a page of this UI, never another site.
    A browser resolves a dot segment, also as ``%2e%2e``, before it asks
    the server, so a path with one could leave the UI. The result starts
    with ``PATH`` by construction, so ``value`` cannot name a host. A
    host ``urlsplit`` cannot read, such as ``//[``, is no page of it."""
    try:
        parts = urlsplit(value or "")
    except ValueError:
        return fallback
    inside = parts.path == PATH or parts.path.startswith(PATH + "/")
    segments = unquote(parts.path).replace("\\", "/").split("/")
    if parts.scheme or parts.netloc or not inside or {".", ".."} & set(segments):
        return fallback
    return PATH + path_and_query(value or "")[len(PATH) :]


def page_links(
    request: Request,
    cursor: str | None,
    path: str | None = None,
    query: list[tuple[str, str]] | None = None,
) -> tuple[str | None, str | None]:
    """Links to the next page (this query with the next cursor) and, from a
    later page, back to the first. ``path`` as for ``filter_bar``, and
    ``query`` the list's own, where the page answers a form."""
    asked = request.query_params.multi_items() if query is None else query
    query = [(k, v) for k, v in asked if k != "cursor"]
    here = path or request.url.path
    more = f"{here}?{urlencode([*query, ('cursor', cursor)])}" if cursor else None
    first = None
    if "cursor" in request.query_params:
        first = f"{here}?{urlencode(query)}" if query else here
    return more, first
