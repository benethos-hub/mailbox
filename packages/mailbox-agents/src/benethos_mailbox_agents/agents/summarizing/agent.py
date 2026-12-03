"""``summarizing``: what does a mail say, and does it ask something of
the owner?

The model labels a message ``asks`` or ``informs``, with a quote the code
finds in the mail, and fills the fields of the form the settings name:
the card, a gist with what is asked, by when and for how much, or up to
three passages of the mail. Every value has a quote of its own, and a
field whose quote is not found is dropped. A short mail is labelled by
rules alone, with no call. Every decision gets the keyword, so a later
part of a chain can wait for it. See
docs/mailbox-agents/concept/agent-summarizing.md.
"""

from __future__ import annotations

from collections import Counter
from functools import cached_property

from ...contract import (
    Action,
    ActionRequest,
    Classifier,
    Context,
    Limits,
    Route,
    Shown,
    Trigger,
    load_prompt,
    waits_for,
)
from ...records import (
    DISCARD_ROLES,
    LABEL,
    OWN_ROLES,
    Decision,
    Event,
    Evidence,
    MailMessage,
)
from .baseline import baseline
from .schema import CARD, FIELDS, FORMS, LABELS, parts, render
from .thread import earlier

__all__ = ["PROMPT", "Summarizing"]

# The version of the prompts. The version a decision is stored under
# adds the form, the unit and the language: see prompt_of.
PROMPT = "v1"


def prompt_of(form: str, unit: str, language: str | None) -> str:
    """The version a decision is stored under: the prompt's, the form, the
    unit and the language when one is set, so a change of any of them is
    new work."""
    found = f"{PROMPT}-{form}-{unit}"
    if language:
        found += "-" + "-".join(language.casefold().split())
    return found


class Summarizing(Classifier):
    name = "summarizing"
    version = "1"
    description = "Sums up what a mail says and whether it asks something of the owner."
    # message.updated only while it waits for a keyword: select.
    triggers = Trigger(
        routes={"message.created": Route.DECIDE, "message.updated": Route.OBSERVE}
    )
    actions = frozenset({Action.ADD_KEYWORD})
    # The paragraph of the form text holds up to 600 characters. The
    # schema holds every other value and quote to 300.
    limits = Limits(
        model_calls_per_message=1, model_calls_per_day=2000, answer_text=600
    )
    default_keyword = "agent-summarized"
    report_labels = frozenset(LABELS)
    report_fields = frozenset(FIELDS)
    prompt_version = PROMPT

    def prepare(self) -> None:
        """The version a decision is stored under, from the settings."""
        self.prompt_version = prompt_of(
            self.settings.summarizing_form,
            self.settings.summarizing_unit,
            self.settings.summarizing_language,
        )

    @cached_property
    def system(self) -> str:
        form = self.settings.summarizing_form
        language = self.settings.summarizing_language
        fields = "\n".join(f"- `{name}`: {meaning}" for name, meaning in CARD.items())
        thread = ""
        if self.settings.summarizing_unit == "thread":
            thread = load_prompt(__package__ or "", "thread", PROMPT)
        return (
            (load_prompt(__package__ or "", form, PROMPT) + thread)
            .replace("{fields}", fields)
            .replace(
                "{language}",
                f"in {language}" if language else "in the language of the e-mail",
            )
        )

    # -- which mail -------------------------------------------------------------

    @property
    def waiting(self) -> tuple[str, ...]:
        """The keywords it waits for, as patterns. None: it takes every
        new mail of the inbox."""
        return tuple(self.settings.summarizing_keywords)

    def waits_for(self, keyword: str) -> bool:
        return waits_for(self.waiting, keyword)

    def select(self, event: Event) -> Route | None:
        """A new message on arrival. While it waits for keywords, a new
        message and an update as ones to observe."""
        if event.type == "message.created":
            return Route.OBSERVE if self.waiting else Route.DECIDE
        if event.type == "message.updated" and self.waiting:
            return Route.OBSERVE
        return None

    def decide_again(self, message: MailMessage) -> bool:
        """A message given a keyword it waits for."""
        return bool(self.waiting) and self.admit(message)

    def admit(self, message: MailMessage) -> bool:
        """A message in the inbox. While it waits for keywords, a message
        that carries one of them, wherever it lies, but none in the trash,
        junk, spam, drafts or sent mail."""
        if not self.waiting:
            return message.in_role("inbox")
        if not any(self.waits_for(k) for k in message.keywords):
            return False
        return not any(f.role in DISCARD_ROLES | OWN_ROLES for f in message.folders)

    # -- the decision -----------------------------------------------------------

    def baseline(self, message: MailMessage) -> Decision:
        return baseline(message)

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        """The model, once, for a text of at least the length the settings
        name, with the earlier mails of its thread for the unit thread. A
        shorter one is its own summary: the rules label it."""
        if len(message.text.strip()) < self.settings.summarizing_min_characters:
            return self.baseline(message)
        before: list[MailMessage] = []
        if self.settings.summarizing_unit == "thread":
            before = await earlier(message, context.reader)
        answer = await context.model.ask(
            system=self.system,
            content=render(message, before),
            evidence=parts(message, before),
            schema=FORMS[self.settings.summarizing_form],
        )
        evidence = [Evidence(field=LABEL, value=answer.label, quote=answer.quote)]
        fields: dict[str, str] = {}
        for name, value, quote in answer.found():
            fields[name] = value
            evidence.append(Evidence(field=name, value=value, quote=quote))
        return Decision(
            label=answer.label,
            source="model",
            fields=fields,
            evidence=tuple(evidence),
        )

    def summarize(self, shown: list[Shown]) -> list[str]:
        """Per label, how many messages, and how many of them with a
        field kept. Counts only, nothing of a mail."""
        labels: Counter[str] = Counter()
        filled: Counter[str] = Counter()
        for item in shown:
            label = item.decision.label
            if label not in LABELS or not item.decision.actionable:
                continue
            labels[label] += 1
            if item.decision.fields:
                filled[label] += 1
        if not labels:
            return []
        return ["summaries:"] + [
            f"  {label}: {labels[label]}, {filled[label]} with fields"
            for label in LABELS
            if labels[label]
        ]

    async def effect(
        self, decision: Decision, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        """The keyword after every decision, so a later part can wait for
        it."""
        if decision.label not in LABELS:
            return []
        return [
            ActionRequest(
                Action.ADD_KEYWORD, message.ref, keyword=self.keyword, why="summarized"
            )
        ]
