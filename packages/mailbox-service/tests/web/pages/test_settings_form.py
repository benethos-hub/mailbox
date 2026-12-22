"""What the form of the page Settings changes: each field it holds
otherwise than the page showed it, read against ``was`` and never against
what is stored now."""

from __future__ import annotations

import json

import pytest

from benethos_mailbox_service.domain.settings import Edits, Offered
from benethos_mailbox_service.errors import BadRequestError
from benethos_mailbox_service.web.pages.settings_form import Typed, edits_of


def _offer(
    *,
    switch: bool = False,
    number: bool = False,
    choices: tuple[str, ...] = (),
    listed: bool = False,
) -> Offered:
    return Offered(
        confirm=True,
        switch=switch,
        number=number,
        choices=choices,
        listed=listed,
        reset=True,
        take=False,
        default=None,
    )


OFFERED = {
    "loopback": _offer(switch=True),
    "hours": _offer(number=True),
    "level": _offer(choices=("info", "debug")),
    "hosts": _offer(listed=True),
}
HOSTS = json.dumps(["a.example", "b.example"])


def _edits(name: str, *values: str, was: str = "", reset: bool = False) -> Edits:
    return edits_of({name: Typed(values, was, reset)}, OFFERED)


@pytest.mark.parametrize(
    ("name", "values", "was"),
    [
        ("loopback", ("1",), "1"),
        ("loopback", (), ""),
        ("hours", (" 8 ",), "8"),
        ("hours", ("8.0",), "8"),
        ("hours", ("",), ""),
        ("level", ("info",), "info"),
        ("hosts", ("a.example", " b.example ", ""), HOSTS),
        ("hosts", (), "[]"),
        ("hosts", ("",), ""),
    ],
)
def test_a_field_as_the_page_showed_it_is_no_change(
    name: str, values: tuple[str, ...], was: str
) -> None:
    assert _edits(name, *values, was=was) == Edits()


def test_a_field_held_otherwise_is_a_change_in_the_words_of_its_kind() -> None:
    assert _edits("loopback", was="1").values == {"loopback": False}
    assert _edits("loopback", "1").values == {"loopback": True}
    assert _edits("hours", " 2 ", was="8").values == {"hours": "2"}
    assert _edits("hours", "", was="8").values == {"hours": ""}
    assert _edits("hours", "soon", was="8").values == {"hours": "soon"}
    assert _edits("level", "debug", was="info").values == {"level": "debug"}
    assert _edits("hosts", "b.example", "", was=HOSTS).values == {
        "hosts": ["b.example"]
    }


def test_a_reset_goes_before_what_the_field_holds() -> None:
    assert _edits("hours", "2", was="8", reset=True) == Edits(resets=("hours",))


def test_a_setting_the_page_does_not_offer_is_handed_on() -> None:
    """The domain refuses it, also where the form shows no change."""
    assert _edits("storage", "memory", was="memory").values == {"storage": "memory"}


def test_a_list_the_page_did_not_send_is_refused() -> None:
    with pytest.raises(BadRequestError, match="no list it showed"):
        _edits("hosts", "a.example", was="[")
