"""The mailbox the tests of the chain and its stages start from."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from ...agents_fake import wire_message
from ...agents_helpers import Wired, wired


@pytest.fixture
async def hosting_world(tmp_path: Path) -> AsyncIterator[Wired]:
    """One mail of a hosting company in the inbox, no event of it."""
    async with wired(tmp_path) as found:
        found.service.add(
            wire_message("hosting", sender="billing@hosting.example"), change=None
        )
        yield found
