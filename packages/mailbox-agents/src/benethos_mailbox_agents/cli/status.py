"""The commands status and paths: whether each agent is ready, its
folders and its state, the mailbox service and its version, and where
the settings and the states lie. What they print names ids, counts and
paths, never anything of a mail."""

from __future__ import annotations

import argparse
import asyncio

from benethos_mailbox_common.values import text as text_values

from ..contract import Agent, discover, label_of, state_name
from ..errors import (
    AccountUnavailableError,
    BudgetSpentError,
    ConfigError,
    GatewayUnavailableError,
    MailboxAgentError,
    MailboxUnavailableError,
    ServiceVersionError,
    StateFileError,
    StateUnavailableError,
    UnavailableError,
)
from ..runtime import grants
from ..runtime.readiness import MAILBOX_SETTINGS, readiness
from ..settings import PREFIX, Settings, folders
from ..sources.versions import matches, shown, taken
from ..store import Store, earlier_file
from .session import (
    mailbox_for,
    server_place_shown,
    server_reader,
    state_file,
)

__all__ = ["counts_line", "paths", "say", "status"]

# What a loop waits for, by the code of the error it waits after.
_WAITS = {
    GatewayUnavailableError.code: "waits for the gateway",
    MailboxUnavailableError.code: "waits for the mailbox service",
    StateUnavailableError.code: "waits for the database of its state",
}


def counts_line(store: Store) -> str:
    return " ".join(f"{state}={count}" for state, count in store.counts().items())


def _sends(agent: Agent, settings: Settings) -> list[str]:
    """What ``status`` says of a prepared agent that sends, hands
    attachments on or waits for a passed sender check: per account whether
    it may, the numbers a day, the sender check, or why it was not looked
    up."""
    if not grants.asked(agent):
        return []
    try:
        return asyncio.run(_send_lines(agent, settings))
    except MailboxAgentError as exc:
        return [f"sending not checked: {exc.message}"]


async def _send_lines(agent: Agent, settings: Settings) -> list[str]:
    async with mailbox_for(settings) as mailbox:
        return await grants.lines(agent, mailbox)


def _service(settings: Settings) -> str | None:
    """What ``status`` says of the mailbox service: its version and whether
    it matches the agents', or why it was not asked. None while the
    settings name no service, which each agent's line says already."""
    if settings.missing(MAILBOX_SETTINGS):
        return None
    try:
        found = asyncio.run(_version(settings))
    except ServiceVersionError:
        return (
            "mailbox service names no version: no match, no agent starts "
            f"(the agents take {taken()})"
        )
    except MailboxAgentError as exc:
        return f"mailbox service not asked: {exc.message}"
    if matches(found):
        return f"mailbox service {found}: matches (the agents take {taken()})"
    return (
        f"mailbox service {shown(found)}: no match, no agent starts "
        f"(the agents take {taken()})"
    )


async def _version(settings: Settings) -> str:
    async with mailbox_for(settings) as mailbox:
        return await mailbox.version()


def say(line: str) -> None:
    """Print one line of ``status``. A folder's name is the owner's or the
    server's: a control or direction character in it is written escaped,
    as in ``report``."""
    print(text_values.escaped(line))


def status(args: argparse.Namespace, settings: Settings) -> int:
    if settings.keyword is not None:
        say(
            f"{PREFIX}KEYWORD is set for every agent of these settings: "
            "give each agent its own env file"
        )
    service = _service(settings)
    if service is not None:
        say(service)
    on_server = settings.storage == "postgres"
    shown = _server_state(settings) if on_server else {}
    for cls in discover().values():
        found = readiness(cls, settings)
        if found.ready:
            state = "ready"
        elif found.missing:
            state = "misses " + ", ".join(found.missing)
        else:
            state = f"not ready: {found.problem}"
        say(f"{label_of(found.name, settings.instance)} {found.version}: {state}")
        if found.agent is not None:
            for line in (*_sends(found.agent, settings),):
                say(f"  {line}")
        for line in (
            shown.get(cls.name, []) if on_server else _state(cls.name, settings)
        ):
            say(f"  {line}")
    return 0


def _state(name: str, settings: Settings) -> list[str]:
    """What the state file of agent ``name`` says, and where one lies at
    the place before."""
    path = state_file(name, settings)
    earlier = earlier_file(settings.data_dir, state_name(name, settings.instance))
    if earlier is not None:
        where = path.resolve()
        return [f"a state file lies at {earlier.resolve()}: move it to {where}"]
    if not path.is_file():
        return []
    try:
        with Store.open(path, read_only=True) as store:
            lines = _lines(store)
    except (StateFileError, ConfigError) as exc:
        return [f"state file unreadable: {exc.message}"]
    return [f"state: {path.resolve()}", *lines]


def _lines(store: Store) -> list[str]:
    last = store.progress()
    return [
        counts_line(store),
        f"last progress: {last.isoformat() if last else 'none'}",
        *_waiting(store),
    ]


def _waiting(store: Store) -> list[str]:
    """The line of a loop that waits: for what and since when. None while
    it waits for nothing. An account that does not answer is named, the
    other accounts go on."""
    found = store.waiting()
    if found is None:
        return []
    code, _, accounts = found.code.partition(": ")
    since = f"since {found.since.isoformat()}"
    if code == AccountUnavailableError.code:
        return [f"waits for account {accounts} {since}, the others go on"]
    if code == BudgetSpentError.code:
        return [f"waits for the gateway {since}: the budget of its key is spent"]
    return [f"{_WAITS.get(code, 'tries a pass that fails')} {since} ({code})"]


def _server_state(settings: Settings) -> dict[str, list[str]]:
    """The state on the server the settings name, read once: where it
    lies, said at once, and its lines under the agent whose profile it
    holds."""
    say(f"state: {server_place_shown(settings)}")
    try:
        reader = server_reader(settings)
        if reader is None:
            say("  nothing yet: no agent has started on it")
            return {}
        with reader as store:
            profile = store.profile()
            lines = _lines(store)
    except (StateFileError, ConfigError, UnavailableError) as exc:
        say(f"  unreadable: {exc.message}")
        return {}
    if profile is None:
        return {}
    return {profile.agent: lines}


def paths(args: argparse.Namespace, settings: Settings) -> int:
    env = folders(args.env_file).env_file
    print(f"settings: {env.resolve()} ({'found' if env.is_file() else 'missing'})")
    print(f"data: {settings.data_dir.resolve()}")
    if settings.storage == "postgres":
        print(f"state: {server_place_shown(settings)}")
        return 0
    for name in discover():
        path = state_file(name, settings)
        print(
            f"  {name}: {path.resolve()} ({'found' if path.is_file() else 'none yet'})"
        )
        earlier = earlier_file(settings.data_dir, state_name(name, settings.instance))
        if earlier is not None:
            print(f"    a state file lies at {earlier.resolve()}: move it here")
    return 0
