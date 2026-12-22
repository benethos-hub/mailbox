"""The life of the services: for one command on the host, and while the
app serves, with the background work beside it."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import ExitStack, asynccontextmanager, contextmanager
from functools import partial
from pathlib import Path

import anyio

from ..common.clock import utc_now
from ..config import Settings
from ..data.secrets import CredentialVault
from ..data.storage import Availability, open_repositories
from ..domain.activity import (
    DISPATCHER,
    OUTBOX,
    SERVICE,
    WORKER,
    ActivityLog,
    Actor,
)
from ..domain.activity import system as said
from ..domain.rounds import each_round_in
from .domain import build_services
from .secrets import vault
from .services import Services
from .storage import server_of, storage


@contextmanager
def opened(settings: Settings) -> Iterator[Services]:
    """The services for one command on the host, closed afterwards. A
    command administers: it takes no setting from the configuration, and
    a stored one this version cannot read does not stop it."""
    services = build_services(settings, take=False)
    try:
        yield services
    finally:
        services.close()


@contextmanager
def opened_vault(settings: Settings) -> Iterator[tuple[CredentialVault, ActivityLog]]:
    """The vault of the credentials and the log, on the repositories alone,
    closed afterwards. For the master key: the other services read secrets
    that open with it."""
    repositories = open_repositories(
        settings.storage, settings.database_path, server_of(settings)
    )
    try:
        activity = storage(repositories, settings, utc_now).activity
        yield vault(repositories, settings, activity), activity
    finally:
        repositories.close()


@asynccontextmanager
async def serving(
    services: Services,
    settings: Settings,
    settings_file: Path | None,
    stop: Callable[[str], None] | None = None,
    held: bool | None = None,
) -> AsyncIterator[None]:
    """While the app serves: the database held, the start and the end in
    the log, the background work running. Should a background loop end,
    ``stop`` ends the server with the reason, and the service stops as
    it would at a signal. Without ``stop`` the loop's error ends the
    background work. ``held``: the lock of a running service, taken by
    the caller already, or None to take it here. ``at_start`` runs only
    for a service alone on its database, the purges always."""
    with ExitStack() as holding:
        store = services.store
        if store is not None and held is None:
            held = holding.enter_context(store.serving())
        if store is not None and not held:
            services.activity.record(said.DatabaseShared(by=SERVICE))
        if store is not None:
            store.watch(partial(_taken, services.activity, stop))
        services.activity.record(
            said.ServiceStarted(
                by=SERVICE,
                settings=str(settings_file) if settings_file else None,
                database=settings.database_name() if store else None,
                schema=store.schema_version() if store else None,
            )
        )
        if store is None or held:
            # Alone on the database: nothing it holds is still running.
            # Beside another service, its sends may be. On a shared SQLite
            # file a service that starts anew and takes the file can still
            # turn a running send of the other one ``unknown``. That
            # service's own settle then says how it ended, and nothing is
            # sent twice. PostgreSQL has no such moment.
            for step in services.at_start:
                step()
        _purge(services)
        try:
            async with _running(services, stop):
                yield
        finally:
            services.activity.record(said.ServiceStopped(by=SERVICE))


def _purge(services: Services) -> None:
    """The records older than the days to keep, removed when the service
    starts. Else they wait for the first new record of their kind."""
    for purge in services.purges:
        purge()


@asynccontextmanager
async def _running(
    services: Services, stop: Callable[[str], None] | None
) -> AsyncIterator[None]:
    """The background work while the app serves, then every connection
    closed, also when a loop ended with an error."""
    activity = services.activity
    try:
        async with anyio.create_task_group() as background:
            # Each round of a loop holds one state of the settings.
            with each_round_in(services.settings.live.run):
                if services.worker is not None:
                    background.start_soon(
                        _loop, activity, WORKER, services.worker.run, stop
                    )
                background.start_soon(
                    _loop, activity, DISPATCHER, services.deliveries.run, stop
                )
                if services.outbox is not None:
                    background.start_soon(
                        _loop, activity, OUTBOX, services.outbox.run, stop
                    )
                if services.apps is not None:
                    background.start_soon(
                        _loop, activity, SERVICE, services.apps.run, stop
                    )
            try:
                yield
            finally:
                # The worker first, so it opens nothing new while the
                # adapters close.
                background.cancel_scope.cancel()
    finally:
        await services.aclose()


async def _loop(
    activity: ActivityLog,
    by: Actor,
    run: Callable[[], Awaitable[None]],
    stop: Callable[[str], None] | None,
) -> None:
    """A background loop, which runs until the service stops. Should it
    end otherwise, the log says so and ``stop`` ends the server: a
    service that no longer syncs or delivers should not go on answering
    as if it did. A switched off worker is no loop at all."""
    try:
        await run()
    except Exception as exc:
        activity.record(said.LoopEnded(by=by, error=exc))
        if stop is None:
            raise
        stop("a background loop ended, the service stopped")


def _taken(
    activity: ActivityLog, stop: Callable[[str], None] | None, change: Availability
) -> None:
    """Another service took the database while it was away: the log
    says so at ERROR, and ``stop`` ends the server, as when a loop ends."""
    if not change.lock_lost:
        return
    activity.record(said.DatabaseTaken(by=SERVICE))
    if stop is not None:
        stop("another service took this database while it was away")
