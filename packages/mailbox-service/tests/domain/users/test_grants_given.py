"""What a grant given now may hold: no empty list of recipients, no folder
with a control character. One stored so stays until it is changed. And
the marks a name may not hold, which nobody sees."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, Role
from benethos_mailbox_service.errors import BadRequestError

from ...conftest import ADMIN

NOBODY = Grant(accounts=["*"], allow=["send"], recipients=[])
READS = Grant(accounts=["*"], allow=["mail.read"])


def test_a_grant_that_sends_to_nobody_is_not_given(services: Services) -> None:
    user = services.users.create_user(ADMIN, "bot", [], [])
    with pytest.raises(BadRequestError, match="sends to nobody"):
        services.users.create_user(ADMIN, "other", [], [NOBODY])
    with pytest.raises(BadRequestError, match="sends to nobody"):
        services.users.update_user(ADMIN, user.id, grants=[NOBODY])
    with pytest.raises(BadRequestError, match="sends to nobody"):
        services.roles.create_role(ADMIN, "sender", [NOBODY])


def test_a_stored_one_stays_beside_a_change(services: Services) -> None:
    user = services.users.create_user(ADMIN, "bot", [], [READS])
    users, roles = services.repositories.users, services.repositories.roles
    users.save(user.model_copy(update={"grants": [NOBODY]}))
    changed = services.users.update_user(ADMIN, user.id, grants=[NOBODY, READS])
    assert changed.grants == [NOBODY, READS]
    roles.save(Role(id="sender", grants=[NOBODY]))
    assert services.roles.replace_role(ADMIN, "sender", [NOBODY, READS]).grants
    other = NOBODY.model_copy(update={"max_sends_per_day": 3})
    with pytest.raises(BadRequestError, match="sends to nobody"):
        services.roles.replace_role(ADMIN, "sender", [other])


def test_a_folder_with_a_control_character_is_refused(services: Services) -> None:
    grant = Grant(accounts=["*"], allow=["mail.read"], folders=["in\nbox"])
    with pytest.raises(BadRequestError, match="a folder of a grant"):
        services.users.create_user(ADMIN, "bot", [], [grant])


def test_a_folder_is_named_as_its_server_names_it(services: Services) -> None:
    """A soft hyphen or a mark of direction may stand in it."""
    folders = ["Ent\u00adwürfe", "\u05d3\u05d5\u05d0\u05e8\u200f"]
    grant = Grant(accounts=["*"], allow=["mail.read"], folders=folders)
    made = services.users.create_user(ADMIN, "bot", [], [grant])
    assert made.grants[0].folders == folders


def test_the_lists_of_a_grant_have_a_length() -> None:
    for lists in (
        {"accounts": ["acc"] * 1001, "allow": []},
        {"accounts": ["a" * 201], "allow": []},
        {"accounts": [], "allow": ["send"] * 201},
    ):
        with pytest.raises(ValidationError):
            Grant.model_validate(lists)


# Marks of direction, and characters nobody sees.
MARKS = ["\u202e", "\u2066", "\u200f"]
UNSEEN = ["\u200b", "\u2060", "\ufeff", "\u00ad", "\u2061", "\U000e0061"]


@pytest.mark.parametrize("mark", MARKS + UNSEEN)
def test_a_name_and_a_description_hold_no_invisible_mark(
    services: Services, mark: str
) -> None:
    with pytest.raises(BadRequestError, match="invisible mark"):
        services.users.create_user(ADMIN, f"ad{mark}min", [], [])
    with pytest.raises(BadRequestError, match="invisible mark"):
        services.users.create_user(ADMIN, "bot", [], [], description=f"a{mark}b")


def test_the_joiners_of_an_emoji_stay(services: Services) -> None:
    family = "\U0001f468\u200d\U0001f469\u200d\U0001f467"
    user = services.users.create_user(ADMIN, family, [], [], description=family)
    assert (user.name, user.description) == (family, family)


def test_what_an_earlier_rule_took_stays_and_works(services: Services) -> None:
    """A role stored with a soft hyphen and a folder with a control
    character: the user that holds them can still be changed, and none is
    given anew."""
    hidden = "re\u00adader"
    services.repositories.roles.save(Role(id=hidden))
    stored = Grant(accounts=["*"], allow=["mail.read"], folders=["in\x07box"])
    user = services.users.create_user(ADMIN, "bot", [], [])
    kept = user.model_copy(update={"roles": [hidden], "grants": [stored]})
    services.repositories.users.save(kept)
    changed = services.users.update_user(
        ADMIN, user.id, name="robot", roles=[hidden], grants=[stored]
    )
    assert (changed.name, changed.roles, changed.grants) == (
        "robot",
        [hidden],
        [stored],
    )
    with pytest.raises(BadRequestError, match="folder of a grant"):
        services.users.create_user(ADMIN, "other", [], [stored])
