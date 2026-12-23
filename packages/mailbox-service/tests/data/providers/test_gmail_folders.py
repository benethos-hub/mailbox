"""The folders of the ``gmail`` adapter: labels, one inside another by its
name."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from benethos_mailbox_service.errors import BadRequestError, NotFoundError

from ...gmail_fake import FakeGmail
from .gmail_adapter import adapter


async def test_a_folder_in_a_folder(gmail: FakeGmail) -> None:
    provider = adapter(gmail)
    work = await provider.create_folder("Work", None)
    year = await provider.create_folder("2026", work.id)
    assert year.parent_id == work.id
    assert gmail.labels[year.id]["name"] == "Work/2026"
    with pytest.raises(BadRequestError):
        await provider.create_folder("a/b", None)
    with pytest.raises(BadRequestError):
        await provider.create_folder("x", "INBOX")


async def test_a_rename_takes_the_folders_inside_along(gmail: FakeGmail) -> None:
    work = gmail.new_label("Work")
    year = gmail.new_label("Work/2026")
    other = gmail.new_label("Workshop")
    provider = adapter(gmail)
    renamed = await provider.update_folder(work, "Job", None)
    assert renamed.name == "Job"
    assert gmail.labels[year]["name"] == "Job/2026"
    assert len([r for r in gmail.requests if r.method == "PATCH"]) == 2
    assert gmail.labels[other]["name"] == "Workshop"
    with pytest.raises(BadRequestError):
        await provider.update_folder(work, "Job", year)
    with pytest.raises(BadRequestError):
        await provider.update_folder("INBOX", "In", None)
    await provider.delete_folder(year)
    assert year not in gmail.labels
    with pytest.raises(NotFoundError):
        await provider.delete_folder(year)


async def test_a_rename_that_fails_half_way_is_finished_by_the_same_again(
    gmail: FakeGmail, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = gmail.new_label("Work")
    inside = [gmail.new_label(f"Work/{year}") for year in (2025, 2026)]
    provider = adapter(gmail)
    names = lambda: [gmail.labels[x]["name"] for x in (work, *inside)]  # noqa: E731
    asked = []
    real = gmail._rename_label

    def refuses_the_second(label_id: str, body: Any) -> httpx.Response:
        asked.append(label_id)
        if len(asked) == 2:
            return httpx.Response(400, json={"error": {"message": "no"}})
        return real(label_id, body)

    monkeypatch.setattr(gmail, "_rename_label", refuses_the_second)
    await provider.list_folders()
    with pytest.raises(BadRequestError, match="1 of the 2 folders inside have moved"):
        await provider.update_folder(work, "Job", None)
    assert names() == ["Work", "Job/2025", "Work/2026"]
    # What is listed is what the server has now, not what was read before.
    assert "2025" in {f.name for f in await provider.list_folders()}
    await provider.update_folder(work, "Job", None)
    assert names() == ["Job", "Job/2025", "Job/2026"]
    # Each label once: the second change had two left.
    assert len(asked) == 4
