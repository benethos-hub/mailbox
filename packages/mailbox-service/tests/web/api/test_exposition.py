"""The figures of the service in the text format of Prometheus, without
HTTP (`web/api/exposition.py`)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest

from benethos_mailbox_service.data.models import Account, AccountStatus, ProviderType
from benethos_mailbox_service.domain.sync import SyncState, WorkerState
from benethos_mailbox_service.domain.system import AccountHealth, Figures, OutboxCounts
from benethos_mailbox_service.domain.webhooks import WebhookCounts
from benethos_mailbox_service.web.api import exposition as module
from benethos_mailbox_service.web.api.exposition import (
    CONTENT_TYPE,
    alert_rules,
    exposition,
)

AT = datetime(2026, 11, 22, 12, tzinfo=UTC)
SECONDS = AT.timestamp()

IMAP = Account(
    id="acc_1",
    provider=ProviderType.IMAP,
    email="first@example.org",
    display_name="Tinkerbell Account",
)
GMAIL = Account(
    id="acc_2",
    provider=ProviderType.GMAIL,
    email="second@example.org",
    status=AccountStatus.NEEDS_REAUTH,
)
WORKER = WorkerState(
    interval=300,
    push=True,
    last_pass_at=AT,
    watching=frozenset({"acc_1"}),
    watchers=50,
)
NO_WEBHOOKS = WebhookCounts(total=0, failing=0)


def figures(
    *healths: AccountHealth,
    worker: WorkerState | None = WORKER,
    webhooks: WebhookCounts = NO_WEBHOOKS,
) -> Figures:
    return Figures(accounts=list(healths), worker=worker, webhooks=webhooks)


def series(text: str) -> dict[str, float]:
    """Each line of a series, its name and labels, and its value."""
    found = {}
    for line in text.splitlines():
        if line and not line.startswith("#"):
            name, value = line.rsplit(" ", 1)
            found[name] = float(value)
    return found


def lines(f: Figures) -> dict[str, float]:
    return series(exposition(f, "0.9.0").decode())


def test_every_series_with_its_value() -> None:
    synced = AccountHealth(
        IMAP,
        SyncState(last_sync_at=AT, passes=3),
        synced=True,
        watching=True,
        outbox=OutboxCounts(queued=2, failed=1),
    )
    failing = AccountHealth(
        GMAIL,
        SyncState(passes=1, last_error="Ladybird failed", last_error_at=AT),
        synced=True,
        watching=False,
    )
    found = lines(figures(synced, failing, webhooks=WebhookCounts(total=2, failing=1)))
    imap = 'account="acc_1",provider="imap"'
    gmail = 'account="acc_2",provider="gmail"'
    assert found == {
        'mailbox_info{version="0.9.0"}': 1,
        "mailbox_worker_enabled": 1,
        "mailbox_worker_interval_seconds": 300,
        "mailbox_worker_push": 1,
        "mailbox_worker_watched_accounts": 1,
        "mailbox_worker_last_round_timestamp_seconds": SECONDS,
        'mailbox_accounts{status="connected"}': 1,
        'mailbox_accounts{status="needs_reauth"}': 1,
        'mailbox_accounts{status="unreachable"}': 0,
        # A send that failed wants a look, as a sync that failed does.
        "mailbox_accounts_attention": 2,
        f'mailbox_account_status{{{imap},status="connected"}}': 1,
        f'mailbox_account_status{{{gmail},status="needs_reauth"}}': 1,
        f"mailbox_account_attention{{{imap}}}": 1,
        f"mailbox_account_attention{{{gmail}}}": 1,
        f"mailbox_account_synced{{{imap}}}": 1,
        f"mailbox_account_synced{{{gmail}}}": 1,
        f"mailbox_account_last_sync_timestamp_seconds{{{imap}}}": SECONDS,
        f"mailbox_account_sync_passes_total{{{imap}}}": 3,
        f"mailbox_account_sync_passes_total{{{gmail}}}": 1,
        f'mailbox_account_outbox{{{imap},state="queued"}}': 2,
        f'mailbox_account_outbox{{{imap},state="failed"}}': 1,
        f'mailbox_account_outbox{{{imap},state="unknown"}}': 0,
        f'mailbox_account_outbox{{{gmail},state="queued"}}': 0,
        f'mailbox_account_outbox{{{gmail},state="failed"}}': 0,
        f'mailbox_account_outbox{{{gmail},state="unknown"}}': 0,
        "mailbox_outbox_unknown": 0,
        "mailbox_webhooks": 2,
        "mailbox_webhooks_failing": 1,
        "mailbox_storage_outages_total": 0,
    } | {name: value for name, value in found.items() if name.startswith("process_")}


def test_without_a_worker_only_that_it_is_off() -> None:
    found = lines(figures(worker=None))
    assert found["mailbox_worker_enabled"] == 0
    worker = [n for n in found if n.startswith("mailbox_worker_")]
    assert worker == ["mailbox_worker_enabled"]


def test_a_point_in_time_that_does_not_exist_is_no_series() -> None:
    before = WorkerState(
        interval=300, push=False, last_pass_at=None, watching=frozenset(), watchers=1
    )
    fresh = AccountHealth(IMAP, SyncState(), synced=True, watching=False)
    found = lines(figures(fresh, worker=before))
    assert not any("timestamp" in name for name in found)
    passes = 'mailbox_account_sync_passes_total{account="acc_1",provider="imap"}'
    assert found[passes] == 0


def test_an_account_no_pass_is_for_counts_no_passes() -> None:
    idle = AccountHealth(IMAP, SyncState(), synced=False, watching=False)
    found = lines(figures(idle))
    assert not any(name.startswith("mailbox_account_sync_passes") for name in found)
    assert found['mailbox_account_synced{account="acc_1",provider="imap"}'] == 0


def test_no_address_name_or_error_goes_out() -> None:
    troubled = AccountHealth(
        IMAP,
        SyncState(last_error="Ladybird refused", last_error_at=AT),
        synced=False,
        watching=False,
        problem="Bumblebee missing",
    )
    text = exposition(figures(troubled), "0.9.0").decode()
    for secret in ("example.org", "first", "Tinkerbell", "Ladybird", "Bumblebee"):
        assert secret not in text


def test_a_status_no_account_has_counts_0() -> None:
    found = lines(figures())
    assert found['mailbox_accounts{status="unreachable"}'] == 0
    assert found["mailbox_accounts_attention"] == 0


def test_the_answer_is_the_text_format() -> None:
    assert CONTENT_TYPE.startswith("text/plain")


def a_process_on_linux(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """The process's own figures come from /proc, which only Linux has.
    This hands the collector a /proc of one process, on every system."""
    fields = ["0"] * 40
    fields[11], fields[12] = "150", "50"  # user and system time, in ticks
    fields[19] = "4200"  # the start, in ticks after the boot
    fields[20], fields[21] = str(900 * 1024 * 1024), "40000"  # bytes, pages
    (folder / "7").mkdir()
    (folder / "7" / "stat").write_text("7 (python) S " + " ".join(fields[1:]))
    (folder / "stat").write_text(f"cpu 1 2 3\nbtime {int(SECONDS)}\n")
    monkeypatch.setattr(
        module,
        "ProcessCollector",
        partial(module.ProcessCollector, proc=str(folder), pid=lambda: 7),
    )


def _rule(alert: str) -> str:
    """The lines of one alert."""
    return alert_rules().split(f"- alert: {alert}\n")[1].split("- alert:")[0]


def test_every_figure_an_alert_names_is_written(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A figure renamed here would leave an operator's alert silent. Three
    alerts stand on the process's own figures, which the library names."""
    a_process_on_linux(monkeypatch, tmp_path)
    every = AccountHealth(
        IMAP, SyncState(last_sync_at=AT, passes=1), synced=True, watching=True
    )
    written = {name.partition("{")[0] for name in lines(figures(every))}
    expressions = re.findall(r"^\s*expr: (.+)$", alert_rules(), re.M)
    named = {
        n for e in expressions for n in re.findall(r"\b(?:mailbox|process)_\w+", e)
    }
    assert len(expressions) == 8
    assert {"mailbox_info", "process_resident_memory_bytes"} <= named
    assert "process_start_time_seconds" in named
    assert named <= written, named - written


def test_the_memory_of_the_process_is_its_resident_pages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """What the two alerts on memory read: the process, not its container."""
    a_process_on_linux(monkeypatch, tmp_path)

    found = lines(figures())

    # Its 900 MiB of virtual memory would pass the lower bound as well.
    assert 40000 * 4096 <= found["process_resident_memory_bytes"] < 900 * 1024 * 1024
    assert found["process_start_time_seconds"] > SECONDS


def test_an_alert_on_the_process_reads_the_services_own_alone() -> None:
    """Every Prometheus client writes the figures named process_, so
    without the join the Prometheus itself, or a Caddy beside it, fires
    an alert that names the mailbox."""
    expressions = re.findall(r"^\s*expr: (.+)$", alert_rules(), re.M)
    of_the_process = [e for e in expressions if "process_" in e]
    assert of_the_process
    for expression in of_the_process:
        assert expression.endswith(" and on (job, instance) mailbox_info")


def test_promtool_is_given_a_case_that_fires_for_each_alert_on_the_process() -> None:
    """alert_rules_test.yml, which the job alert-rules of ci.yml hands to
    promtool. An alert without a case that fires could never fire."""
    path = Path(__file__).with_name("alert_rules_test.yml")
    cases = path.read_text("utf-8")
    [rules] = re.findall(r"^rule_files:\n  - (\S+)$", cases, re.M)
    assert (path.parent / rules).read_text("utf-8") == alert_rules()
    read = re.findall(r"- alert: (\w+)\n\s*expr: .*\bprocess_", alert_rules())
    assert len(read) == 3
    for ending in (r" \[\]$", r"\n +- exp_labels:$"):
        held = re.findall(rf"alertname: (\w+)\n +exp_alerts:{ending}", cases, re.M)
        assert set(held) == set(read)


def test_an_alert_on_a_rise_waits_for_a_process_older_than_a_day() -> None:
    """After a start the value of 24 hours ago belongs to the process
    before, and every start brings a rise of its own."""
    rise = next(
        e for e in re.findall(r"^\s*expr: (.+)$", alert_rules(), re.M) if "offset" in e
    )
    assert rise == (
        "process_resident_memory_bytes - process_resident_memory_bytes offset 24h"
        " > 200 * 1024 * 1024"
        " and time() - process_start_time_seconds > 26 * 3600"
        " and on (job, instance) mailbox_info"
    )
    # One large mail in flight at a scrape is no rise.
    assert "for: 15m" in _rule("MailboxMemoryRises")


def test_an_alert_counts_the_starts_of_an_hour() -> None:
    """A service that ends again and again never holds much memory for
    15 minutes, never runs a day, and answers between two ends. One
    restart, as an update brings, is none of it."""
    assert "expr: changes(process_start_time_seconds[1h]) >= 3 " in _rule(
        "MailboxRestarts"
    )


def test_a_send_of_unknown_outcome_needs_a_look() -> None:
    unclear = AccountHealth(
        IMAP,
        SyncState(last_sync_at=AT, passes=1),
        synced=True,
        watching=True,
        outbox=OutboxCounts(unknown=1),
    )
    found = lines(figures(unclear))
    assert found["mailbox_outbox_unknown"] == 1
    assert found['mailbox_account_attention{account="acc_1",provider="imap"}'] == 1


def test_the_outages_of_the_database_are_counted() -> None:
    counted = Figures(
        accounts=[], worker=WORKER, webhooks=NO_WEBHOOKS, storage_outages=3
    )
    assert lines(counted)["mailbox_storage_outages_total"] == 3


def test_an_alert_fires_when_the_figures_are_gone() -> None:
    """Gone or without its database, the service answers no figures."""
    assert "expr: absent(mailbox_info)" in alert_rules()
