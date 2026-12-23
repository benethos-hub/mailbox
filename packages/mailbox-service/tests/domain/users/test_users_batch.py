"""A batch of the users list: one change to several users, all or none."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import ActivityFilter, Role
from benethos_mailbox_service.domain.activity import Actor
from benethos_mailbox_service.domain.activity import users as said
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.domain.users import Refused
from benethos_mailbox_service.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
)

from ...conftest import ADMIN


def test_a_batch_changes_every_user_or_none_and_names_the_refused(
    services: Services,
) -> None:
    one = services.users.create_user(ADMIN, "one", [], [])
    narrow = Access("usr_n", "narrow", [], service=["users.manage"])
    wide = services.users.create_user(ADMIN, "wide", [], [], service=["admin"])
    done = services.users.change_users(narrow, [one.id, wide.id], "disable")
    assert done.changed == []
    [refused] = done.refused
    assert refused.name == "wide" and "lacks" in refused.reason
    assert not services.users.get_user(ADMIN, one.id).disabled
    alone = services.users.change_users(narrow, [one.id], "disable")
    assert [u.name for u in alone.changed] == ["one"]
    with pytest.raises(BadRequestError):
        services.users.change_users(ADMIN, [one.id], "promote")
    with pytest.raises(BadRequestError):
        services.users.change_users(ADMIN, [one.id], "give_role")
    unknown = services.users.change_users(ADMIN, [one.id], "give_role", "nobody")
    assert unknown.refused == [Refused("one", "unknown role: nobody")]


def test_each_user_a_batch_refused_is_audited(services: Services) -> None:
    one = services.users.create_user(ADMIN, "one", [], [])
    narrow = Access("usr_n", "narrow", [], service=["users.manage"])
    wide = services.users.create_user(ADMIN, "wide", [], [], service=["admin"])
    done = services.users.change_users(narrow, [one.id, wide.id], "disable")
    [lacks] = [refused.reason for refused in done.refused]
    services.users.change_users(ADMIN, [one.id], "give_role", "nobody")
    matching = ActivityFilter(activity="users.change_refused")
    records = services.audit.list_activity(ADMIN, limit=10, matching=matching)
    said = {r.record: (r.outcome, r.detail) for r in records.items}
    assert said == {
        wide.id: (
            "refused",
            f"could not disable user wide ({wide.id}) in a batch: {lacks}",
        ),
        one.id: (
            "refused",
            f"could not give role nobody to user one ({one.id}) in a batch: "
            "unknown role: nobody",
        ),
    }


def test_a_batch_counts_only_the_users_it_changed(services: Services) -> None:
    one = services.users.create_user(ADMIN, "one", [], [])
    two = services.users.create_user(ADMIN, "two", [], [])
    services.users.update_user(ADMIN, two.id, disabled=True)
    services.roles.create_role(ADMIN, "helper", [])
    disabled = services.users.change_users(ADMIN, [one.id, two.id], "disable")
    assert [u.name for u in disabled.changed] == ["one"]
    taken = services.users.change_users(ADMIN, [one.id, two.id], "take_role", "helper")
    assert taken.changed == [] and taken.refused == []


def test_a_batch_finds_a_role_stored_decomposed(services: Services) -> None:
    """A role keeps the id it was stored with, and a new one is composed."""
    stored = "Rene\u0301"
    services.repositories.roles.save(Role(id=stored, grants=[]))
    one = services.users.create_user(ADMIN, "one", [], [])
    given = services.users.change_users(ADMIN, [one.id], "give_role", stored)
    assert given.refused == []
    assert services.users.get_user(ADMIN, one.id).roles == [stored]
    taken = services.users.change_users(ADMIN, [one.id], "take_role", stored)
    assert [u.roles for u in taken.changed] == [[]]


def test_a_batch_leaves_an_administrator_counting_every_user() -> None:
    """Each of two administrators could be disabled alone, not both."""
    services = build_services(Settings(storage="memory"))
    first = services.users.create_user(
        ADMIN, "first", [], [], service=["admin"], ui_sign_in=True
    )
    second = services.users.create_user(
        ADMIN, "second", [], [], service=["admin"], ui_sign_in=True
    )
    with pytest.raises(ConflictError, match="no enabled administrator"):
        services.users.change_users(ADMIN, [first.id, second.id], "disable")
    assert not services.users.get_user(ADMIN, first.id).disabled
    assert not services.users.get_user(ADMIN, second.id).disabled


def _refusals(services: Services) -> int:
    matching = ActivityFilter(activity="users.change_refused")
    return len(services.audit.list_activity(ADMIN, limit=50, matching=matching).items)


def test_an_id_that_is_no_user_stops_the_batch_and_is_not_recorded(
    services: Services,
) -> None:
    """Such as a user deleted since the list was shown."""
    one = services.users.create_user(ADMIN, "one", [], [])
    batch = [one.id, "usr_gone", "an administrator deleted every account"]
    done = services.users.change_users(ADMIN, batch, "disable")
    assert (done.changed, done.refused, done.gone) == ([], [], 2)
    assert not services.users.get_user(ADMIN, one.id).disabled
    assert _refusals(services) == 0


def test_a_caller_without_the_right_leaves_no_record_per_id(
    services: Services,
) -> None:
    one = services.users.create_user(ADMIN, "one", [], [])
    nobody = Access("usr_n", "nobody", [], service=["users.read"])
    with pytest.raises(ForbiddenError, match="update_user"):
        services.users.change_users(nobody, [one.id, "made up"], "disable")
    assert _refusals(services) == 0


def test_a_batch_has_a_length(services: Services) -> None:
    ids = [f"usr_{n}" for n in range(101)]
    with pytest.raises(BadRequestError, match="100 users at most"):
        services.users.change_users(ADMIN, ids, "disable")
    # An id given twice counts once.
    assert services.users.change_users(ADMIN, ids[:100] * 2, "disable").gone == 100
    with pytest.raises(BadRequestError, match="200 characters"):
        services.users.change_users(ADMIN, ids[:1], "give_role", "r" * 201)


def test_a_record_holds_a_part_of_a_long_text(services: Services) -> None:
    long = "x" * 1_000_000
    services.activity.record(
        said.UserChangeRefused(
            by=Actor.of(ADMIN),
            user_id=long,
            user_name=long,
            action="disable",
            reason="no reason",
        )
    )
    [record] = services.audit.list_activity(ADMIN, limit=1).items
    assert record.record is not None and record.detail is not None
    assert len(record.record) < 250 and len(record.detail) < 8100
    assert record.detail.startswith("could not disable user xxx")
    assert record.detail.endswith("no reason") and "characters …" in record.detail
