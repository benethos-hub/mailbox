"""The live check of the cockpit held to the page it reads: it signs in
through the form of the sign-in page as the cockpit renders it, the
nonce read by the helper every live check shares."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ..agents_helpers import ROOT, live_script
from .cockpit_helpers import SECRET


def test_the_live_check_signs_in_through_the_page_the_cockpit_renders(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # live/common, as the development environment installs it, also where
    # the dev group is not installed.
    monkeypatch.syspath_prepend(str(ROOT / "live"))
    with live_script("cockpit") as cockpit:
        answer = cockpit._signed_in(client, SECRET)
    # Signed in, the cockpit sends the browser to its first page.
    assert answer.status_code == 303
    assert answer.headers["location"] == "/"


def test_the_live_check_of_summarizing_signs_in_the_same_way(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "live"))
    with live_script("summarizing") as summarizing:
        monkeypatch.setattr(summarizing, "SECRET", SECRET)
        summarizing._signed_in(client)
    assert client.get("/").status_code == 200
