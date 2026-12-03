"""The mailbox service and the model gateway of the settings, as the
command line connects them, a worker over them, and a token of the
administrator of the service."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime

import httpx
from common.admin import ui_sign_in, ui_token

from benethos_mailbox_agents import __version__
from benethos_mailbox_agents.contract import Agent
from benethos_mailbox_agents.llm.gateway import Gateway
from benethos_mailbox_agents.records import Profile
from benethos_mailbox_agents.runtime.loop import Worker
from benethos_mailbox_agents.runtime.model import Asker, NoModel
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox, connect
from benethos_mailbox_agents.store import Store

from .settings import LIVE


def connect_mailbox(settings: Settings) -> AbstractAsyncContextManager[Mailbox]:
    """The mailbox service of the settings, as the command line connects it."""
    return connect(
        settings.service_url or "",
        settings.secret("service_token"),
        allow_http=settings.service_allow_http,
        verify=settings.ssl_context(),
    )


def open_gateway(settings: Settings) -> Gateway:
    """The model gateway of the settings, as the command line opens it."""
    return Gateway(
        settings.gateway_url or "",
        settings.secret("gateway_key"),
        settings.model or "",
        timeout=settings.gateway_timeout_seconds,
        allow_http=settings.gateway_allow_http,
        verify=settings.ssl_context(),
    )


def worker(
    agent: Agent, store: Store, mailbox: Mailbox, gateway: Asker | None = None
) -> Worker:
    """A worker of ``agent`` over the mailbox, on the clock of this machine,
    with no model unless ``gateway`` is given."""
    return Worker(
        agent=agent,
        store=store,
        mailbox=mailbox,
        gateway=gateway or NoModel(),
        now=lambda: datetime.now(UTC),
    )


def profiled(state: Store, agent: Agent, model: str) -> None:
    """The profile of the state, as a worker started by the command line
    writes it: the results reader finds an instance by it."""
    settings = agent.settings
    state.set_profile(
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
            model_alias=model,
            prompt_version=agent.prompt_version,
            started=datetime.now(UTC),
        )
    )


def admin_token(url: str, name: str) -> str:
    """A token ``name`` of the administrator of the service at ``url``,
    for one day, made in its UI with the password the setup keeps."""
    kept = (LIVE / "secrets" / "service-admin").read_text("utf-8").strip()
    password = kept.partition(":")[2]
    with httpx.Client(base_url=url, timeout=60, follow_redirects=True) as browser:
        ui_sign_in(browser, "admin", password)
        return ui_token(browser, name, days=1)
