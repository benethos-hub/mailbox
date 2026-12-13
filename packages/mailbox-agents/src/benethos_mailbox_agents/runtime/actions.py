"""The action executor: the runtime's lock on what an agent may do.

An agent asks, this module decides. It carries out only an action the
agent declared, a keyword only if it is the agent's own, a folder path
only of names between slashes, a move only into a folder that exists and
is not the trash, junk or spam, nor below them, and makes only a folder
the agent may make, below a folder that exists and not below those three,
nor one whose name exists in another case. A message in one of them, or
in a folder below one, is left alone. What the stage allows is carried
out, the rest is recorded as what would have been done, and so is an
action the agent asks to be held, once per message and stage. Every
action records what was there before, so it can be taken back. An action
whose result is already there is not taken again, and a message the agent
moved once is not moved again, so one the owner moved back stays, and no
folder is made for its move. After a refused move, folder or send, the
rest of the message's actions are not taken, and after one recorded only,
the rest are recorded only. What differs between the actions stands in
their records, :mod:`.kinds`. See docs/mailbox-agents/concept/agent-contract.md,
docs/mailbox-agents/concept/runtime.md and docs/mailbox-agents/concept/safety.md.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from datetime import datetime

from ..contract import STAGE_ALLOWS, Action, ActionRequest, Agent, HeldFor
from ..errors import (
    ActionRefusedError,
    MailboxAgentError,
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)
from ..logbook import actions, record
from ..records import MailMessage, MessageRef
from ..store import Store
from ..telemetry import NO_SPANS, Spans
from . import handovers, moves, places, sends
from .kinds import KINDS, Ground, Kind
from .metrics import Metrics
from .outcomes import Outcome, Plan
from .places import FORBIDDEN_ROLES
from .writer import Writer

__all__ = [
    "FORBIDDEN_ROLES",
    "Executor",
    "Outcome",
]


class _DiscardedError(Exception):
    """The message lies in the trash, junk or spam, where the owner put
    it: no action of an agent is taken there."""


class Executor:
    """Carries out the actions of one agent, in its stage."""

    def __init__(
        self,
        *,
        agent: Agent,
        store: Store,
        mailbox: Writer,
        now: Callable[[], datetime],
        metrics: Metrics | None = None,
        spans: Spans = NO_SPANS,
        handing: handovers.Handing | None = None,
    ) -> None:
        self.metrics = metrics or Metrics(
            agent.name, agent.version, agent.settings.stage, agent.instance or ""
        )
        self.spans = spans
        self.agent = agent
        self.stage = agent.settings.stage
        self._store = store
        self._mailbox = mailbox
        self._ground = Ground(agent, store, mailbox, now, handing)

    async def __call__(self, requests: list[ActionRequest]) -> list[Outcome]:
        """Take the actions of one message in order. Answers what became of
        each, in the order of ``requests``, up to the last one handled.

        After a refused folder or move, those after it are not taken and
        have no outcome: an action asked after a move, such as a keyword
        that says the message was moved, must not stand without it. After
        a folder or move recorded only, by the stage or held, those after
        it are recorded only too, as if held, for the same reason. For a
        message the agent moved before, the folders made for its move are
        skipped: the move will be refused, and an empty folder would stay.
        A message that is gone is logged and raised as MessageGoneError, so
        the caller ends it as gone, whatever was taken before.

        Before a folder or a move, the account's folders are read anew, so
        a folder the owner deleted or renamed since is made again, not
        taken as there."""
        self._ground.recorded_folders.clear()
        await self._read_folders(requests)
        moved = {
            request.ref
            for request in requests
            if request.action is Action.MOVE_TO_FOLDER
            and moves.moved_before(self._store, request.ref)
        }
        outcomes: list[Outcome] = []
        # The messages a folder action was recorded for and not taken.
        recorded: set[MessageRef] = set()
        for request in requests:
            if request.action is Action.CREATE_FOLDER and request.ref in moved:
                outcomes.append(Outcome.SKIPPED)
                continue
            held = request.ref in recorded and not request.held
            # The action by its name and its code, never its folder or
            # keyword: those are the owner's text.
            with self.spans.span(
                "action",
                action=request.action.value,
                reason=request.why,
                stage=self.stage,
                held=held or request.held,
            ) as span:
                outcome = await self._run(
                    replace(request, held=True) if held else request
                )
                span.set("outcome", outcome.value)
            outcomes.append(outcome)
            if KINDS[request.action].gate:
                if outcome in (Outcome.REFUSED, Outcome.DISCARDED, Outcome.SKIPPED):
                    break
                if outcome is Outcome.RECORDED:
                    recorded.add(request.ref)
        return outcomes

    async def _read_folders(self, requests: list[ActionRequest]) -> None:
        """Read the folders of each account anew that a folder or a move
        of ``requests`` is in. A refusal is left to the action that needs
        the folders, which is refused with it."""
        accounts = dict.fromkeys(
            request.ref.account_id
            for request in requests
            if KINDS[request.action].folders
        )
        for account in accounts:
            with suppress(MailboxRefusedError):
                await self._mailbox.folders(account, fresh=True)

    async def _run(self, request: ActionRequest) -> Outcome:
        """Take one action, or record it. Answers what became of it.

        The action is recorded with what was there before, and only then
        taken, so a crash between the two leaves what is needed to take it
        back. One recorded and not taken in this stage before is not
        recorded again: it answers ``RECORDED`` without a row or a log
        line, so the tick still notes its keyword as recorded, not as set.
        A refused action is logged and not recorded, whether the
        executor or the mailbox service refused it, the write itself
        included. A message that is gone is raised after it is logged, and
        so is a mailbox service that is away, to the loop.
        """
        kind = KINDS[request.action]
        try:
            self._admissible(request, kind)
            message = await self._mailbox.message(request.ref)
            planned = await self._plan(request, message, kind)
        except (ActionRefusedError, MailboxRefusedError) as exc:
            return self._refused(request, exc)
        except (moves.OwnersChoiceError, _DiscardedError, sends.NotSentError) as exc:
            return self._settled(request, exc)
        except handovers.NotHandedError:
            return Outcome.SKIPPED
        if planned is None:
            return Outcome.PRESENT
        executed = (
            request.action in STAGE_ALLOWS[self.stage]
            and not request.held
            and not planned.record_only
        )
        argument, target = planned.argument, planned.target
        before = await self._before(request, kind, argument, executed=executed)
        if before is not None:
            return before
        recorded = self._store.add_action(
            request.ref,
            action=request.action.value,
            argument=argument,
            before=planned.before,
            stage=self.stage,
            executed=False,
            now=self._ground.now(),
            held=None if executed else _held_for(request),
        )
        if executed:
            return await self._take(request, kind, target, recorded, message)
        if kind.records_folder:
            self._ground.recorded_folders.add((request.ref.account_id, argument))
        return self._counted(request, executed)

    async def _take(
        self,
        request: ActionRequest,
        kind: Kind,
        target: str,
        recorded: int,
        message: MailMessage,
    ) -> Outcome:
        """Take the action recorded as ``recorded``: by its record where it
        names how, as a hand-over through the gateway, any other through
        the mailbox service."""
        if kind.take is not None:
            outcome = await kind.take(self._ground, request, recorded, message)
            if outcome is not Outcome.DONE:
                return outcome
            return self._counted(request, executed=True)
        if kind.write is None:  # never: a kind without its own take writes
            raise ActionRefusedError("the action names no way to take it")
        try:
            made = await kind.write(self._ground, request, target)
        except MailboxRefusedError as exc:
            self._store.drop_action(recorded)
            return self._refused(request, await self._folder_gone(request, exc))
        except MailboxUnavailableError:
            await self._settle(request, kind, target, recorded)
            raise
        self._store.mark_action_executed(recorded, made)
        return self._counted(request, executed=True)

    def _counted(self, request: ActionRequest, executed: bool) -> Outcome:
        """Count the action and log it as taken or recorded."""
        self.metrics.action(request.action.value, executed)
        done = actions.Done if executed else actions.Recorded
        record(
            done(
                agent=self.agent.label,
                message_id=request.ref.message_id,
                action=request.action.value,
                stage=self.stage,
                reason=request.why,
            )
        )
        return Outcome.DONE if executed else Outcome.RECORDED

    async def _folder_gone(
        self, request: ActionRequest, exc: MailboxRefusedError
    ) -> ActionRefusedError | MailboxRefusedError:
        """The refusal of a write, as it counts. The service answers a move
        to a folder deleted or renamed since it was read, and a folder
        made below one, as it answers a message that is gone (measured
        2026-11-18). So after a folder or a move answered so, the message
        is asked for again: when it answers, the folder is gone and the
        action is refused, and the message is not ended as gone."""
        if not isinstance(exc, MessageGoneError):
            return exc
        if not KINDS[request.action].folders:
            return exc
        try:
            await self._mailbox.message(request.ref)
        except MessageGoneError:
            return exc
        return ActionRefusedError("the folder is not there any more")

    def _refused(
        self, request: ActionRequest, exc: ActionRefusedError | MailboxRefusedError
    ) -> Outcome:
        """Log the refusal and count it. Answers ``REFUSED``, and raises the
        error again when the message is not there any more."""
        self._log_refused(request, exc)
        self.metrics.step_failed(exc.code)
        if isinstance(exc, MessageGoneError):
            raise exc
        return Outcome.REFUSED

    def _settled(
        self,
        request: ActionRequest,
        exc: moves.OwnersChoiceError | _DiscardedError | sends.NotSentError,
    ) -> Outcome:
        """An action the owner's choice settles, not refused: no failure
        counted. A move asked again of a message moved once is not taken,
        without a warning, as an update that asks for it comes with every
        change, and neither is the send of a draft the agent did not make in
        ``full``, nor one of a send that ended unknown. An action on a message
        in the trash, junk or spam is logged as refused, and the caller notes it
        so it is not asked again."""
        if isinstance(exc, sends.NotSentError):
            if exc.log:
                message_id = request.ref.message_id
                record(actions.NotSent(agent=self.agent.label, message_id=message_id))
            return Outcome.SKIPPED
        if isinstance(exc, moves.OwnersChoiceError):
            record(
                actions.Kept(agent=self.agent.label, message_id=request.ref.message_id)
            )
            return Outcome.SKIPPED
        self._log_refused(
            request, ActionRefusedError("the message is in the trash, junk or spam")
        )
        return Outcome.DISCARDED

    def _log_refused(
        self, request: ActionRequest, exc: ActionRefusedError | MailboxRefusedError
    ) -> None:
        record(
            actions.Refused(
                agent=self.agent.label,
                message_id=request.ref.message_id,
                action=request.action.value,
                error=exc,
            )
        )

    def _admissible(self, request: ActionRequest, kind: Kind) -> None:
        """Refuse an action the agent did not declare, one on an account it
        does not work on, and one its record refuses."""
        if request.action not in self.agent.actions:
            raise ActionRefusedError(
                f"{self.agent.name} did not declare {request.action}"
            )
        accounts = self.agent.settings.accounts
        if accounts and request.ref.account_id not in accounts:
            raise ActionRefusedError("the account is not one the agent works on")
        kind.admissible(self._ground, request)

    async def _plan(
        self, request: ActionRequest, message: MailMessage, kind: Kind
    ) -> Plan | None:
        """What to record and the target, or None when the result is
        already there."""
        if await places.in_forbidden(self._mailbox, request.ref.account_id, message):
            raise _DiscardedError
        allowed = request.action in STAGE_ALLOWS[self.stage] and not request.held
        return await kind.plan(self._ground, request, message, allowed)

    async def _before(
        self, request: ActionRequest, kind: Kind, argument: str, *, executed: bool
    ) -> Outcome | None:
        """What became of the action in an earlier pass, when that settles
        it: a forward drafted after all, or the same action recorded."""
        if executed:
            return await self._drafting(request, kind)
        if not self._recorded_before(request, argument):
            return None
        if kind.records_folder:
            self._ground.recorded_folders.add((request.ref.account_id, argument))
        return Outcome.RECORDED

    async def _drafting(self, request: ActionRequest, kind: Kind) -> Outcome | None:
        """What its record finds of an action about to be taken: a forward
        whose answer was lost lies among the drafts, a send whose answer
        was lost, a hand-over whose call did not end. Refused past the
        actions of the day. One sent again is counted and logged as taken,
        and stays present."""
        if kind.before is None:
            return None
        try:
            outcome = await kind.before(self._ground, request)
        except (ActionRefusedError, MailboxRefusedError) as exc:
            return self._refused(request, exc)
        if outcome is Outcome.PRESENT and kind.present_counts:
            self._counted(request, executed=True)
        return outcome

    def _recorded_before(self, request: ActionRequest, argument: str) -> bool:
        """Whether the same action is recorded for the message already, in
        this stage and not taken: then it is not recorded again, so a
        ``backfill`` run again adds no row (decided 2026-11-18)."""
        return any(
            row.action == request.action.value
            and row.argument == argument
            and row.stage == self.stage
            and not row.executed
            for row in self._store.actions(request.ref)
        )

    async def _settle(
        self, request: ActionRequest, kind: Kind, target: str, recorded: int
    ) -> None:
        """After a write whose answer did not come: mark the action taken
        when its result is there, and drop it when not, so a move that
        went through counts as one. When the service cannot tell either,
        the action stays recorded and not taken, with what was before."""
        if kind.reached is None:
            return
        try:
            made, reached = await kind.reached(self._ground, request, target)
        except MailboxAgentError:
            return
        if reached:
            self._store.mark_action_executed(recorded, made)
        else:
            self._store.drop_action(recorded)


def _held_for(request: ActionRequest) -> HeldFor:
    """Why an action is recorded only: the reason its agent named, else
    the stage, of the agent or of a folder recorded only before it."""
    if request.held and request.held_for is not None:
        return request.held_for
    return "stage"
