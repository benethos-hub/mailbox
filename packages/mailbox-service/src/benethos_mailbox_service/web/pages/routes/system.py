"""The service's own pages: the recovery key, the service log and the
settings that apply, the changeable ones changed here
(docs/mailbox-service/UI.md, 6.5). The status of the
service is on the overview and the accounts list."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, Response

from ....domain.rights import Access
from ....domain.settings import GROUP_OF, STEPS, TRIED_SAID, Review, SettingsView
from ....domain.system import LEVELS
from ...services import Log, Recovery, SettingsShown
from ..deps import Actor, Viewer
from ..filters import Field, filter_bar
from ..forms import REFUSED, failing
from ..passkeys import Confirmed, offered
from ..session import show_once, take_once
from ..settings_form import TICKED, Sent, edits_of, field_states, sent
from ..settings_search import group_words, matching, narrowed, setting_words
from ..templates import PAGE_SIZE, back, page_links, render

router = APIRouter()

RECOVERY_PAGE = "/ui/recovery-key"
SETTINGS_PAGE = "/ui/settings"
# The page with the group of the apps open.
APPS_OPEN = f"{SETTINGS_PAGE}?open=accounts"
# The dialog that lists what a save changes and asks the proof once.
SAVING = "save-settings"


@dataclass(frozen=True, slots=True)
class AppWords:
    """How the page names the app of a provider: its ``title``, the
    ``kind`` of its accounts, the word for the ``same`` app, what a
    change ``asks`` of them, the hint of an ``empty`` client id, what
    signs in ``without`` one, and what follows a removal."""

    title: str
    kind: str
    same: str
    asks: str
    empty: str
    without: str
    removed: str


APP_WORDS = {
    "microsoft": AppWords(
        title="Microsoft app",
        kind="Microsoft",
        same="app",
        asks="A new client id or another tenant asks",
        empty="Empty: the project's app.",
        without="the project's app",
        removed="They sign in with the project's app then, with a code.",
    ),
    "google": AppWords(
        title="Google client",
        kind="Gmail",
        same="client",
        asks="A new client id asks",
        empty="Empty: no sign-in with Google.",
        without="none",
        removed="Without a client, Gmail connects over IMAP with an app password.",
    ),
}
LOG_LEVELS = [(name, name) for name in LEVELS]


@router.get("/log")
async def service_log(request: Request, caller: Viewer, log: Log) -> HTMLResponse:
    """The newest lines of this service's log, since its start."""
    bar = filter_bar(
        request,
        (
            Field("level", "At least", "select", LOG_LEVELS),
            Field("no_requests", "without requests", "flag"),
        ),
        search=Field("text", "Search the message and the source"),
    )
    lines = log.lines(
        caller,
        text=bar.value("text") or None,
        level=bar.value("level") or None,
        requests=not bar.value("no_requests"),
        limit=PAGE_SIZE,
        cursor=request.query_params.get("cursor"),
    )
    return render(
        request,
        "pages/log.html",
        page="log",
        bar=bar,
        lines=lines.items,
        pages=page_links(request, lines.next_cursor),
    )


@router.get("/settings")
async def service_settings(
    request: Request, caller: Viewer, settings: SettingsShown
) -> HTMLResponse:
    """The settings the service reads while it runs, a card per group that
    folds. ``q`` lists the settings that hold a text, ``open`` names the
    group shown open, or ``all``. The changeable ones change here once
    the database is their source, all in one form saved at once."""
    return _settings_page(request, caller, settings)


@router.post("/settings")
async def save_settings(
    request: Request, caller: Actor, confirmed: Confirmed, settings: SettingsShown
) -> Response:
    """The form of the page saved at once (docs/mailbox-service/ui/pages.md
    4.2). Its Save asks what would change: a refused value comes back
    marked, else a dialog lists each change and asks the proof once. Its
    Confirm saves with the proof, every change or none."""
    form = await sent(request)
    changing = settings.changing(caller)
    edits = edits_of(form.typed, changing.offered if changing else {})
    review = settings.review(caller, edits)
    if not review.holds:
        count = len(review.refused)
        err = review.whole or (
            f"Nothing saved: {count} value{'s are' if count != 1 else ' is'}"
            " refused, marked below."
        )
        return _settings_page(request, caller, settings, form, review, REFUSED, err=err)
    if not review.changes:
        return back(request, SETTINGS_PAGE, "Nothing changed.")
    if not form.saves:
        return _settings_page(request, caller, settings, form, review, dialog=SAVING)

    def again(err: str) -> HTMLResponse:
        return _settings_page(
            request, caller, settings, form, review, REFUSED, SAVING, err
        )

    with failing(SETTINGS_PAGE, again=again, first=confirmed.first):
        count = await settings.save(caller, edits, confirmed.proven())
    groups = {GROUP_OF.get(change.name) for change in review.changes}
    [group] = groups if len(groups) == 1 else [None]
    where = f"{SETTINGS_PAGE}?open={group}" if group else SETTINGS_PAGE
    return back(request, where, f"{count} setting{'s' if count != 1 else ''} changed.")


def _settings_page(
    request: Request,
    caller: Access,
    settings: SettingsView,
    form: Sent | None = None,
    review: Review | None = None,
    status: int = 200,
    dialog: str | None = None,
    err: str | None = None,
) -> HTMLResponse:
    """The page, with what was typed into a form that came back: its
    fields marked, a refused one with its rule, its groups open, and
    ``dialog`` open with ``err`` in it."""
    every_group = settings.shown(caller)
    bar = filter_bar(
        request,
        (
            Field(
                "group",
                "Group",
                "select",
                [(g.name, g.title) for g in every_group.groups],
            ),
            Field("moved", "not default", "flag"),
        ),
        search=Field("q", "Search the settings"),
    )
    text = bar.value("q")
    moved = bool(bar.value("moved"))
    shown = narrowed(matching(every_group, text), bar.value("group"), moved)
    filtered = bool(text or bar.value("group") or moved)
    asked = request.query_params.get("open", "")
    every = filtered or asked == "all"
    changing = settings.changing(caller)
    offered_here = changing.offered if changing else {}
    typed = field_states(shown.groups, offered_here, form, review)
    marked = {name for name, field in typed.items() if field.changed}
    changed_in = {
        g.name: sum(1 for s in g.settings if s.name in marked) for g in shown.groups
    }
    return render(
        request,
        "pages/settings.html",
        page="settings",
        status_code=status,
        bar=bar,
        source=shown.source,
        groups=shown.groups,
        opened={
            g.name
            for g in shown.groups
            if every or g.name == asked or changed_in[g.name]
        },
        searched=bool(text),
        filtered=filtered,
        # What the search in the browser looks in: the words of ?q=.
        group_words={g.name: group_words(g) for g in shown.groups},
        setting_words={
            s.name: setting_words(s) for g in shown.groups for s in g.settings
        },
        not_default={
            g.name: sum(1 for s in g.settings if s.origin != "default")
            for g in shown.groups
        },
        changes=offered_here,
        fields=typed,
        ticked=TICKED,
        editing=bool(typed),
        pending=len(marked),
        group_changes=changed_in,
        labels={s.name: s.label for g in shown.groups for s in g.settings},
        review=review,
        others=changing.others if changing else (),
        apps=changing.apps if changing else {},
        app_words=APP_WORDS,
        steps=STEPS,
        app_settings={name for names in STEPS.values() for name in names},
        needs_code=changing.needs_code if changing else False,
        ways=offered(request, caller.user_id) if changing else None,
        audit=caller.allows("list_activity"),
        open_dialog=dialog,
        err=err,
    )


@router.post("/settings/import")
async def import_settings(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    settings: SettingsShown,
    overwrite: Annotated[str, Form()] = "",
) -> Response:
    """The changeable settings taken into the database, which is their
    source from then on."""
    with failing(SETTINGS_PAGE, dialog="import", first=confirmed.first):
        await settings.import_settings(
            caller, confirmed.proven(), overwrite=bool(overwrite)
        )
    return back(request, SETTINGS_PAGE, "Taken. They change here now.")


@router.post("/settings/app/{step}")
async def set_app(
    request: Request,
    step: str,
    caller: Actor,
    confirmed: Confirmed,
    settings: SettingsShown,
    client_id: Annotated[str, Form()] = "",
    secret: Annotated[str, Form()] = "",
    tenant: Annotated[str | None, Form()] = None,
) -> Response:
    """The app of a provider changed as a whole. An empty secret keeps the
    one set for the same app. A new one is tried first."""
    with failing(APPS_OPEN, dialog=_app_dialog("app", step), first=confirmed.first):
        changed = await settings.set_app(
            caller, step, client_id, secret, tenant, confirmed.proven()
        )
    return back(request, APPS_OPEN, "App changed." + TRIED_SAID[changed.tried])


@router.post("/settings/app/{step}/remove")
async def remove_app(
    request: Request,
    step: str,
    caller: Actor,
    confirmed: Confirmed,
    settings: SettingsShown,
) -> Response:
    with failing(
        APPS_OPEN, dialog=_app_dialog("remove-app", step), first=confirmed.first
    ):
        await settings.remove_app(caller, step, confirmed.proven())
    return back(request, APPS_OPEN, "App removed.")


@router.post("/settings/app/{step}/take")
async def take_app(
    request: Request,
    step: str,
    caller: Actor,
    confirmed: Confirmed,
    settings: SettingsShown,
) -> Response:
    with failing(
        APPS_OPEN, dialog=_app_dialog("take-app", step), first=confirmed.first
    ):
        taken = await settings.take_app(caller, step, confirmed.proven())
    said = "Taken from the configuration."
    if taken.outside:
        said += (
            f" The secret is still held by {', '.join(taken.outside)}: remove it there."
        )
    return back(request, APPS_OPEN, said)


@router.post("/settings/{name}/take")
async def take_setting(
    request: Request,
    name: str,
    caller: Actor,
    confirmed: Confirmed,
    settings: SettingsShown,
) -> Response:
    with failing(_open(name), dialog=f"take-{name}", first=confirmed.first):
        await settings.take(caller, name, confirmed.proven())
    return back(request, _open(name), "Taken from the configuration.")


def _open(name: str) -> str:
    """The page Settings with the group of setting ``name`` open."""
    group = GROUP_OF.get(name)
    return f"{SETTINGS_PAGE}?open={group}" if group else SETTINGS_PAGE


def _app_dialog(kind: str, step: str) -> str | None:
    """The dialog of an app the page has, None for another: its message
    is shown on the page then."""
    return f"{kind}-{step}" if step in STEPS else None


@router.get("/recovery-key")
async def recovery_key(
    request: Request, caller: Viewer, recovery: Recovery
) -> HTMLResponse:
    caller.require("show_recovery_key")
    return render(
        request,
        "pages/recovery_key.html",
        page="recovery",
        key=take_once(request, "recovery_key"),
        needs_code=recovery.needs_code(caller),
        ways=offered(request, caller.user_id),
    )


@router.post("/recovery-key")
async def show_recovery_key(
    request: Request,
    caller: Actor,
    confirmed: Confirmed,
    recovery: Recovery,
) -> Response:
    """The key after the password once more, and a code or a passkey with
    a second factor. Kept for the next page only, never in the URL."""
    with failing(RECOVERY_PAGE, dialog="show-key", first=confirmed.first):
        key = await recovery.show(
            caller, confirmed.password, confirmed.code, confirmed.proof
        )
    show_once(request, "recovery_key", key)
    return back(request, RECOVERY_PAGE)
