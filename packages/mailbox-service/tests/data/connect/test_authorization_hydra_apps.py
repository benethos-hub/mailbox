"""The registered apps at Hydra, its admin API mocked: read page by page,
each with its date, and removed one by one. One already gone is no
error, and an app id is sent as one piece of the path."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from benethos_mailbox_service.data.connect import KeepsApps, hydra
from benethos_mailbox_service.data.connect.hydra import APP_PAGE_SIZE, MOST_APP_PAGES
from benethos_mailbox_service.errors import ConnectError, ConnectUnavailableError

from .hydra_helpers import ADMIN, query, server_for


def test_hydra_keeps_the_apps() -> None:
    server, _ = server_for(lambda r: httpx.Response(200))
    assert isinstance(server, KeepsApps)


async def test_the_apps_are_read_page_by_page_with_their_dates() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        page = query(request).get("page_token")
        if page is None:
            later = f"<{ADMIN}/admin/clients?page_token=two&page_size=10>"
            return httpx.Response(
                200,
                json=[{"client_id": "app-1", "created_at": "2026-12-18T10:00:00Z"}],
                headers={"link": f'{later}; rel="next"'},
            )
        return httpx.Response(200, json=[{"client_id": "app-2"}])

    server, admin = server_for(answer)
    apps = await server.apps()

    assert [(a.id, a.registered_at) for a in apps] == [
        ("app-1", datetime(2026, 12, 18, 10, tzinfo=UTC)),
        ("app-2", None),
    ]
    assert [r.url.path for r in admin.asked] == ["/admin/clients"] * 2
    assert query(admin.asked[0]) == {"page_size": str(APP_PAGE_SIZE)}
    assert query(admin.asked[1])["page_token"] == "two"


async def test_a_page_of_large_registrations_stays_below_the_bound() -> None:
    """Ten registrations of 64 KB each, the most the door lets in, fit
    in the 1 MiB an answer may have."""
    padding = "x" * 64_000
    many = [{"client_id": f"app-{n}", "client_uri": padding} for n in range(10)]
    server, _ = server_for(lambda r: httpx.Response(200, json=many))

    assert len(await server.apps()) == APP_PAGE_SIZE == 10
    assert APP_PAGE_SIZE * MOST_APP_PAGES >= 100_000


async def test_a_list_of_apps_that_never_ends_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(hydra, "MOST_APP_PAGES", 3)
    link = f'<{ADMIN}/admin/clients?page_token=more>; rel="next"'
    server, admin = server_for(
        lambda r: httpx.Response(200, json=[], headers={"link": link})
    )
    with pytest.raises(ConnectError):
        await server.apps()
    assert len(admin.asked) == 3


async def test_apps_that_are_no_list_are_refused() -> None:
    server, _ = server_for(lambda r: httpx.Response(200, json={"client_id": "x"}))
    with pytest.raises(ConnectError):
        await server.apps()


async def test_an_app_is_removed_by_its_id_as_one_piece_of_the_path() -> None:
    server, admin = server_for(lambda r: httpx.Response(204))
    await server.remove_app("app/1?x")
    assert admin.last.method == "DELETE"
    assert admin.last.url.raw_path == b"/admin/clients/app%2F1%3Fx"


async def test_an_app_already_gone_is_no_error() -> None:
    server, _ = server_for(lambda r: httpx.Response(404))
    await server.remove_app("app-1")


async def test_a_server_away_while_removing_is_unavailable() -> None:
    server, _ = server_for(lambda r: httpx.Response(503))
    with pytest.raises(ConnectUnavailableError):
        await server.remove_app("app-1")
