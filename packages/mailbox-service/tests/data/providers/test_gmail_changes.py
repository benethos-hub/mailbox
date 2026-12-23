"""The ``gmail`` adapter: what changed since a history id, Gmail's errors
on the wire, how an account signs in, and the client in the settings."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from benethos_mailbox_service.assembly.providers import build_oauth
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.mail import ThreadHeaders
from benethos_mailbox_service.data.models import MessageUpdate, ProviderType
from benethos_mailbox_service.data.protocols.http import ApiClient
from benethos_mailbox_service.data.protocols.oauth import (
    App,
    OAuthClient,
    authorize_url,
    new_pkce,
)
from benethos_mailbox_service.data.providers import (
    build_provider,
    sign_in,
)
from benethos_mailbox_service.data.providers.gmail import GmailProvider, reading
from benethos_mailbox_service.data.providers.microsoft import (
    endpoints as microsoft_endpoints,
)
from benethos_mailbox_service.errors import (
    ChangesExpiredError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)

from ...gmail_fake import TOKEN, FakeGmail
from ...oauth_fake import Tokens
from . import gmail_adapter

NOW = datetime(2026, 10, 9, 12, 0, tzinfo=UTC)


# The adapter at a fixed time, its clock standing still.
adapter = partial(gmail_adapter.adapter, clock=lambda: 0.0, now=lambda: NOW)


# --- changes --------------------------------------------------------------------------


async def test_a_first_question_names_every_message(gmail: FakeGmail) -> None:
    inbox = gmail.add_message()
    gmail.add_message(labels=("TRASH",))
    provider = adapter(gmail)
    states = await provider.folder_states()
    assert {"INBOX", "TRASH", "ALL_MAIL", "SENT"} <= set(states)
    assert "UNREAD" not in states
    found = await provider.folder_changes("INBOX", None)
    assert [m.id for m in found.changed] == [inbox] and found.removed == []
    assert found.token == str(gmail.history_id)


async def test_what_arrived_moved_and_went(gmail: FakeGmail) -> None:
    stays = gmail.add_message()
    goes = gmail.add_message()
    provider = adapter(gmail)
    token = (await provider.folder_changes("INBOX", None)).token
    new = gmail.add_message()
    await provider.update_messages([stays], MessageUpdate(folder_ids=["ALL_MAIL"]))
    await provider.delete_messages([goes], permanent=False)
    inbox = await provider.folder_changes("INBOX", token)
    assert [(m.id, m.created) for m in inbox.changed] == [(new, NOW)]
    assert set(inbox.removed) == {stays, goes}
    all_mail = await provider.folder_changes("ALL_MAIL", token)
    assert {m.id: m.created for m in all_mail.changed} == {new: NOW, stays: None}
    assert all_mail.removed == [goes]
    trash = await provider.folder_changes("TRASH", token)
    assert [m.id for m in trash.changed] == [goes] and trash.removed == []
    assert inbox.token == all_mail.token == str(gmail.history_id)


async def test_a_mail_filed_since_it_arrived_is_new_where_it_is(
    gmail: FakeGmail,
) -> None:
    """The label's folder is asked alone: All Mail, which names the
    arrival as well, would hide what it says."""
    label = gmail.new_label("Work")
    provider = adapter(gmail)
    token = (await provider.folder_changes(label, None)).token
    new = gmail.add_message()
    await provider.update_messages([new], MessageUpdate(folder_ids=[label]))
    work = await provider.folder_changes(label, token)
    assert [(m.id, m.created) for m in work.changed] == [(new, NOW)]
    inbox = await provider.folder_changes("INBOX", token)
    assert inbox.changed == [] and inbox.removed == [new]


async def test_a_flag_changes_the_message_where_it_is(gmail: FakeGmail) -> None:
    message_id = gmail.add_message()
    provider = adapter(gmail)
    token = (await provider.folder_changes("INBOX", None)).token
    await provider.update_messages([message_id], MessageUpdate(unread=False))
    found = await provider.folder_changes("INBOX", token)
    assert [(m.id, m.created) for m in found.changed] == [(message_id, None)]
    assert (await provider.folder_changes("SENT", token)).changed == []


async def test_a_message_deleted_for_good_is_removed(gmail: FakeGmail) -> None:
    message_id = gmail.add_message()
    provider = adapter(gmail)
    token = (await provider.folder_changes("INBOX", None)).token
    await provider.delete_messages([message_id], permanent=True)
    found = await provider.folder_changes("INBOX", token)
    assert found.changed == [] and found.removed == [message_id]


async def test_after_a_forgotten_history_the_new_ones_say_so(gmail: FakeGmail) -> None:
    older, newer = gmail.add_message(), gmail.add_message()
    seconds = int(gmail.messages[older]["internalDate"]) // 1000
    since = datetime.fromtimestamp(seconds + 0.5, UTC)
    found = await adapter(gmail).folder_changes("INBOX", None, since)
    created = {m.id: m.created for m in found.changed}
    assert created[older] is None and created[newer] is not None


async def test_a_folder_is_read_to_its_last_page(
    gmail: FakeGmail, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reading, "PAGE_SIZE", 2)
    ids = {gmail.add_message() for _ in range(5)}
    assert set(await adapter(gmail).folder_contents("INBOX")) == ids


async def test_the_history_is_read_to_its_last_page(
    gmail: FakeGmail, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What lies beyond the first page would never be told: the token
    moves on to the newest."""
    monkeypatch.setattr(reading, "PAGE_SIZE", 2)
    provider = adapter(gmail)
    token = (await provider.folder_changes("INBOX", None)).token
    new = [gmail.add_message() for _ in range(5)]
    found = await provider.folder_changes("INBOX", token)
    assert [m.id for m in found.changed] == new
    after = await provider.folder_changes("INBOX", found.token)
    assert after.changed == [] and after.removed == []


async def test_a_history_gmail_no_longer_keeps(gmail: FakeGmail) -> None:
    provider = adapter(gmail)
    gmail.oldest = gmail.history_id + 1
    with pytest.raises(ChangesExpiredError):
        await provider.folder_changes("INBOX", str(gmail.history_id))
    with pytest.raises(ChangesExpiredError):
        await provider.folder_changes("INBOX", "not-a-number")


async def test_the_contents_and_the_message_ids(gmail: FakeGmail) -> None:
    message_id = gmail.add_message(message_id="<one@example.com>")
    provider = adapter(gmail)
    assert await provider.folder_contents("INBOX") == [message_id]
    assert await provider.message_headers([message_id, "00000000000000ff"]) == {
        message_id: ThreadHeaders("<one@example.com>")
    }


# --- the wire -------------------------------------------------------------------------


async def test_a_refused_token_is_renewed_once(gmail: FakeGmail) -> None:
    tokens = Tokens("old-token", TOKEN)
    await adapter(gmail, tokens).list_folders()
    assert tokens.rejected == 1
    gmail.tokens = set()
    with pytest.raises(ProviderAuthError):
        await adapter(gmail, Tokens("old-token", "other")).list_folders()


async def test_a_quota_refusal_is_a_busy_gmail(gmail: FakeGmail) -> None:
    gmail.next_answer = httpx.Response(
        403,
        json={
            "error": {
                "code": 403,
                "message": "User-rate limit exceeded",
                "errors": [{"reason": "userRateLimitExceeded"}],
            }
        },
    )
    with pytest.raises(ProviderUnavailableError):
        await adapter(gmail).list_folders()
    gmail.next_answer = httpx.Response(
        403, json={"error": {"code": 403, "message": "Insufficient Permission"}}
    )
    with pytest.raises(ProviderError, match="Insufficient Permission"):
        await adapter(gmail).list_folders()


def backend_error() -> httpx.Response:
    return httpx.Response(
        500,
        json={
            "error": {
                "code": 500,
                "message": "Backend Error",
                "errors": [{"reason": "backendError"}],
            }
        },
    )


async def test_an_error_of_gmails_side_is_tried_again(gmail: FakeGmail) -> None:
    pauses: list[float] = []

    async def pause(seconds: float) -> None:
        pauses.append(seconds)

    provider = GmailProvider(
        Tokens(TOKEN), ApiClient(transport=httpx.MockTransport(gmail)), sleep=pause
    )
    gmail.failing = [backend_error(), backend_error()]
    assert await provider.list_folders()
    assert len(pauses) == 2 and pauses[0] <= 1.0 and pauses[1] <= 2.0
    gmail.failing = [backend_error()] * 3
    with pytest.raises(ProviderError, match="backendError"):
        await provider.list_folders()
    assert len(pauses) == 4


async def test_a_send_is_not_tried_again(gmail: FakeGmail) -> None:
    gmail.failing = [backend_error()]
    raw = b"From: me@gmail.example\r\nTo: a@example.com\r\nSubject: Hi\r\n\r\nHello"
    with pytest.raises(ProviderError, match="backendError"):
        await adapter(gmail).send(raw, "me@gmail.example", ["a@example.com"])
    assert gmail.sent == [] and len(gmail.requests) == 1


async def test_a_pause_gmail_asks_for_is_kept(gmail: FakeGmail) -> None:
    clock = [100.0]
    provider = adapter(gmail, clock=lambda: clock[0])
    gmail.next_answer = httpx.Response(429, headers={"Retry-After": "30"})
    with pytest.raises(ProviderUnavailableError):
        await provider.list_folders()
    asked = len(gmail.requests)
    with pytest.raises(ProviderUnavailableError, match="next attempt in 30s"):
        await provider.list_folders()
    assert len(gmail.requests) == asked
    clock[0] = 131.0
    await provider.list_folders()


async def test_verify_signs_in_afresh(gmail: FakeGmail) -> None:
    tokens = Tokens(TOKEN)
    await adapter(gmail, tokens).verify()
    assert tokens.forgotten == 1
    assert gmail.requests[-1].url.path.endswith("/profile")


# --- signing in -----------------------------------------------------------------------


def test_google_asks_for_a_refresh_token_on_every_sign_in() -> None:
    app = App(sign_in(ProviderType.GMAIL), "client-1", SecretStr("s"))
    url = urlsplit(authorize_url(app, "https://x/cb", "state-1", new_pkce()))
    query = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert query["access_type"] == ["offline"] and query["prompt"] == ["consent"]
    assert query["scope"] == ["https://mail.google.com/"]
    assert "response_mode" not in query
    microsoft = App(microsoft_endpoints(), "client-1")
    other = parse_qs(urlsplit(authorize_url(microsoft, "x", "s", new_pkce())).query)
    assert other["response_mode"] == ["query"] and "access_type" not in other


async def test_a_google_refresh_names_no_scope() -> None:
    forms: list[dict[str, list[str]]] = []

    def endpoint(request: httpx.Request) -> httpx.Response:
        forms.append(parse_qs(request.content.decode()))
        return httpx.Response(200, json={"access_token": "at", "expires_in": 3599})

    app = App(sign_in(ProviderType.GMAIL), "client-1", SecretStr("s"))
    client = OAuthClient(app, ApiClient(transport=httpx.MockTransport(endpoint)))
    tokens = await client.refresh(SecretStr("rt"))
    assert tokens.refresh_token is None
    [form] = forms
    assert "scope" not in form and form["client_secret"] == ["s"]


async def test_the_address_comes_from_gmails_profile() -> None:
    def endpoint(request: httpx.Request) -> httpx.Response:
        if request.url.host == "gmail.googleapis.com":
            body = {"emailAddress": "Me@Gmail.example", "historyId": "1"}
            return httpx.Response(200, content=json.dumps(body))
        return httpx.Response(
            200, json={"access_token": "at", "refresh_token": "rt", "expires_in": 60}
        )

    app = App(sign_in(ProviderType.GMAIL), "client-1", SecretStr("s"))
    client = OAuthClient(app, ApiClient(transport=httpx.MockTransport(endpoint)))
    tokens = await client.exchange("code", "https://x/cb", "verifier")
    assert tokens.identity is not None and tokens.identity.email == "me@gmail.example"


@pytest.mark.parametrize("status", [429, 502, 503, 504])
async def test_a_gmail_away_as_it_is_asked_whose_mailbox_it_is(status: int) -> None:
    def endpoint(request: httpx.Request) -> httpx.Response:
        if request.url.host == "gmail.googleapis.com":
            return httpx.Response(status)
        return httpx.Response(200, json={"access_token": "at", "expires_in": 60})

    app = App(sign_in(ProviderType.GMAIL), "client-1", SecretStr("s"))
    client = OAuthClient(app, ApiClient(transport=httpx.MockTransport(endpoint)))
    with pytest.raises(ProviderUnavailableError):
        await client.exchange("code", "https://x/cb", "verifier")


# --- the client in the settings -------------------------------------------------------


def test_a_google_client_needs_its_id_and_its_secret(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="Google client"):
        Settings(storage="memory", oauth_google_client_id="id")
    with pytest.raises(ValidationError, match="Google client"):
        Settings(storage="memory", oauth_google_client_secret=SecretStr("s"))
    secret = tmp_path / "google_secret"
    secret.write_text("from-file\n", encoding="utf-8")
    settings = Settings(
        storage="memory",
        oauth_google_client_id="id",
        oauth_google_client_secret_file=secret,
    )
    found = settings.oauth_google_secret()
    assert found is not None and found.get_secret_value() == "from-file"


def test_gmail_signs_in_only_with_a_client_of_the_deployment() -> None:
    assert ProviderType.GMAIL not in build_oauth(Settings(storage="memory"))
    settings = Settings(
        storage="memory",
        oauth_google_client_id="client-1",
        oauth_google_client_secret=SecretStr("s"),
    )
    client = build_oauth(settings)[ProviderType.GMAIL]
    assert client.app.client_id == "client-1" and not client.app.loopback_only
    assert client.app.endpoints.provider == "gmail"


def test_a_gmail_account_is_built_with_its_tokens() -> None:
    built = build_provider(ProviderType.GMAIL, {}, _no_credential, tokens=Tokens(TOKEN))
    assert isinstance(built, GmailProvider)


def _no_credential(_name: str) -> SecretStr:
    raise AssertionError("gmail reads no stored credential")
