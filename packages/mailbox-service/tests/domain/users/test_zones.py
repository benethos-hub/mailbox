"""The time zone a user chose for the UI: each sets their own, a name
the zone data does not know is refused, an empty one clears it, and
whoever may read a user reads its zone."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.errors import BadRequestError, ForbiddenError

from ...conftest import ADMIN


@pytest.fixture
def anna(services: Services) -> Access:
    for user_id in ("usr_anna", "usr_ben"):
        services.repositories.users.save(User(id=user_id, name=user_id))
    return Access("usr_anna", "Anna", [])


def test_a_user_sets_and_reads_their_zone(services: Services, anna: Access) -> None:
    assert services.zones.zone_of(anna) is None
    assert services.zones.set_zone(anna, "Europe/Berlin") == "Europe/Berlin"
    assert services.zones.zone_of(anna) == "Europe/Berlin"
    assert services.zones.zone_of(Access("usr_ben", "Ben", [])) is None


def test_an_empty_name_clears_the_zone(services: Services, anna: Access) -> None:
    services.zones.set_zone(anna, "Asia/Tokyo")
    assert services.zones.set_zone(anna, "") is None
    assert services.zones.zone_of(anna) is None


@pytest.mark.parametrize("name", ["Mars/Olympus", "../etc", "Europe/Berlin\n"])
def test_an_unknown_zone_is_refused(
    services: Services, anna: Access, name: str
) -> None:
    services.zones.set_zone(anna, "Asia/Tokyo")
    with pytest.raises(BadRequestError):
        services.zones.set_zone(anna, name)
    assert services.zones.zone_of(anna) == "Asia/Tokyo"


def test_whoever_may_read_a_user_reads_its_zone(
    services: Services, anna: Access
) -> None:
    services.zones.set_zone(anna, "Asia/Tokyo")
    assert services.zones.zone_of_user(ADMIN, "usr_anna") == "Asia/Tokyo"
    with pytest.raises(ForbiddenError):
        services.zones.zone_of_user(Access("usr_ben", "Ben", []), "usr_anna")
