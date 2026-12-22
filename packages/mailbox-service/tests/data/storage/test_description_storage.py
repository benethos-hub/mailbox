"""A user's description: kept with the user on every store, none while
not set, and taken away again."""

from __future__ import annotations

from benethos_mailbox_service.data.models import User
from benethos_mailbox_service.data.storage import Repositories


def test_a_user_has_no_description_at_first(repositories: Repositories) -> None:
    repositories.users.save(User(id="usr_a", name="a"))
    assert repositories.users.get("usr_a").description is None


def test_a_description_is_kept_changed_and_taken_away(
    repositories: Repositories,
) -> None:
    users = repositories.users
    users.save(User(id="usr_a", name="a", description="The night shift's reader"))
    users.save(User(id="usr_b", name="b"))
    assert users.get("usr_a").description == "The night shift's reader"
    assert users.get("usr_b").description is None
    users.save(users.get("usr_a").model_copy(update={"description": "Billing"}))
    assert users.get("usr_a").description == "Billing"
    users.save(users.get("usr_a").model_copy(update={"description": None}))
    assert users.get("usr_a").description is None
    assert [user.description for user in users.list()] == [None, None]
