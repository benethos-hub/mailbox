"""The failures below every library: whose fault a text beyond ASCII is."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.data.protocols.transport import transport_errors
from benethos_mailbox_service.errors import BadRequestError, ProviderError


def test_what_we_send_and_what_the_server_sent_are_told_apart() -> None:
    with pytest.raises(BadRequestError, match="cannot go to the mail server"):
        with transport_errors():
            "\u00fc".encode("ascii")
    with pytest.raises(ProviderError, match="cannot be read"), transport_errors():
        b"\xfc".decode("ascii")
