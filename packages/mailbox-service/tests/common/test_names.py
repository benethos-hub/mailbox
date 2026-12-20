"""An app's name is text of a stranger: shown without control
characters and cut."""

from __future__ import annotations

from benethos_mailbox_service.common.names import MAX_APP_NAME, app_name


def test_an_apps_name_is_text_of_a_stranger() -> None:
    assert app_name("Claude\x00\n\u202e", "app-1") == "Claude"
    assert app_name("\x07 ", "app-1") == "app-1"
    long = app_name("A" * 200, "app-1")
    assert len(long) == MAX_APP_NAME and long.endswith("…")
