"""``categorization``: which category of its list does a message belong to,
in each dimension of the list, and what follows from it?

A list names one or more dimensions, each with its categories, and runs
them in order, a later one only after the categories of an earlier one
its ``when`` names. A dimension finds its category by the sender rules in
code first. A model is asked only for a message no rule settles, and only
when a category has a topic or a recognizer that asks one: it chooses
among the categories with a quote the code looks up in the mail (decided
2026-11-24). What follows from a category is named in its ``then``: a
keyword of the list (decided 2026-11-25). It moves no mail since
2026-12-03: the actor ``filing`` moves mail by these keywords. A category
that is held has its keywords recorded only, whatever the stage. With
``mark_done`` the agent sets its own keyword after every decision, so a
message it sorted is known as such also to a later instance, a person and
a state file made anew. The category is looked up again when the agent acts,
against the list as it is then: by its sender, so a sender added since
reaches older mail through ``backfill``, or by its name, for a category the
model chose. A list of groups alone, the form before the chain, is one
dimension. See docs/mailbox-agents/concept/agent-categorization.md.
"""

from __future__ import annotations

from functools import cached_property

from ...contract import (
    Action,
    ActionRequest,
    Agent,
    Classifier,
    Context,
    Limits,
    Placed,
    Route,
    Shown,
    TracePart,
    Trigger,
)
from ...errors import ConfigError
from ...records import DISCARD_ROLES, Decision, FolderRef, MailMessage
from ...settings import PREFIX
from .alike import Alike, ChainExemplars
from .alone import alone
from .dimensions import Chain
from .groups import NONE
from .lists import Listed, load_chain, used
from .plan import (
    decide,
    decide_by_rules,
    found_in,
    refreshed,
    requests_for,
)
from .recognizers import PROMPT, VERSION
from .summary import candidates, fates, likeness, parts_of

__all__ = ["NONE", "PROMPT", "Categorization"]


class Categorization(Classifier):
    name = "categorization"
    version = VERSION
    description = (
        "Sorts mail into the categories of its list, one dimension after "
        "another, by its sender or by what it says, and marks it with the "
        "keywords each category says."
    )
    # A new message on arrival. A list that waits for a keyword is shown
    # updates and new mail as ones to observe besides: Agent.select.
    triggers = Trigger(routes={"message.created": Route.DECIDE})
    actions = frozenset({Action.ADD_KEYWORD})
    # Two recognizers of a list may ask the model, each once. A dimension
    # with alike embeds the mail once.
    limits = Limits(
        model_calls_per_message=2,
        model_calls_per_day=2000,
        embeddings_per_day=20000,
    )
    # Each mail is decided by itself and the model: several may be decided
    # at once.
    decides_alone = True
    requires = ("categorization_file",)
    # No $ in front: IMAP registers such keywords with meanings, as $Junk.
    default_keyword = "agent-categorized"
    # A category's name is the owner's own text: an evaluation report shows
    # it as label-<n>.
    report_labels = frozenset({NONE})

    # -- what it reads besides its settings -----------------------------------

    def prepare(self) -> None:
        """Read the list now, so a wrong one stops the start. A list with
        ``alike`` needs an embedding model, and keeps the examples of the
        model's decisions."""
        if any(Alike().applies(d) for d in self.chain.dimensions):
            if not self.settings.embedding_model:
                raise ConfigError(
                    f"the categorization list names alike: {PREFIX}EMBEDDING_MODEL "
                    "is not set"
                )
            self.exemplars = ChainExemplars(self.chain)

    def waiting(self) -> tuple[str, ...]:
        return tuple(self.chain.on.keywords)

    @cached_property
    def listed(self) -> Listed:
        """The list, read once."""
        path = self.settings.categorization_file
        if path is None:
            raise ConfigError(f"{PREFIX}CATEGORIZATION_FILE is not set")
        return load_chain(path)

    @property
    def prompt_version(self) -> str:
        """The version of the prompt and a digest of the list, so a changed
        list is new work and each message is decided anew under it (decided
        2026-11-18). A topic is part of the prompt the model reads."""
        return f"{PROMPT}-{self.listed.version}"

    def alone(self, part: str) -> Agent:
        """A recognizer scored alone, such as ``invoice``, in its own space
        (decided 2026-11-25)."""
        return alone(part, self)

    @property
    def chain(self) -> Chain:
        return self.listed.chain

    def asks_model(self) -> bool:
        """Only when a recognizer of the list asks the model."""
        return any(
            recognizer.asks_model(dimension)
            for recognizer in used(self.chain)
            for dimension in self.chain.dimensions
            if recognizer.applies(dimension)
        )

    def checks_senders(self) -> bool:
        """Whether a category asks for a passed sender check."""
        return any(
            category.sender_check == "required"
            for dimension in self.chain.dimensions
            for category in dimension.categories
        )

    def keywords(self) -> frozenset[str]:
        """Every keyword the list sets in ``then`` (decided 2026-11-25), and
        its own keyword with ``mark_done``, the one case it sets it."""
        own = frozenset({self.keyword}) if self.chain.mark_done else frozenset()
        return own | self.chain.keywords()

    def trace_parts(self, decision: Decision) -> list[TracePart]:
        """A part for each dimension that ran: its name, how its category
        was found, the category as ``label-<n>`` by its place in the list,
        and whether its quote was found. Never the name of a category."""
        return parts_of(self.chain, decision)

    def backfill_folder(self, folder: FolderRef) -> bool:
        """A folder without a role, when the list takes up mail that
        arrives there."""
        return self.chain.on.arrival == "folders" and folder.role is None

    # -- the contract -------------------------------------------------------------

    def takes_arrivals(self) -> bool:
        """With ``on.arrival`` a new message as it arrives, beside the
        keywords the list waits for. A message given one of them since is
        decided again, and the executor takes only what is not there yet
        (decided 2026-11-25)."""
        return self.chain.on.arrival is not None

    def refresh(self, stored: Decision, message: MailMessage) -> Decision:
        """What code decides worked out anew, what the model answered as
        stored."""
        return refreshed(self.chain, stored, message)

    def _waited_for(self, message: MailMessage) -> bool:
        return any(self.chain.on.waits_for(k) for k in message.keywords)

    def admit(self, message: MailMessage) -> bool:
        """A message in the inbox the agent has not decided before: one that
        carries its own keyword was decided already. With
        ``on.arrival`` ``folders`` also one in a folder without a role.
        With ``on.keywords`` one that carries a keyword the list waits for,
        its own keyword or not, but none in the trash, junk or spam."""
        if self._waited_for(message):
            return not any(f.role in DISCARD_ROLES for f in message.folders)
        if self.chain.on.arrival is None or message.has_keyword(self.keyword):
            return False
        if message.in_role("inbox"):
            return True
        return self.chain.on.arrival == "folders" and any(
            folder.role is None for folder in message.folders
        )

    def baseline(self, message: MailMessage) -> Decision:
        return decide_by_rules(self.chain, message)

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        """The sender rules where they settle it, with no call. Else the
        model, once per recognizer that asks it, among the categories to
        choose from."""
        return await decide(self.chain, message, context)

    async def effect(
        self, decision: Decision, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        # The categories as the list says now, not as it said at the decision.
        found = found_in(self.chain, decision, message)
        return requests_for(
            found, Placed.of(message), self.keyword, mark_done=self.chain.mark_done
        )

    def summarize(self, shown: list[Shown]) -> list[str]:
        """Per dimension and category what became of its messages, the
        senders in no category of the first dimension that wrote most often,
        as candidates for the list, and the senders left alone because two
        categories name them alike. With ``alike``, what earlier decisions
        found and how often the model agreed with them."""
        return (
            fates(self.chain, shown) + likeness(self.chain, shown) + candidates(shown)
        )
