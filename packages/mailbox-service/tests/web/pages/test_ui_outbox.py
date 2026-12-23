"""The outbox in the configuration UI: a mail and a draft put in from the
mail form, the outbox page, cancelling a send, and the audit of sends
naming it."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.domain.activity import HOST

from ...conftest import browser_user, memory_of
from ...ui_helpers import post, queue_mail, sign_in


def test_a_mail_put_in_the_outbox_waits_there(
    ui: TestClient, services: Services, account_id: str
) -> None:
    page = queue_mail(ui, account_id)
    assert "In the outbox" in page and "bob@example.org" in page
    assert ">queued<" in page
    assert memory_of(services, account_id).outbox == []


def test_a_send_at_too_far_ahead_keeps_the_form(
    ui: TestClient, account_id: str
) -> None:
    answer = post(
        ui,
        f"/ui/accounts/{account_id}/compose",
        {
            "to": "bob@example.org",
            "text": "Far.",
            "do": "queue",
            "send_at": "2099-01-01T08:00",
        },
    )
    assert answer.status_code == 400
    assert "The time lies more than 30 days ahead." in answer.text
    assert 'value="2099-01-01T08:00"' in answer.text


def test_a_send_at_is_read_as_utc(
    ui: TestClient, services: Services, account_id: str
) -> None:
    later = datetime.now(UTC) + timedelta(days=2)
    queue_mail(ui, account_id, send_at=later.strftime("%Y-%m-%dT%H:%M"))
    [job] = services.mailbox.outgoing.outbox.jobs.open()
    assert job.send_at == later.replace(second=0, microsecond=0)


def test_a_send_at_that_is_no_time_keeps_the_form(
    ui: TestClient, account_id: str
) -> None:
    answer = post(
        ui,
        f"/ui/accounts/{account_id}/compose",
        {"to": "bob@example.org", "text": "Kept.", "do": "queue", "send_at": "soon"},
    )
    assert answer.status_code == 400
    assert "not a date and time" in answer.text and "Kept." in answer.text


def test_a_draft_goes_into_the_outbox(ui: TestClient, account_id: str) -> None:
    saved = post(
        ui,
        f"/ui/accounts/{account_id}/compose",
        {"to": "bob@example.org", "text": "Draft.", "do": "save"},
    )
    assert "Draft saved." in saved.text
    draft_url = str(saved.url).split("/ui", 1)[1]
    queued = post(
        ui,
        f"/ui{draft_url}",
        {"to": "bob@example.org", "text": "Draft.", "do": "queue"},
    )
    assert "In the outbox" in queued.text
    drafts = ui.get(f"/ui/accounts/{account_id}/drafts").text
    assert f'href="/ui/accounts/{account_id}/outbox"' in drafts


def test_a_send_is_cancelled_and_its_draft_stays(
    ui: TestClient, services: Services, account_id: str
) -> None:
    queue_mail(ui, account_id)
    [job] = services.mailbox.outgoing.outbox.jobs.open()
    done = post(ui, f"/ui/accounts/{account_id}/outbox/{job.id}/cancel")
    assert "Cancelled. Its draft stays." in done.text
    assert ">cancelled<" in done.text
    again = post(ui, f"/ui/accounts/{account_id}/outbox/{job.id}/cancel")
    assert "not waiting" in again.text
    filtered = ui.get(f"/ui/accounts/{account_id}/outbox?state=queued").text
    assert "Nothing in the outbox in this state." in filtered


def test_the_outbox_is_hidden_without_the_right(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(services, Grant(accounts=[account_id], allow=["mail.read"])),
    )
    answer = app_client.get(f"/ui/accounts/{account_id}/outbox")
    assert answer.status_code == 403
    form = app_client.get(f"/ui/accounts/{account_id}/compose").text
    assert 'value="queue"' not in form


def test_a_sender_sees_its_own_send_and_may_cancel_it(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(
            services, Grant(accounts=[account_id], allow=["mail.read", "send"])
        ),
    )
    form = app_client.get(f"/ui/accounts/{account_id}/compose").text
    assert 'value="queue"' in form and 'name="send_at"' in form
    page = queue_mail(app_client, account_id)
    assert "Cancel send" in page


def test_the_audit_of_sends_names_the_outbox(ui: TestClient, account_id: str) -> None:
    queue_mail(ui, account_id)
    page = ui.get(f"/ui/sends?account={account_id}&outcome=queued").text
    assert ">queued<" in page
    assert f'href="/ui/accounts/{account_id}/outbox"' in page


def test_the_mail_page_leads_to_the_outbox_of_who_may_send(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    """Also without the right to drafts, where the drafts page is not
    offered (review of the documents, 2026-11-25)."""
    outbox = f'href="/ui/accounts/{account_id}/outbox"'
    sign_in(
        app_client,
        *browser_user(
            services, Grant(accounts=[account_id], allow=["mail.read", "send"])
        ),
    )
    mail = app_client.get(f"/ui/accounts/{account_id}/mail").text
    assert outbox in mail
    assert f'href="/ui/accounts/{account_id}/drafts"' not in mail
    page = app_client.get(f"/ui/accounts/{account_id}/outbox").text
    assert f'href="/ui/accounts/{account_id}/drafts"' not in page


def test_the_mail_page_names_no_outbox_to_who_may_only_read(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(services, Grant(accounts=[account_id], allow=["mail.read"])),
    )
    mail = app_client.get(f"/ui/accounts/{account_id}/mail").text
    assert f'href="/ui/accounts/{account_id}/outbox"' not in mail


def test_the_service_card_names_a_send_of_unknown_outcome(
    ui: TestClient, services: Services, account_id: str
) -> None:
    """An account that is connected but needs a look for a send whose
    outcome is unknown says so, with a link to it (review of the
    documents, 2026-11-25). A failed one is named beside it."""
    queue_mail(ui, account_id)
    queue_mail(ui, account_id)
    jobs = services.mailbox.outgoing.outbox.jobs
    now = datetime.now(UTC)
    first, second = jobs.open()
    assert jobs.update(
        first.model_copy(update={"state": "unknown", "finished_at": now}), was="queued"
    )
    assert jobs.update(
        second.model_copy(update={"state": "failed", "finished_at": now}), was="queued"
    )
    page = ui.get("/ui").text
    card = page[page.index("Service") :]
    outbox = f"/ui/accounts/{account_id}/outbox"
    assert f'<a href="{outbox}?state=unknown">1 send of the last day with an' in card
    assert "look whether it arrived" in card
    assert f'<a href="{outbox}?state=failed">1 send of the last day failed</a>' in card


def test_the_service_card_links_no_outbox_its_reader_may_not_open(
    ui: TestClient, services: Services, account_id: str
) -> None:
    """A user who sees the card but not the outbox reads the count as
    text."""
    queue_mail(ui, account_id)
    jobs = services.mailbox.outgoing.outbox.jobs
    [job] = jobs.open()
    now = datetime.now(UTC)
    assert jobs.update(
        job.model_copy(update={"state": "unknown", "finished_at": now}), was="queued"
    )
    reader = Grant(accounts=[account_id], allow=["accounts.read", "mail.read"])
    ui.cookies.clear()
    sign_in(ui, *browser_user(services, reader))
    assert ui.get(f"/ui/accounts/{account_id}/outbox").status_code == 403
    page = ui.get("/ui").text
    card = page[page.index("Service") :]
    assert "1 send of the last day with an unknown outcome: look whether" in card
    assert f"/ui/accounts/{account_id}/outbox" not in card


def test_the_outbox_filters_with_the_shared_bar(
    ui: TestClient, account_id: str
) -> None:
    """The bar of every other list: the state among the filters, and the
    active one a chip that takes it away (UI.md 4.5)."""
    queue_mail(ui, account_id)
    page = ui.get(f"/ui/accounts/{account_id}/outbox?state=queued").text
    assert 'class="filter-bar"' in page and 'id="f-filter-state"' in page
    assert '<option value="queued" selected>' in page
    assert f'href="/ui/accounts/{account_id}/outbox"' in page  # the chip
    assert ">queued<" in page
    assert 'id="f-state"' not in page


def test_a_state_of_no_such_name_lists_all_and_says_so(
    ui: TestClient, account_id: str
) -> None:
    queue_mail(ui, account_id)
    page = ui.get(f"/ui/accounts/{account_id}/outbox?state=bogus").text
    assert "Filter: no such state" in page
    assert ">queued<" in page
    plain = ui.get(f"/ui/accounts/{account_id}/outbox").text
    assert "Filter: no such state" not in plain


def test_the_filter_of_the_outbox_shows_its_one_field_open(
    ui: TestClient, account_id: str
) -> None:
    """A bar without a text field: its field open, its button Show."""
    page = ui.get(f"/ui/accounts/{account_id}/outbox").text
    bar = page[page.index('<form class="filter-bar"') :]
    bar = bar[: bar.index("</form>")]
    assert 'id="f-filter-state"' in bar
    assert "More filters" not in bar and "<details" not in bar
    assert "Search</button>" not in bar and ">Show</button>" in bar


SEND_LATER = re.compile(
    r'<details class="fold"( open)?>\s*<summary>Send later</summary>'
)


def test_send_later_folds_away_unless_it_holds_a_time(
    ui: TestClient, account_id: str
) -> None:
    fresh = ui.get(f"/ui/accounts/{account_id}/compose").text
    assert [m.group(1) for m in SEND_LATER.finditer(fresh)] == [None]
    assert '<div class="wide pair">' in fresh
    note = fresh.split('<p class="actions-note">')[1].split("</p>")[0]
    for button in ("Send", "Put in outbox", "Save as draft"):
        assert f"<strong>{button}</strong>" in note
    refused = post(
        ui,
        f"/ui/accounts/{account_id}/compose",
        {"to": "bob@example.org", "text": "Kept.", "do": "queue", "send_at": "soon"},
    )
    assert refused.status_code == 400
    assert [m.group(1) for m in SEND_LATER.finditer(refused.text)] == [" open"]


@pytest.mark.parametrize(("hours", "says"), [(48, "48 hours"), (1, "1 hour ")])
def test_the_outbox_names_the_hours_that_hold(
    ui: TestClient, services: Services, account_id: str, hours: int, says: str
) -> None:
    services.settings.live.take_once()
    services.settings.live.save({"outbox_retry_hours": hours}, (), HOST)
    page = ui.get(f"/ui/accounts/{account_id}/outbox").text
    assert f"tried again for {says}" in page
    assert "A send comes here with Put in outbox in the mail form" in page
