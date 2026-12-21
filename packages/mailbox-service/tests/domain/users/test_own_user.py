"""Every signed-in user reads itself and what it may do, without
users.read, as /v1/me tells it. Another user stays behind the right."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, User
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.errors import ForbiddenError

from ...conftest import ADMIN


def test_a_user_reads_itself_and_its_rights_without_the_right(
    services: Services,
) -> None:
    grant = Grant(accounts=["*"], allow=["mail.read"])
    services.repositories.users.save(User(id="usr_anna", name="anna", grants=[grant]))
    anna = Access("usr_anna", "anna", [grant])
    assert services.users.own_user(anna).name == "anna"
    assert services.users.own_rights(anna) == services.users.rights_of(
        ADMIN, "usr_anna"
    )
    with pytest.raises(ForbiddenError):
        services.users.get_user(anna, "usr_anna")
    with pytest.raises(ForbiddenError):
        services.users.rights_of(anna, "usr_anna")
