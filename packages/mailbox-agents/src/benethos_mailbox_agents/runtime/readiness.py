"""Whether an agent can start: its settings, and what it reads besides.

``status`` asks this of every agent without starting one.
:func:`accounts_of` names the accounts an agent works on, and
:func:`start` builds the agent a command runs, once. See
docs/mailbox-agents/concept/agent-contract.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..contract import Agent, discover
from ..errors import ConfigError, ContractError
from ..settings import PREFIX, Settings

__all__ = [
    "MAILBOX_SETTINGS",
    "MODEL_SETTINGS",
    "Accounts",
    "Readiness",
    "accounts_of",
    "readiness",
    "required",
    "start",
]

# What every agent needs, and what an agent that asks the model needs too.
MAILBOX_SETTINGS = ("service_url", "service_token")
MODEL_SETTINGS = ("gateway_url", "gateway_key", "model")
# What an agent that hands messages to other agents needs of the gateway,
# without a model.
GATEWAY_SETTINGS = ("gateway_url", "gateway_key")


def required(
    agent: type[Agent], asks_model: bool, hands_on: bool = False
) -> tuple[str, ...]:
    """The settings ``agent`` needs before it starts, those of the gateway
    when it asks a model, and its address and key when it hands messages
    to other agents."""
    found = MAILBOX_SETTINGS + (
        MODEL_SETTINGS if asks_model else GATEWAY_SETTINGS if hands_on else ()
    )
    return found + tuple(n for n in agent.requires.settings if n not in found)


def _prepared(cls: type[Agent], settings: Settings) -> Agent | ConfigError | None:
    """The agent built and prepared, or what its preparation found wrong.
    None while a setting it requires of its own is missing, as it cannot be
    prepared then. Whether it asks a model is known only once it is."""
    if settings.missing(cls.requires.settings):
        return None
    try:
        _own_keyword(cls, settings)
        agent = cls(settings)
        agent.prepare()
        if agent.waits_for(agent.keyword):
            raise ConfigError(
                f"the list of {agent.label} waits for the agent's own keyword"
            )
    except (ConfigError, ContractError) as exc:
        return ConfigError(exc.message)
    return agent


def _missing(
    cls: type[Agent], settings: Settings, prepared: Agent | ConfigError | None
) -> list[str]:
    asks = isinstance(prepared, Agent) and prepared.asks_model()
    hands = isinstance(prepared, Agent) and bool(prepared.hands_over())
    return settings.missing(required(cls, asks, hands))


@dataclass(frozen=True)
class Readiness:
    """Whether an agent could start. ``agent`` is the agent built and
    prepared, when it is ready, so a caller asks it without preparing a
    second one."""

    name: str
    version: str
    missing: tuple[str, ...]
    problem: str | None
    agent: Agent | None = None

    @property
    def ready(self) -> bool:
        return not self.missing and self.problem is None


def _own_keyword(agent: type[Agent], settings: Settings) -> None:
    """A :class:`ConfigError` when ``MAILBOX_AGENTS_KEYWORD`` is the
    keyword of another agent. Set in env settings that several agents
    share, it gives them one keyword, and each would take the other's mark
    for its own."""
    if settings.keyword is None:
        return
    for other in discover().values():
        if other.name != agent.name and other.default_keyword == settings.keyword:
            raise ConfigError(
                f"{PREFIX}KEYWORD is the keyword of {other.name}: "
                "give each agent its own env file"
            )


def readiness(agent: type[Agent], settings: Settings) -> Readiness:
    """Whether ``agent`` could start with ``settings``: the settings it
    misses, or what its preparation found wrong, or else the agent
    prepared. The settings of the gateway are missing only for an agent
    that, prepared, asks a model or hands messages to other agents."""
    prepared = _prepared(agent, settings)
    missing = tuple(_missing(agent, settings, prepared))
    if missing:
        return Readiness(agent.name, agent.version, missing, None)
    if isinstance(prepared, ConfigError):
        return Readiness(agent.name, agent.version, missing, prepared.message)
    return Readiness(agent.name, agent.version, missing, None, prepared)


def start(cls: type[Agent], settings: Settings) -> Agent:
    """The agent, once its settings and its preparation are found ready.
    It is built and prepared once, what it reads besides read once."""
    prepared = _prepared(cls, settings)
    missing = _missing(cls, settings, prepared)
    if missing:
        raise ConfigError(f"{cls.name} misses settings: {', '.join(missing)}")
    if isinstance(prepared, Agent):
        return prepared
    # Not None: a setting of its own missing is among those missing.
    problem = prepared.message if prepared is not None else "not prepared"
    raise ConfigError(f"{cls.name} is not ready: {problem}")


class Accounts(Protocol):
    """What :func:`accounts_of` reads of the mailbox service."""

    async def accounts(self) -> tuple[str, ...]:
        """The ids of the accounts the user is granted."""


async def accounts_of(settings: Settings, mailbox: Accounts) -> list[str]:
    """The accounts an agent works on: those the settings name, or else
    every account the user is granted."""
    return settings.accounts or list(await mailbox.accounts())
