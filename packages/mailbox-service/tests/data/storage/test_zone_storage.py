"""The time zone a user chose for the UI: kept with the user, on every
store, and gone with the user."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.data.storage import Repositories, UserRepository
from benethos_mailbox_service.errors import NotFoundError


@pytest.fixture
def users(repositories: Repositories) -> UserRepository:
    for user_id in ("usr_a", "usr_b"):
        repositories.users.save(User(id=user_id, name=user_id))
    return repositories.users


def test_a_user_has_no_zone_at_first(users: UserRepository) -> None:
    assert users.zone_of("usr_a") is None


def test_a_zone_is_kept_and_cleared(users: UserRepository) -> None:
    users.set_zone("usr_a", "Europe/Berlin")
    assert users.zone_of("usr_a") == "Europe/Berlin"
    assert users.zone_of("usr_b") is None
    users.set_zone("usr_a", None)
    assert users.zone_of("usr_a") is None


def test_saving_the_user_again_keeps_the_zone(users: UserRepository) -> None:
    users.set_zone("usr_a", "Asia/Tokyo")
    users.save(users.get("usr_a").model_copy(update={"name": "renamed"}))
    assert users.zone_of("usr_a") == "Asia/Tokyo"


def test_the_zone_goes_with_the_user(users: UserRepository) -> None:
    users.set_zone("usr_a", "Asia/Tokyo")
    users.delete("usr_a")
    users.save(User(id="usr_a", name="usr_a"))
    assert users.zone_of("usr_a") is None


def test_a_zone_for_nobody_is_refused(users: UserRepository) -> None:
    with pytest.raises(NotFoundError):
        users.set_zone("usr_nobody", "Europe/Berlin")
