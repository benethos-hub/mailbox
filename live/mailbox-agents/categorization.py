"""The live check of the agent categorization, against the test account of
containers/live/mailbox-agents/. It WRITES to that account and puts the mail back.

    sh containers/live/mailbox-agents/setup.sh          # once, in a shell with Docker
    uv run python live/mailbox-agents/categorization.py
        [--env-file containers/live/mailbox-agents/secrets/agent.env]

It runs ``categorization`` over the mail of the last weeks with the list
containers/live/mailbox-agents/categorization.json, each time with a
state file in a folder of its own: first in ``shadow``, which must
change nothing in the mailbox, then in ``full``, which sets the keyword
of each group not held and the keyword of the second dimension of the
list on the mail of two groups. ``categorization`` moves no mail, so no
message may leave its folder and no folder may be made. Then it takes
the keywords off again. Each check says ok or FAILED, and the exit code
is 1 if one failed. Never point it at an account that is not a test
account.

The list has groups with a topic, so each run asks the model of the
settings once for every message no sender rule settles. The keywords by
a sender rule are code and checked exactly. What the model chooses is
not: the check says how many messages got the keyword of a group chosen
by its topic, against the gold labels of mail_gold.py. How well the model
chooses is measured by ``eval``.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from agents_common import (  # beside this script
    Snapshot,
    categorization_keywords,
    connect_mailbox,
    inbox_snapshot,
    mail_gold,
    parse_settings,
    put_back,
    run_checks,
    snapshot,
    sort_test_account,
)

from benethos_mailbox_agents.contract import Action
from benethos_mailbox_agents.settings import Settings
from benethos_mailbox_agents.sources.mailbox import Mailbox
from benethos_mailbox_agents.store import ActionRow

# What the sender rules of the list make of the invented mail of
# containers/live/mailbox-agents/mail.py: the groups and their keywords.
BY_SENDER = {
    "CloudHost": ("agent-partner-cloudhost", 3),
    "Telco": ("agent-partner-telco", 1),
}
HELD = {"Paperworks": ("agent-partner-paperworks", 2)}
# The keyword of the second dimension of the list, by sender alone after
# the first, and how many messages carry it: those of CloudHost and Telco.
BILLING = ("agent-billing", 4)
# The groups chosen by their topic and their keywords.
BY_TOPIC = {
    "Project Harbor": "agent-project-harbor",
    "Project Lighthouse": "agent-project-lighthouse",
    "Applications": "agent-applications",
}
# How many messages of mail.py belong to the groups chosen by their topic.
TO_CHOOSE = sum(
    1
    for labels in mail_gold.GOLD.values()
    if labels.get("categorization", ("",))[0] in BY_TOPIC
)


@dataclass
class Live:
    settings: Settings
    mailbox: Mailbox
    before: Snapshot = field(default_factory=dict)
    folders_before: set[str] = field(default_factory=set)
    # Set once the mail is back, not before: a put back cut off half way
    # is done again on the way out.
    put_back_done: bool = False

    @property
    def account(self) -> str:
        return self.settings.accounts[0]

    @property
    def keywords(self) -> tuple[str, ...]:
        """Every keyword categorization sets with the list of the live setup."""
        return categorization_keywords(self.settings)

    async def sort(
        self, stage: str, folder: Path
    ) -> tuple[list[ActionRow], Counter[str]]:
        return await sort_test_account(self.settings, self.mailbox, stage, folder)

    async def folders(self) -> set[str]:
        found = await self.mailbox.folders(self.account, fresh=True)
        return {f.path for f in found.values()}


def _only_keywords(actions: list[ActionRow]) -> None:
    others = {a.action for a in actions} - {Action.ADD_KEYWORD.value}
    if others:
        raise AssertionError(f"actions other than a keyword: {sorted(others)}")


async def before(live: Live) -> str:
    live.before = await inbox_snapshot(live.mailbox, live.settings)
    live.folders_before = await live.folders()
    return f"{len(live.before)} messages in the inbox"


async def shadow(live: Live) -> str:
    with tempfile.TemporaryDirectory() as folder:
        actions, labels = await live.sort("shadow", Path(folder))
    for name, (_, count) in {**BY_SENDER, **HELD}.items():
        if labels[name] != count:
            raise AssertionError(f"{labels[name]} messages of {name}, {count} expected")
    by_topic = {name: labels[name] for name in BY_TOPIC if labels[name]}
    _only_keywords(actions)
    if any(a.executed for a in actions):
        raise AssertionError("an action was carried out in shadow")
    after = await inbox_snapshot(live.mailbox, live.settings)
    if after != live.before or await live.folders() != live.folders_before:
        raise AssertionError("the mailbox changed in shadow")
    return (
        f"{sum(labels.values())} decided, by topic {by_topic or 'none'}, "
        f"{len(actions)} keywords recorded, nothing changed"
    )


async def full(live: Live) -> str:
    with tempfile.TemporaryDirectory() as folder:
        actions, _ = await live.sort("full", Path(folder))
    _only_keywords(actions)
    if await live.folders() != live.folders_before:
        raise AssertionError("a folder was made")
    after = await snapshot(live.mailbox, live.before)
    moved = sum(after[ref][0] != was[0] for ref, was in live.before.items())
    if moved:
        raise AssertionError(f"{moved} messages left their folder")
    carried: Counter[str] = Counter()
    for _, found in after.values():
        carried.update({k.casefold() for k in found})
    for name, (keyword, count) in BY_SENDER.items():
        if carried[keyword] != count:
            raise AssertionError(
                f"{carried[keyword]} messages of {name} with its keyword, "
                f"{count} expected"
            )
    for name, (keyword, _) in HELD.items():
        if carried[keyword]:
            raise AssertionError(f"the keyword of the held group {name} was set")
    if carried[BILLING[0]] != BILLING[1]:
        raise AssertionError(
            f"{carried[BILLING[0]]} messages with {BILLING[0]}, {BILLING[1]} expected"
        )
    by_topic = sum(carried[keyword] for keyword in BY_TOPIC.values())
    set_count = sum(a.executed for a in actions)
    return (
        f"{set_count} keywords set, {by_topic} by topic ({TO_CHOOSE} by the "
        f"gold labels), {sum(c for _, c in HELD.values())} held, nothing moved"
    )


async def put_back_check(live: Live) -> str:
    moved = await put_back(live.mailbox, live.before, *live.keywords)
    live.put_back_done = True
    if moved:
        raise AssertionError(f"{moved} messages had to be moved back")
    after = await snapshot(live.mailbox, live.before)
    if after != live.before:
        changed = sum(after.get(ref) != was for ref, was in live.before.items())
        raise AssertionError(f"{changed} messages are not as they were")
    return "the keywords off"


CHECKS: list[tuple[str, Callable[[Live], Awaitable[str]]]] = [
    ("the inbox before", before),
    ("categorization in shadow", shadow),
    ("categorization in full", full),
    ("the mail put back", put_back_check),
]


async def run(settings: Settings) -> int:
    async with connect_mailbox(settings) as mailbox:
        live = Live(settings, mailbox)
        try:
            failed = await run_checks(live, CHECKS, stop=True)
        finally:
            # A check that failed or a run cut short leaves no keyword set.
            if not live.put_back_done:
                moved = await put_back(live.mailbox, live.before, *live.keywords)
                if moved:
                    print(f"         {moved} messages back in the inbox")
    return 1 if failed else 0


if __name__ == "__main__":
    found = parse_settings("categorization", "The live check of categorization.")
    sys.exit(asyncio.run(run(found)))
