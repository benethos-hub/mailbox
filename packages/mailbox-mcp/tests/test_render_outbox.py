"""What the model sees of the outbox."""

from __future__ import annotations

from typing import get_args

from benethos_mailbox_mcp.rendering import answers
from benethos_mailbox_mcp.rendering import outbox as render_outbox


def test_the_note_on_the_outbox_explains_every_state() -> None:
    for state in get_args(answers.OutboxJobState):
        assert f" {state} " in render_outbox.OUTBOX_NOTE, state
