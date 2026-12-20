"""The state of the service, for the overview, the accounts list and the
dots of the sidebar (docs/mailbox-service/UI.md, sections 3 and 5), `GET /v1/status`,
and its figures for a monitor at `GET /v1/metrics`.

It reads what the other services keep: the accounts, the sync state of
each, the worker and the caller's webhooks. Nothing is asked of a
provider for it. The authorization server of connected apps is asked
whether it answers, with a short wait.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import anyio

from ...common.clock import utc_now
from ...data.models import Account, AccountStatus, Webhook
from ...data.storage import OutboxRepository
from ...errors import ForbiddenError, MailboxServiceError
from ..accounts import AccountService
from ..rights import Access
from ..sync import SyncService, SyncState, SyncWorker, WorkerState
from ..webhooks import WebhookCounts, WebhookService

# How long the status waits for the authorization server to say it is
# ready, so a server that hangs does not hold the overview up.
READY_SECONDS = 3.0


@dataclass(frozen=True, slots=True)
class OutboxCounts:
    """The account's sends in the outbox: those that wait, and those that
    failed or whose outcome is unknown in the last 24 hours."""

    queued: int = 0
    failed: int = 0
    unknown: int = 0


@dataclass(frozen=True, slots=True)
class AccountHealth:
    account: Account
    sync: SyncState
    # Whether a sync pass does anything for the account.
    synced: bool
    # Whether a watcher waits for the server to report a change.
    watching: bool
    # Why the service cannot build the account's adapter, e.g. a Gmail
    # account without the Google client in the settings.
    problem: str | None = None
    outbox: OutboxCounts = OutboxCounts()

    @property
    def attention(self) -> bool:
        """Whether a person should look at it: also a send of the last day
        whose outcome is unknown, which the service does not send again,
        or that failed, whose draft waits."""
        return (
            self.account.status is not AccountStatus.CONNECTED
            or self.sync.last_error is not None
            or self.problem is not None
            or self.outbox.unknown > 0
            or self.outbox.failed > 0
        )


@dataclass(frozen=True, slots=True)
class ServiceStatus:
    accounts: list[AccountHealth]
    # None when the worker is switched off.
    worker: WorkerState | None
    # The caller's own webhooks, empty without webhooks.manage.
    webhooks: list[Webhook]

    @property
    def attention(self) -> list[AccountHealth]:
        return [health for health in self.accounts if health.attention]

    @property
    def failing(self) -> list[Webhook]:
        return [webhook for webhook in self.webhooks if webhook.last_error]


@dataclass(frozen=True, slots=True)
class Figures:
    """The state of the service for a monitor: every account, whatever
    the caller's grants reach, the worker and the webhooks of every user
    as counts."""

    accounts: list[AccountHealth]
    # None when the worker is switched off.
    worker: WorkerState | None
    webhooks: WebhookCounts
    # The times the database went away since the service started.
    storage_outages: int = 0


@dataclass(frozen=True, slots=True)
class Attention:
    """Whether something waits for a person, for the dots of the sidebar."""

    # An account the caller may see the status of needs a new sign-in,
    # cannot be reached, fails to sync or has a problem, or has a send of
    # the last day that failed or whose outcome is unknown.
    accounts: bool = False
    # One of the caller's webhooks fails.
    webhooks: bool = False


@dataclass(frozen=True, slots=True)
class Overview:
    """The card Service of the overview and the dots of its page, from one
    read of each account's health."""

    status: ServiceStatus
    figures: Figures | None
    attention: Attention


@dataclass(frozen=True, slots=True)
class _Measured:
    """What the health of one account is read from, once per account."""

    sync: SyncState
    synced: bool
    problem: str | None
    outbox: OutboxCounts


class StatusService:
    def __init__(
        self,
        accounts: AccountService,
        sync: SyncService,
        worker: SyncWorker | None,
        webhooks: WebhookService,
        outbox: OutboxRepository | None = None,
        clock: Callable[[], datetime] = utc_now,
        storage: Callable[[], Exception | None] | None = None,
        outages: Callable[[], int] | None = None,
        authorization: Callable[[], Awaitable[bool]] | None = None,
    ) -> None:
        """``outbox`` holds the sends the counts of an account read.
        ``storage`` says, without asking the database, whether it is
        away: the error a call meets then. ``outages``: the times it went
        away since the start. ``authorization``: whether the authorization
        server of connected apps is ready, None without one."""
        self._authorization = authorization
        self._storage = storage
        self._outages = outages
        self._accounts = accounts
        self._sync = sync
        self._worker = worker
        self._webhooks = webhooks
        self._outbox = outbox
        self._clock = clock

    def reachable(self) -> None:
        """Whether the service can answer at all: raises the error of a
        database known to be away. Asks the database nothing."""
        away = self._storage() if self._storage is not None else None
        if away is not None:
            raise away

    async def authorization(self, access: Access) -> bool | None:
        """Whether the authorization server of connected apps answers,
        asked now. None while the service names none."""
        _see(access)
        if self._authorization is None:
            return None
        try:
            with anyio.fail_after(READY_SECONDS):
                return await self._authorization()
        except (TimeoutError, MailboxServiceError):
            return False

    def sync_of(self, access: Access, account_id: str) -> SyncState | None:
        """How the account's sync went, None when no pass does anything
        for it."""
        access.require("get_account", account_id)
        if not self._synced(account_id)[0]:
            return None
        return self._sync.state(account_id)

    def status(self, access: Access) -> ServiceStatus:
        """The accounts the caller may list and see the status of, the
        worker and the caller's webhooks."""
        _see(access)
        return self._status(access, self._worker_state())

    def figures(self, access: Access) -> Figures:
        """Every account, the worker and the counts of the webhooks.
        Nothing is asked of a provider for it."""
        access.require("get_metrics")
        return self._figures(access, self._worker_state())

    def overview(self, access: Access) -> Overview:
        """What ``status``, ``figures`` for whom may read them, and
        ``attention`` answer the caller, with each account's health read
        once."""
        _see(access)
        worker = self._worker_state()
        measured: dict[str, _Measured] = {}
        status = self._status(access, worker, measured)
        figures = (
            self._figures(access, worker, measured)
            if access.allows("get_metrics")
            else None
        )
        attention = Attention(
            accounts=bool(status.attention), webhooks=bool(status.failing)
        )
        return Overview(status=status, figures=figures, attention=attention)

    def healths(
        self, access: Access, accounts: list[Account]
    ) -> dict[str, AccountHealth]:
        """How each of ``accounts`` fares, by its id, for those the caller
        may see the status of, e.g. a page of the accounts list."""
        worker = self._worker_state()
        seen = [a for a in accounts if access.allows("get_status", a.id)]
        return {health.account.id: health for health in self._healths(seen, worker)}

    def attention(self, access: Access) -> Attention:
        """Whether an account or a webhook of the caller's waits for a
        person. Nothing is asked of a provider for it."""
        accounts = access.sees_status() and any(
            health.attention
            for health in self._healths(
                self._accounts.list(access, may="get_status"), None
            )
        )
        webhooks = any(webhook.last_error for webhook in self._own_webhooks(access))
        return Attention(accounts=accounts, webhooks=webhooks)

    def _worker_state(self) -> WorkerState | None:
        """None when the worker is switched off."""
        return self._worker.state() if self._worker is not None else None

    def _status(
        self,
        access: Access,
        worker: WorkerState | None,
        measured: dict[str, _Measured] | None = None,
    ) -> ServiceStatus:
        accounts = self._accounts.list(access, may="get_status")
        return ServiceStatus(
            accounts=self._healths(accounts, worker, measured),
            worker=worker,
            webhooks=self._own_webhooks(access),
        )

    def _figures(
        self,
        access: Access,
        worker: WorkerState | None,
        measured: dict[str, _Measured] | None = None,
    ) -> Figures:
        return Figures(
            accounts=self._healths(self._accounts.every(access), worker, measured),
            worker=worker,
            webhooks=self._webhooks.counts(access),
            storage_outages=self._outages() if self._outages is not None else 0,
        )

    def _healths(
        self,
        accounts: list[Account],
        worker: WorkerState | None,
        measured: dict[str, _Measured] | None = None,
    ) -> list[AccountHealth]:
        """How each of ``accounts`` fares. ``measured`` keeps what was read
        of an account for the next list of the same request."""
        watching = worker.watching if worker is not None else frozenset()
        kept = {} if measured is None else measured
        healths = []
        for account in accounts:
            if account.id not in kept:
                kept[account.id] = self._measure(account.id)
            found = kept[account.id]
            healths.append(
                AccountHealth(
                    account=account,
                    sync=found.sync,
                    synced=found.synced,
                    watching=account.id in watching,
                    problem=found.problem,
                    outbox=found.outbox,
                )
            )
        return healths

    def _measure(self, account_id: str) -> _Measured:
        synced, problem = self._synced(account_id)
        return _Measured(
            sync=self._sync.state(account_id),
            synced=synced,
            problem=problem,
            outbox=self._outbox_of(account_id),
        )

    def _outbox_of(self, account_id: str) -> OutboxCounts:
        if self._outbox is None:
            return OutboxCounts()
        day = self._clock() - timedelta(hours=24)
        jobs = self._outbox
        return OutboxCounts(
            queued=jobs.count(account_id, "queued"),
            failed=jobs.count(account_id, "failed", since=day),
            unknown=jobs.count(account_id, "unknown", since=day),
        )

    def _synced(self, account_id: str) -> tuple[bool, str | None]:
        """Whether a sync pass does anything for the account, and why
        not when its adapter cannot be built. Such an account is not
        synced, and every page still opens to remove it."""
        try:
            return self._sync.watched(account_id), None
        except MailboxServiceError as exc:
            return False, str(exc)

    def _own_webhooks(self, access: Access) -> list[Webhook]:
        if not access.allows("list_webhooks"):
            return []
        return self._webhooks.list_webhooks(access)


def _see(access: Access) -> None:
    """The right to see the status of the service, else ``ForbiddenError``."""
    if not access.sees_status():
        raise ForbiddenError("missing right: get_status")
