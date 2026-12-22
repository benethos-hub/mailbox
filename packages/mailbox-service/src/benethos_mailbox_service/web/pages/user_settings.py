"""What the tab Settings of a user's page shows (docs/mailbox-service/ui/
pages.md 3): on the user's own page its password, its time zone to
choose and its addresses, on another's the zone to read and the
addresses for whoever may update the user."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from ...domain.rights import Access
from ...domain.users import AddressReview
from ..services import get_attach_urls, get_passwords, get_zones
from .passkeys import offered
from .zone import browser_zone

# What a fetched file is attached to.
ATTACHING = ("create_draft", "send_message")


def settings_of(
    request: Request,
    caller: Access,
    user_id: str,
    can_update: bool,
    typed_urls: list[str] | None,
    url_review: AddressReview | None,
) -> dict[str, Any]:
    """The values of the tab. ``can_update``: the caller may update the
    user, its addresses among it."""
    zones = get_zones(request)
    own = user_id == caller.user_id
    own_urls = own and caller.allows("set_own_attach_urls")
    shown: dict[str, Any] = {
        "zone_chosen": zones.zone_of(caller)
        if own
        else zones.zone_of_user(caller, user_id),
        "own_urls": own_urls,
        "url_action": "/ui/attach-urls"
        if own_urls and not can_update
        else f"/ui/users/{user_id}/attach-urls",
        "urls_editable": can_update or own_urls,
        # A file is fetched for a draft or a mail to send: the addresses
        # are left out of the own page of a user who may do neither, keeps
        # none and may set none.
        "attaches": not own or own_urls or any(caller.anywhere(op) for op in ATTACHING),
        "typed_urls": [url for url in typed_urls if url.strip()]
        if typed_urls is not None
        else None,
        "url_review": url_review,
        **_proof_of(request, caller, can_update or own_urls),
    }
    if not own:
        return shown
    browser = browser_zone(request)
    pw_code = get_passwords(request).needs_code(caller)
    # One challenge for the page: the session keeps the last one offered,
    # so the password and the addresses carry the same.
    pw_ways = (shown["ways"] or offered(request, caller.user_id)) if pw_code else None
    return {
        **shown,
        "zone_names": zones.names(),
        "browser": str(browser) if browser is not None else None,
        "shared_urls": get_attach_urls(request).installation(),
        "pw_needs_code": pw_code,
        "pw_ways": pw_ways,
    }


def _proof_of(request: Request, caller: Access, asked: bool) -> dict[str, Any]:
    """What the save of the user's addresses asks of the caller, where it
    is shown: a code or a passkey as well with a second factor."""
    if not asked:
        return {"needs_code": False, "ways": None}
    return {
        "needs_code": get_attach_urls(request).has_second_factor(caller),
        "ways": offered(request, caller.user_id),
    }
