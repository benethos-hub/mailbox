"""Fixtures the tests of the runtime share."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from ..agents_fake import FOLDERS, wire_message
from ..agents_helpers import Wired, wired
from .accounts_helpers import OTHER
from .handovers_helpers import SIGN
from .loop_helpers import MATCH


@pytest.fixture
async def actions_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with wired(tmp_path) as found:
        found.service.add(wire_message("m1", keywords=["$seen"]))
        yield found


@pytest.fixture
async def handing_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with wired(tmp_path) as found:
        found.service.add(wire_message("m1", keywords=["$seen", SIGN]))
        yield found


@pytest.fixture
def two(world: Wired) -> Wired:
    """Two accounts granted, and a gateway that finds every mail matching."""
    world.service.folders[OTHER] = [dict(f) for f in FOLDERS]
    world.fake_gateway.by_text = lambda text: MATCH
    return world
