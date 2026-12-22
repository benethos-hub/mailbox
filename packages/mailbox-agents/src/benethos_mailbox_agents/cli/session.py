"""The pieces of one agent's process, wired: the mailbox, the gateway, the
state file and the worker over them."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
)
from pathlib import Path
from typing import Any

from benethos_mailbox_common.times import clock

from .. import __version__
from ..contract import Agent, state_name
from ..errors import ConfigError
from ..llm.gateway import Gateway
from ..logbook import process, record
from ..records import Profile
from ..runtime.handovers import Handing
from ..runtime.loop import Worker
from ..runtime.model import NoModel
from ..runtime.readiness import start
from ..settings import PREFIX, Settings, shown_database
from ..sources.mailbox import Mailbox, connect
from ..store import Files, Results, Servers, Source, Store, earlier_file, path_for
from ..telemetry.otlp import open_spans

__all__ = [
    "TRANSPORTS",
    "Session",
    "now",
    "session",
    "server_place_shown",
    "server_reader",
    "state_file",
    "state_place",
    "state_reader",
    "upstreams",
]

# Transports for the two upstreams, by "service" and "gateway". Empty in a
# real process. A test puts its mocks here.
TRANSPORTS: dict[str, Any] = {}


now = clock.utc_now


class Session:
    """What one command works with."""

    def __init__(
        self,
        agent: Agent,
        store: Store,
        mailbox: Mailbox,
        gateway: Gateway | NoModel,
        worker: Worker,
    ) -> None:
        self.agent = agent
        self.store = store
        self.mailbox = mailbox
        self.gateway = gateway
        self.worker = worker


def mailbox_for(settings: Settings) -> AbstractAsyncContextManager[Mailbox]:
    """The mailbox service as the settings name it."""
    return connect(
        settings.service_url or "",
        settings.secret("service_token"),
        allow_http=settings.service_allow_http,
        verify=settings.ssl_context(),
        transport=TRANSPORTS.get("service"),
    )


@asynccontextmanager
async def upstreams(
    agent: Agent, settings: Settings
) -> AsyncIterator[tuple[Mailbox, Gateway | NoModel]]:
    """The mailbox service, and the gateway for an agent that asks a model
    or hands messages to other agents, as it is configured."""
    async with AsyncExitStack() as stack:
        mailbox = await stack.enter_async_context(mailbox_for(settings))
        gateway: Gateway | NoModel = NoModel()
        if agent.asks_model() or agent.hands_over():
            gateway = await stack.enter_async_context(
                Gateway(
                    settings.gateway_url or "",
                    settings.secret("gateway_key"),
                    settings.model or "",
                    timeout=settings.gateway_timeout_seconds,
                    allow_http=settings.gateway_allow_http,
                    verify=settings.ssl_context(),
                    transport=TRANSPORTS.get("gateway"),
                )
            )
        yield mailbox, gateway


def handing_for(
    agent: Agent, settings: Settings, gateway: Gateway | NoModel
) -> Handing | None:
    """What an agent that hands messages to other agents needs: the
    gateway, and the results of the other agents in the state files of
    the data folder and its direct folders, and for storage postgres in
    the databases its role may read on its server. None for any other."""
    if not agent.hands_over() or not isinstance(gateway, Gateway):
        return None
    sources: list[Source] = [Files(settings.data_dir)]
    if settings.storage == "postgres":
        sources.insert(0, Servers((settings.database_server(),)))
    return Handing(
        caller=gateway, results=Results(sources), attempts=settings.max_attempts
    )


def state_file(name: str, settings: Settings) -> Path:
    """The state file of the agent ``name`` in the instance of the
    settings."""
    return path_for(settings.data_dir, state_name(name, settings.instance))


def server_reader(settings: Settings) -> Store | None:
    """The state in the database on the server the settings name, for a
    reader beside the running agent. None while there is none yet."""
    return Store.read_server(settings.database_server())


def server_place_shown(settings: Settings) -> str:
    """The database on the server the settings name, never a password:
    for storage postgres, whose settings name it."""
    return shown_database(settings.database_url or "")


def state_reader(name: str, settings: Settings) -> Store | None:
    """The state of the agent ``name`` for a reader beside the running
    agent: in its database on a server for storage postgres, else in its
    state file. None while there is none yet."""
    if settings.storage == "postgres":
        return server_reader(settings)
    path = state_file(name, settings)
    if not path.is_file():
        return None
    return Store.open(path, read_only=True)


def state_place(name: str, settings: Settings) -> str:
    """Where the state of the agent ``name`` lies, never a password."""
    if settings.storage == "postgres" and settings.database_url:
        return server_place_shown(settings)
    return str(state_file(name, settings).resolve())


def _store_of(agent: Agent, settings: Settings) -> Store:
    """The state the agent writes: in a database of its own on a server
    for storage postgres, else in its state file, which does not start
    anew beside one at the place before."""
    if settings.storage == "postgres":
        return Store.open_server(
            settings.database_server(),
            readers=tuple(settings.database_readers),
            setting=f"{PREFIX}DATABASE_READERS",
        )
    path = path_for(settings.data_dir, agent.state_name)
    earlier = earlier_file(settings.data_dir, agent.state_name)
    if earlier is not None:
        raise ConfigError(
            f"the state file of {agent.label} lies at {earlier.resolve()}, "
            f"the agents keep it at {path.resolve()} now: move it there, "
            f"or set {PREFIX}DATA_DIR to its folder"
        )
    return Store.open(path)


def _look_at_changes(
    agent: Agent, settings: Settings, before: Profile | None, model: str
) -> None:
    """Say that the agent decides under another prompt version or model
    than when it started ``before``, unless it only records. Nothing sets
    its stage back: that is the owner's step."""
    if before is None or settings.stage == "shadow":
        return
    if (before.prompt_version, before.model_alias) == (agent.prompt_version, model):
        return
    record(
        process.DecidesAnew(
            agent=agent.label,
            stage=settings.stage,
            prompt=agent.prompt_version or "none",
            prompt_before=before.prompt_version or "none",
            model=model or "none",
            model_before=before.model_alias or "none",
        )
    )


@asynccontextmanager
async def session(cls: type[Agent], settings: Settings) -> AsyncIterator[Session]:
    agent = start(cls, settings)
    async with AsyncExitStack() as stack:
        mailbox, gateway = await stack.enter_async_context(upstreams(agent, settings))
        store = stack.enter_context(_store_of(agent, settings))
        if store.rights is not None:
            record(
                process.DatabaseClosed(
                    agent=agent.label,
                    owner=store.rights.owner,
                    readers=len(store.rights.readers),
                    revoked=len(store.rights.revoked),
                )
            )
        if store.migrated is not None:
            found = store.migrated
            record(
                process.Migrated(
                    agent=agent.label,
                    before=found.before,
                    after=found.after,
                    notes=found.notes,
                )
            )
        _look_at_changes(agent, settings, store.profile(), gateway.model)
        # For a reader from outside, which holds none of these settings.
        store.set_profile(
            Profile(
                agent=agent.name,
                instance=agent.instance,
                agent_version=agent.version,
                package_version=__version__,
                stage=settings.stage,
                accounts=tuple(settings.accounts),
                keyword=agent.keyword,
                poll_seconds=settings.poll_seconds,
                gateway_timeout_seconds=settings.gateway_timeout_seconds,
                model_alias=gateway.model,
                prompt_version=agent.prompt_version,
                started=now(),
            )
        )
        spans = stack.enter_context(open_spans(settings, agent.name))
        worker = Worker(
            agent=agent,
            store=store,
            mailbox=mailbox,
            gateway=gateway,
            now=now,
            spans=spans,
            handing=handing_for(agent, settings, gateway),
            embedder=gateway if isinstance(gateway, Gateway) else None,
        )
        yield Session(agent, store, mailbox, gateway, worker)
