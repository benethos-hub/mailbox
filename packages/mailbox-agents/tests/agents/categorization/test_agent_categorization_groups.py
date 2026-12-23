"""The list of categorization: format, loading, validation, matching."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_agents.agents.categorization.dimensions import Dimension
from benethos_mailbox_agents.agents.categorization.groups import (
    MAX_ADDRESS,
    Groups,
    Kind,
)
from benethos_mailbox_agents.agents.categorization.lists import (
    list_digest,
    load_chain,
    read_chain,
)
from benethos_mailbox_agents.errors import ConfigError

from .categorization_helpers import dimension, refused

# The groups of the fixture listed.
ENTRIES = [
    {
        "name": "Bank",
        "keyword": "agent-providers-bank",
        "senders": ["service@bank-two.example", "*@bank-one.example"],
        "hold": True,
    },
    {
        "name": "CloudHost",
        "keyword": "agent-providers-cloudhost",
        "senders": ["*@cloudhost.example", "mailbox*@telco.example"],
    },
    {
        "name": "Shop",
        "keyword": "agent-shop",
        "senders": ["*@*.shop.example", "Orders@Shop.Example"],
    },
]


@pytest.fixture
def listed() -> Dimension:
    return dimension(*ENTRIES)


@pytest.mark.parametrize(
    ("address", "group", "kind"),
    [
        ("service@bank-two.example", "Bank", Kind.ADDRESS),
        ("anyone@bank-one.example", "Bank", Kind.PATTERN),
        ("mailbox7@telco.example", "CloudHost", Kind.PATTERN),
        ("billing@cloudhost.example", "CloudHost", Kind.PATTERN),
        ("news@eu.shop.example", "Shop", Kind.SUBDOMAINS),
        ("news@a.b.shop.example", "Shop", Kind.SUBDOMAINS),
        ("ORDERS@shop.example", "Shop", Kind.ADDRESS),
    ],
)
def test_a_sender_finds_its_group(
    listed: Dimension, address: str, group: str, kind: Kind
) -> None:
    found = listed.match(address)

    assert found is not None and found.group is not None
    assert (found.group.name, found.kind) == (group, kind)


@pytest.mark.parametrize(
    "address",
    [
        "billing@eu.cloudhost.example",  # a pattern covers one domain
        "news@shop.example",  # a pattern for subdomains not the domain
        "info@telco.example",
        "someone@elsewhere.example",
        "",
        None,
    ],
)
def test_a_sender_in_no_group(listed: Dimension, address: str | None) -> None:
    assert listed.match(address) is None


def test_an_address_wins_over_a_pattern() -> None:
    found = dimension(
        {"name": "A", "keyword": "agent-a", "senders": ["*@telco.example"]},
        {"name": "B", "keyword": "agent-b", "senders": ["billing@telco.example"]},
    ).match("billing@telco.example")

    assert found is not None and found.group is not None
    assert found.group.name == "B"


def test_a_pattern_wins_over_one_for_subdomains() -> None:
    found = dimension(
        {"name": "A", "keyword": "agent-a", "senders": ["*@*.shop.example"]},
        {"name": "B", "keyword": "agent-b", "senders": ["*@eu.shop.example"]},
    ).match("news@eu.shop.example")

    assert found is not None and found.group is not None
    assert found.group.name == "B"


def test_two_groups_alike_leave_the_sender_to_none() -> None:
    found = dimension(
        {"name": "A", "keyword": "agent-a", "senders": ["*@telco.example"]},
        {"name": "B", "keyword": "agent-b", "senders": ["bill*@telco.example"]},
    ).match("billing@telco.example")

    assert found is not None
    assert found.group is None
    assert [g.name for g in found.groups] == ["A", "B"]


def test_the_keywords_a_list_of_groups_sets() -> None:
    chain = read_chain({"groups": ENTRIES}).chain

    assert chain.keywords() == {
        "agent-providers-bank",
        "agent-providers-cloudhost",
        "agent-shop",
    }
    [category] = [c for c in chain.dimensions[0].categories if c.name == "Shop"]
    assert [(s.action, s.params) for s in category.then] == [
        ("keyword", {"target": "agent-shop"})
    ]


def test_a_list_of_groups_asks_for_the_agents_own_keyword_with_mark_done() -> None:
    plain = read_chain({"groups": ENTRIES})
    marked = read_chain({"groups": ENTRIES, "mark_done": True})

    assert (plain.chain.mark_done, marked.chain.mark_done) == (False, True)
    # A list without mark_done keeps the version it had.
    assert plain.version == read_chain({"groups": ENTRIES, "mark_done": False}).version
    assert marked.version != plain.version


def test_a_group_is_marked_unless_it_is_held(listed: Dimension) -> None:
    assert [c.hold for c in listed.categories] == [True, False, False]


@pytest.mark.parametrize(
    ("entries", "says"),
    [
        ([{"name": "", "keyword": "agent-a", "senders": ["a@b.example"]}], "name"),
        ([{"name": " A", "keyword": "agent-a", "senders": ["a@b.example"]}], "space"),
        (
            [
                {"name": "A", "keyword": "agent-a", "senders": ["a@b.example"]},
                {"name": "a", "keyword": "agent-b", "senders": ["c@b.example"]},
            ],
            "share the name",
        ),
        (
            [
                {"name": "A", "keyword": "agent-same", "senders": ["a@b.example"]},
                {"name": "B", "keyword": "agent-same", "senders": ["c@b.example"]},
            ],
            "share a keyword",
        ),
        (
            [{"name": "A", "keyword": "Agent-A", "senders": ["a@b.example"]}],
            "a keyword is agent- and lower case",
        ),
        (
            [{"name": "A", "keyword": "partner-a", "senders": ["a@b.example"]}],
            "a keyword is agent- and lower case",
        ),
        (
            [{"name": "A", "keyword": "agent-a b", "senders": ["a@b.example"]}],
            "a keyword is agent- and lower case",
        ),
        (
            [{"name": "A", "folder": "Providers/A", "senders": ["a@b.example"]}],
            "'A': a group names a keyword, not a folder: categorization moves no mail",
        ),
        (
            [
                {
                    "name": "A",
                    "keyword": "agent-a",
                    "senders": ["a@b.example"],
                    "topic": "mail of A",
                    "by_topic": "act",
                }
            ],
            "'A': by_topic is gone: categorization moves no mail",
        ),
        ([{"name": "A", "keyword": "agent-a", "senders": []}], "senders"),
        (
            [
                {"name": "A", "keyword": "agent-a", "senders": ["a@b.example"]},
                {"name": "B", "keyword": "agent-b", "senders": ["A@b.example"]},
            ],
            "named by",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["b.example"]}],
            "is a domain",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["@b.example"]}],
            "is a domain",
        ),
        (
            [{"name": "None", "keyword": "agent-a", "senders": ["a@b.example"]}],
            "the label of a message in no group",
        ),
        (
            [{"name": "none", "keyword": "agent-a", "senders": ["a@b.example"]}],
            "the label of a message in no group",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["*@.shop.example"]}],
            "group 'A', sender 1 is no address",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["*@shop..example"]}],
            "group 'A', sender 1 is no address",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["a@b.c."]}],
            "group 'A', sender 1 is no address",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["*@b.c."]}],
            "group 'A', sender 1 is no address",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["*@*.shop..example"]}],
            "group 'A', sender 1 is no address",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["*@*.example"]}],
            "too broad",
        ),
        (
            [{"name": "A", "keyword": "agent-a", "senders": ["*@b*.example"]}],
            "no address",
        ),
        ([{"name": "A", "keyword": "agent-a", "senders": ["nobody"]}], "no address"),
        (
            [
                {
                    "name": "A",
                    "keyword": "agent-a",
                    "senders": ["a@b.example"],
                    "hold": "yes",
                }
            ],
            "hold",
        ),
        (
            [
                {
                    "name": "A",
                    "keyword": "agent-a",
                    "senders": ["a@b.example"],
                    "color": 1,
                }
            ],
            "color",
        ),
    ],
)
def test_a_wrong_list_says_what_is_wrong(
    tmp_path: Path, entries: list[dict[str, Any]], says: str
) -> None:
    refused(tmp_path, entries, says)


def test_a_wrong_sender_is_named_by_its_group_and_place(tmp_path: Path) -> None:
    path = tmp_path / "categorization.json"
    entries = [
        {"name": "A", "keyword": "agent-a", "senders": ["a@b.example"]},
        {"name": "B", "keyword": "agent-b", "senders": ["c@b.example", "b.example"]},
    ]
    path.write_text(json.dumps({"groups": entries}), encoding="utf-8")

    with pytest.raises(ConfigError) as raised:
        load_chain(path)

    assert "group 'B', sender 2 is a domain" in raised.value.message


def test_a_doubled_sender_is_named_by_its_place_not_its_address(
    tmp_path: Path,
) -> None:
    path = tmp_path / "categorization.json"
    entries = [
        {"name": "A", "keyword": "agent-a", "senders": ["erika@tax-office.example"]},
        {
            "name": "B",
            "keyword": "agent-b",
            "senders": ["c@b.example", "Erika@tax-office.example"],
        },
    ]
    path.write_text(json.dumps({"groups": entries}), encoding="utf-8")

    with pytest.raises(ConfigError) as raised:
        load_chain(path)

    assert "group 'B', sender 2 is named by group 'A'" in raised.value.message
    assert "@" not in raised.value.message


def test_a_list_is_read_from_its_file(tmp_path: Path) -> None:
    path = tmp_path / "categorization.json"
    entry = {"name": "Bank", "keyword": "agent-bank", "senders": ["*@bank-one.example"]}
    path.write_text(json.dumps({"groups": [entry]}), encoding="utf-8")

    assert [c.name for c in load_chain(path).chain.dimensions[0].categories] == ["Bank"]


def test_a_list_that_is_no_json_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "categorization.json"
    path.write_text("{groups: [", encoding="utf-8")

    with pytest.raises(ConfigError, match="categorization.json"):
        load_chain(path)


def test_two_groups_with_one_keyword_are_named_and_the_keyword_is_not(
    tmp_path: Path,
) -> None:
    entries = [
        {"name": name, "keyword": "agent-bank", "senders": [f"*@{name}.example"]}
        for name in ("one", "two")
    ]

    path = tmp_path / "categorization.json"
    path.write_text(json.dumps({"groups": entries}), encoding="utf-8")

    with pytest.raises(ConfigError, match="'one' and 'two' share a keyword") as raised:
        load_chain(path)

    assert "agent-bank" not in raised.value.message


def test_a_list_of_another_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "categorization.yaml"
    path.write_text("groups: []", encoding="utf-8")

    with pytest.raises(ConfigError, match="no .json file"):
        load_chain(path)


def test_a_list_that_cannot_be_read_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot be read"):
        load_chain(tmp_path / "missing.json")


def test_a_list_with_the_mark_of_utf8_is_read(tmp_path: Path) -> None:
    path = tmp_path / "categorization.json"
    entry = {"name": "Bank", "keyword": "agent-bank", "senders": ["*@bank-one.example"]}
    path.write_text(json.dumps({"groups": [entry]}), encoding="utf-8-sig")

    assert [c.name for c in load_chain(path).chain.dimensions[0].categories] == ["Bank"]


def test_a_list_in_another_encoding_than_utf8_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "categorization.json"
    entry = {
        "name": "Bäckerei",
        "keyword": "agent-baeckerei",
        "senders": ["*@b.example"],
    }
    path.write_text(json.dumps({"groups": [entry]}, ensure_ascii=False), "cp1252")

    with pytest.raises(ConfigError) as raised:
        load_chain(path)

    assert raised.value.message == (
        "the categorization list categorization.json cannot be read "
        "(UnicodeDecodeError)"
    )


def test_an_address_longer_than_any_mail_allows_matches_nothing() -> None:
    listed = dimension(
        {"name": "A", "keyword": "agent-a", "senders": ["*a*a*a*b@shop.example"]},
    )
    address = "a" * 100_000 + "@shop.example"

    started = time.monotonic()
    assert listed.match(address) is None
    assert time.monotonic() - started < 0.5
    assert listed.match("a" * (MAX_ADDRESS - 20) + "b@shop.example") is not None


def test_a_pattern_of_many_stars_is_matched_in_linear_time() -> None:
    listed = dimension(
        {"name": "A", "keyword": "agent-a", "senders": ["x*x*x*x*x*x*y@shop.example"]},
    )
    address = "x" * (MAX_ADDRESS - len("@shop.example")) + "@shop.example"

    started = time.monotonic()
    assert listed.match(address) is None
    assert time.monotonic() - started < 0.1


def _by_regex(local: str, found: str) -> bool:
    """The match of a pattern as a regular expression, as it was before
    patterns were matched in linear time."""
    pattern = "^" + ".*".join(re.escape(p) for p in local.split("*")) + "$"
    return re.match(pattern, found) is not None


@pytest.mark.parametrize(
    ("local", "found"),
    [
        ("info*", "info"),
        ("info*", "info-desk"),
        ("info*", "inf"),
        ("*desk", "desk"),
        ("*desk", "help-desk"),
        ("*desk", "desks"),
        ("a*b", "ab"),
        ("a*b", "a"),
        ("a*b", "b"),
        ("ab*ba", "aba"),
        ("ab*ba", "abba"),
        ("a*b*c", "abc"),
        ("a*b*c", "acbc"),
        ("a*b*c", "acb"),
        ("a*bc*bc*d", "abcbcd"),
        ("a*bc*bc*d", "abcd"),
        ("*", ""),
        ("*", "any"),
        ("**", "x"),
        ("a**b", "ab"),
        ("*.*", "first.last"),
        ("*.*", "firstlast"),
        ("x*x*x*y", "xxxy"),
        ("x*x*x*y", "xxy"),
    ],
)
def test_a_pattern_matches_as_its_regular_expression_did(
    local: str, found: str
) -> None:
    listed = dimension(
        {"name": "A", "keyword": "agent-a", "senders": [f"{local}@shop.example"]}
    )

    matched = listed.match(f"{found}@shop.example") is not None

    assert matched is _by_regex(local, found)


def test_the_version_of_a_list_stays_the_same_value() -> None:
    """A new version would take every message of the list up again."""
    listed = Groups.model_validate(
        {
            "groups": [
                {
                    "name": "Hosting",
                    "keyword": "agent-hosting",
                    "senders": ["*@hosting.example"],
                }
            ]
        }
    )
    assert list_digest(listed) == "list-3a4be929d50e"
