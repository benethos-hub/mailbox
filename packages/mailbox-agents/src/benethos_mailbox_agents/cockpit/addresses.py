"""The addresses of the cockpit's lists and messages: what an address
narrows a list by, every value checked, and the addresses built from it,
of a page of a list and of a message within that list."""

from __future__ import annotations

from urllib.parse import urlencode

from ..store import STATES, Narrowed, Position
from . import listing, words

__all__ = [
    "BY",
    "LIMIT",
    "MAX_LIMIT",
    "RESULTS",
    "filters_of",
    "given",
    "list_address",
    "message_address",
    "narrowed_of",
]

# The newest results an instance shows, and the most it shows.
LIMIT = 50
MAX_LIMIT = 200
# Who made a decision, as the filter of a list names it.
BY = words.DECIDERS
# Where the list of an instance starts on its page.
RESULTS = "#results"


def given(value: str | None) -> str | None:
    """A value of the address, none when it is empty, as a form sends a
    choice left open."""
    return value or None


def narrowed_of(
    state: str | None,
    keyword: str | None,
    label: str | None,
    by: str | None,
    before: str | None = None,
) -> Narrowed:
    """What the address narrows the list by, every value checked. One that
    does not fit raises :class:`ValueError`, which the page answers with
    400. A keyword and a label are checked against the state when it is
    read. The keyword :data:`listing.NO_KEYWORD` asks for the messages
    without one."""
    if (state is not None and state not in STATES) or (by is not None and by not in BY):
        raise ValueError("not a value of the address")
    position = None if before is None else listing.position_of(before)
    return Narrowed(
        state=state,
        keyword=None if keyword == listing.NO_KEYWORD else keyword,
        no_keyword=keyword == listing.NO_KEYWORD,
        label=label,
        source="model" if by == "model" else "baseline" if by else None,
        before=position,
    )


def _filters(narrowed: Narrowed) -> list[tuple[str, str]]:
    given = (
        ("state", narrowed.state),
        ("keyword", listing.NO_KEYWORD if narrowed.no_keyword else narrowed.keyword),
        ("label", narrowed.label),
        ("by", narrowed.source),
    )
    return [(key, value) for key, value in given if value is not None]


def filters_of(narrowed: Narrowed) -> str:
    """The filters of ``narrowed`` as the query of an address, empty
    without one. Its position stays out."""
    pairs = _filters(narrowed)
    return f"?{urlencode(pairs)}" if pairs else ""


def list_address(
    name: str, narrowed: Narrowed, limit: int, before: Position | None
) -> str:
    """The address of the list of ``name`` with the filters of ``narrowed``,
    the limit when it is not the default, and the position ``before``. It
    leads to the results, below the profile and the counts."""
    pairs = _filters(narrowed)
    if limit != LIMIT:
        pairs.append(("limit", str(limit)))
    if before is not None:
        pairs.append(("before", listing.token_of(before)))
    query = f"?{urlencode(pairs)}" if pairs else ""
    return f"/agents/{name}{query}{RESULTS}"


def message_address(name: str, link: str, narrowed: Narrowed) -> str:
    """The address of the message of ``link`` below the instance ``name``,
    with the filters of the list it is seen within."""
    return f"/agents/{name}/messages/{link}{filters_of(narrowed)}"
