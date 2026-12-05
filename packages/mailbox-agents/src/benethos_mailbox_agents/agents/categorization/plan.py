"""The chain at work on one message: its dimensions in order, then what
follows from the categories found.

Each dimension runs when its ``when`` holds, its recognizers without a
model first. The decision holds the category of the first dimension as
its label and those of the others as fields, each with its evidence, so
the check of the runtime drops a field whose quote it does not find and
refuses a label whose quote it does not find. The details of the first
dimension stand under their own keys, those of the others under
``<dimension>.<key>``.

What follows is put together from the categories that stand after the
check: the keywords of ``then``, and with ``mark_done`` the agent's own
keyword after them. ``categorization`` moves no mail since 2026-12-03: the
actor ``filing`` moves it by these keywords. See
docs/mailbox-agents/concept/agent-categorization.md.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ...contract import Action, ActionRequest, Context, Placed
from ...records import LABEL, Decision, Evidence, MailMessage
from .actions import ACTIONS, ChainAction, held_by_stage
from .alike import ALIKE
from .dimensions import Category, Chain, Dimension, Step
from .groups import NONE
from .recognizers import RECOGNIZERS, Choice

__all__ = [
    "BY_CODE",
    "Found",
    "classify",
    "classify_rules",
    "decide",
    "decide_by_rules",
    "found_in",
    "key",
    "requests_for",
    "to_decision",
]

# The matches that are code: a category so found was not the model's
# choice. ``alike`` took the choice of earlier decisions of the model.
BY_CODE = frozenset({"group", "none", "ambiguous", "keyword", "invoice_rules", ALIKE})


def key(index: int, dimension: Dimension, name: str) -> str:
    """The key of a detail of a dimension: its own for the first, under
    the dimension's name for the others."""
    return name if index == 0 else f"{dimension.name}.{name}"


def _runs(dimension: Dimension, chosen: dict[str, str]) -> bool:
    """Whether ``when`` holds for the categories ``chosen`` so far."""
    return all(chosen.get(name) in allowed for name, allowed in dimension.when.items())


def classify_rules(dimension: Dimension, message: MailMessage) -> Choice:
    """The answer of the recognizers without a model: the first that
    settles it, else the first that answered."""
    first: Choice | None = None
    for recognizer in RECOGNIZERS.values():
        if recognizer.asks_model(dimension) or not recognizer.applies(dimension):
            continue
        found = recognizer.baseline(dimension, message)
        if found is None:
            continue
        if found.settled:
            return found
        first = first or found
    return first or Choice(NONE, {"match": "none"}, settled=False)


async def classify(
    dimension: Dimension, message: MailMessage, context: Context
) -> Choice:
    """The answer by rules where they settle it, else by the recognizers
    that answer in ``decide``, in their order, until one names a category.
    One that settled the dimension in place of another, as ``alike`` for
    ``topic``, spares that one its call. The details of an answer that
    settles nothing, as what ``alike`` found for a mail the model decides
    all the same, go along with the answer that stands."""
    found = classify_rules(dimension, message)
    if found.category != NONE:
        return found
    aside: dict[str, str] = {}
    answered: set[str] = set()
    for recognizer in RECOGNIZERS.values():
        if recognizer.name in answered or not (
            recognizer.applies(dimension) and recognizer.decides(dimension)
        ):
            continue
        said = await recognizer.decide(dimension, message, context)
        if said is None:
            continue
        if not said.settled:
            aside.update(said.details)
            continue
        found = said
        if recognizer.stands_for is not None:
            answered.add(recognizer.stands_for)
        if said.category != NONE:
            break
    if aside:
        found = replace(found, details={**found.details, **aside})
    return found


def _stored(decision: Decision, index: int, dimension: Dimension) -> Choice | None:
    """The answer the model gave for ``dimension`` in ``decision``, or
    earlier decisions of the model, None when it was not answered or the
    check dropped it."""
    name = decision.label if index == 0 else decision.fields.get(dimension.name)
    if name is None:
        return None
    if index == 0:
        details = {k: v for k, v in decision.details.items() if "." not in k}
    else:
        prefix = f"{dimension.name}."
        details = {
            k.removeprefix(prefix): v
            for k, v in decision.details.items()
            if k.startswith(prefix)
        }
    field = LABEL if index == 0 else dimension.name
    quote = next((e.quote for e in decision.evidence if e.field == field), None)
    by_model = details.get("match") != ALIKE
    return Choice(name, details, quote=quote or None, by_model=by_model)


def decide_by_rules(chain: Chain, message: MailMessage) -> Decision:
    """The decision of the chain without a model: each dimension whose
    ``when`` holds for the categories chosen before it, answered by its
    rules."""
    chosen: dict[str, str] = {}
    choices: list[Choice | None] = []
    for dimension in chain.dimensions:
        if not _runs(dimension, chosen):
            choices.append(None)
            continue
        found = classify_rules(dimension, message)
        chosen[dimension.name] = found.category
        choices.append(found)
    return to_decision(chain, choices)


async def decide(chain: Chain, message: MailMessage, context: Context) -> Decision:
    """The decision of the chain: for each dimension that runs, the rules
    where they settle it, with no call, else the model, once per recognizer
    that asks it, among the categories to choose from."""
    chosen: dict[str, str] = {}
    choices: list[Choice | None] = []
    for dimension in chain.dimensions:
        if not _runs(dimension, chosen):
            choices.append(None)
            continue
        found = await classify(dimension, message, context)
        chosen[dimension.name] = found.category
        choices.append(found)
    return to_decision(chain, choices)


def refreshed(chain: Chain, stored: Decision, message: MailMessage) -> Decision:
    """``stored`` as it holds for ``message`` now: the dimensions code
    decides worked out anew, such as a keyword a person set since, those
    the model or earlier decisions of it answered taken as stored, with no
    new call. A dimension the
    model did not answer before and that runs now stays without a
    category. A refused decision stays as it was (decided 2026-11-25)."""
    if not stored.actionable:
        return stored
    chosen: dict[str, str] = {}
    choices: list[Choice | None] = []
    for index, dimension in enumerate(chain.dimensions):
        if not _runs(dimension, chosen):
            choices.append(None)
            continue
        match = stored.details.get(key(index, dimension, "match"))
        # The model's answer, and the one of earlier decisions of the
        # model, are taken as stored.
        by_model = match is not None and (
            match not in BY_CODE
            or match == ALIKE
            or key(index, dimension, "among") in stored.details
        )
        found = (
            _stored(stored, index, dimension)
            if by_model
            else classify_rules(dimension, message)
        )
        if found is None and not by_model:
            found = classify_rules(dimension, message)
        if found is not None:
            chosen[dimension.name] = found.category
        choices.append(found)
    fresh = to_decision(chain, choices)
    # A quote of the model was found by the check before: it stays found.
    checked = {e.field: e.found for e in stored.evidence}
    evidence = tuple(
        e.model_copy(update={"found": checked.get(e.field, e.found)})
        for e in fresh.evidence
    )
    return fresh.model_copy(update={"evidence": evidence})


def to_decision(chain: Chain, choices: list[Choice | None]) -> Decision:
    """The decision of the chain from the answer of each dimension, None
    for one that did not run."""
    source = "model" if any(c is not None and c.by_model for c in choices) else None
    fields: dict[str, str] = {}
    evidence: list[Evidence] = []
    details: dict[str, str] = {}
    label = NONE
    for index, (dimension, choice) in enumerate(
        zip(chain.dimensions, choices, strict=True)
    ):
        if choice is None:
            continue
        name = LABEL if index == 0 else dimension.name
        if index == 0:
            label = choice.category
        else:
            fields[name] = choice.category
        details.update({key(index, dimension, k): v for k, v in choice.details.items()})
        if source is not None:
            # A quote of the model is looked up by the check. Code found the
            # rest, or the model said none: no quote, found from the start.
            checked = (
                choice.by_model and choice.quote is not None and choice.category != NONE
            )
            evidence.append(
                Evidence(
                    field=name,
                    value=choice.category,
                    quote=(choice.quote or "") if checked else "",
                    found=None if checked else True,
                )
            )
    return Decision(
        label=label,
        source="model" if source else "baseline",
        fields=fields,
        evidence=tuple(evidence),
        details=details,
    )


@dataclass(frozen=True)
class Found:
    """A category that stands after the check, with its dimension and
    whether the model chose it."""

    index: int
    dimension: Dimension
    category: Category
    by_model: bool


def found_in(
    chain: Chain, decision: Decision, message: MailMessage | None = None
) -> list[Found]:
    """The categories of ``decision`` that stand, as the list says now: a
    category the sender rules chose is looked up again by the sender, so a
    rule added since reaches older mail, one the model chose by its name. A
    dimension whose ``when`` no longer holds, or whose field the check
    dropped, has none."""
    chosen: dict[str, str] = {}
    found: list[Found] = []
    for index, dimension in enumerate(chain.dimensions):
        name = decision.label if index == 0 else decision.fields.get(dimension.name)
        if name is None or not _runs(dimension, chosen):
            continue
        chosen[dimension.name] = name
        match = decision.details.get(key(index, dimension, "match"), "")
        category: Category | None
        if match == "group" and message is not None:
            address = message.sender.email if message.sender else None
            matched = dimension.match(address)
            category = matched.group if matched is not None else None
        else:
            category = dimension.named(name)
        if category is not None:
            chosen[dimension.name] = category.name
            found.append(Found(index, dimension, category, match not in BY_CODE))
    return found


def _held(found: Found, step: Step, action: ChainAction, placed: Placed) -> bool:
    """Whether an entry is held: its category is held, it asks for a
    passed sender check and the mail's did not pass, or its stage is below
    the one the action needs."""
    if found.category.hold:
        return True
    if found.category.sender_check == "required" and placed.sender_check != "pass":
        return True
    return any(held_by_stage(step.stage, p) for p in action.primitives)


def _actions(found: list[Found], placed: Placed) -> list[ActionRequest]:
    """The actions of ``then`` of each category found, in order."""
    requests: list[ActionRequest] = []
    for item in found:
        for step in item.category.then:
            action = ACTIONS[step.action]
            params = action.params.model_validate(step.params)
            held = _held(item, step, action, placed)
            requests += action.requests(params, placed, held=held, why="keyword")
    return requests


def requests_for(
    found: list[Found], placed: Placed, own_keyword: str, *, mark_done: bool = False
) -> list[ActionRequest]:
    """What the categories ``found`` ask for, in the order the executor
    takes it: the keywords of ``then``, then with ``mark_done`` the own
    keyword, also when no category asks for anything: it says this
    instance decided (decided 2026-11-25)."""
    requests = _actions(found, placed)
    if not mark_done:
        return requests
    own = ActionRequest(Action.ADD_KEYWORD, placed.ref, keyword=own_keyword, why="done")
    return [*requests, own]
