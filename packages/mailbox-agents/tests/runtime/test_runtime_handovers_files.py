"""The files of a mail that is handed on: a stranger chooses how many
there are and what they are called."""

from __future__ import annotations

from benethos_mailbox_agents.runtime import handovers
from benethos_mailbox_agents.runtime.actions import Outcome

from ..agents_fake import wire_message
from ..agents_helpers import Wired
from .handovers_helpers import SIGN, Caller, executor, hand


async def test_the_first_files_go_along_and_the_rest_is_named(
    handing_world: Wired,
) -> None:
    """A stranger chooses how many files a mail has, and their names."""
    files = [{"filename": "n" * 500, "content_type": "text/plain"}] * 45
    handing_world.service.add(wire_message("m1", keywords=[SIGN], attachments=files))
    caller = Caller()

    reading = hand(target="reader", results=(), include=("attachments",))
    assert await executor(handing_world, caller)([reading]) == [Outcome.DONE]

    [(_, _, parts)] = caller.calls
    links = [part for part in parts if "url" in part]
    assert len(links) == len(handing_world.service.shared) == handovers.MAX_FILES == 20
    assert {part["filename"] for part in links} == {"n" * handovers.MAX_FILE_NAME}
    assert parts[-1] == {
        "text": "The mail has 45 attachments, the first 20 go along, 25 do not.",
        "mediaType": "text/plain",
    }
