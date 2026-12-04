"""What a caller sends: an address holds no control character, on either
side of its @, and may hold letters beyond ASCII."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from benethos_mailbox_service.data.models import Recipient

# Control characters of both blocks, the separators U+001C to U+001F among
# them, which the regex engine does not count as white space.
CONTROLS = [0x00, 0x1C, 0x1D, 0x1E, 0x1F, 0x7F, 0x85, 0x9F]


@pytest.mark.parametrize("code", CONTROLS, ids=hex)
def test_an_address_with_a_control_character_is_refused(code: int) -> None:
    character = chr(code)
    for email in (f"a{character}b@example.org", f"ab@exa{character}mple.org"):
        with pytest.raises(ValidationError):
            Recipient(email=email)


def test_an_address_beyond_ascii_is_taken() -> None:
    assert Recipient(email="jörg@bücher.example").email == "jörg@bücher.example"
