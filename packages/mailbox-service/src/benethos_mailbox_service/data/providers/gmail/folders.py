"""Folders as Gmail's labels. A label nests in another by its name,
``a/b`` in ``a``: a rename renames the labels inside too, so they stay
where they are. Gmail's own labels cannot be changed, and ``Keywords``
and the labels below it hold the keywords, no folders."""

from __future__ import annotations

from ....errors import BadRequestError, MailboxServiceError, missing
from ...models import Folder
from ...protocols import path_part
from .. import rules
from . import keywords, mappers
from .api import GmailApi
from .reading import AT_ONCE
from .shapes import Label


async def list_folders(api: GmailApi) -> list[Folder]:
    """The folders, each with its counts."""
    labels = [label for label in await api.labels() if mappers.is_folder(label)]
    return mappers.folders(await _counted(api, labels))


async def _counted(api: GmailApi, labels: list[Label]) -> list[Label]:
    """Each label read again, with its counts, in the same order. A label
    gone since stays as it was listed."""
    found = await rules.at_once((label.id for label in labels), api.label, AT_ONCE)
    return [found.get(label.id, label) for label in labels]


async def create_folder(api: GmailApi, name: str, parent_id: str | None) -> Folder:
    parent = await _own(api, parent_id) if parent_id is not None else None
    _not_the_keywords(name, parent)
    label = await api.make_label(mappers.label_name(_name(name), parent))
    return Folder(id=label.id, name=name, parent_id=parent.id if parent else None)


async def update_folder(
    api: GmailApi, folder_id: str, name: str, parent_id: str | None
) -> Folder:
    label = await _own(api, folder_id)
    parent = await _own(api, parent_id) if parent_id is not None else None
    if parent is not None and _inside(parent, label):
        raise rules.into_itself()
    _not_the_keywords(name, parent)
    old = label.name or ""
    new = mappers.label_name(_name(name), parent)
    if new != old:
        try:
            await _rename_all(api, label, old, new)
        finally:
            api.forget()
    return Folder(id=label.id, name=name, parent_id=parent.id if parent else None)


async def _rename_all(api: GmailApi, label: Label, old: str, new: str) -> None:
    """The labels inside first, then ``label``: a rename that fails half
    way leaves it under its old name, so the same rename asked again takes
    the rest along."""
    inside = [x for x in await api.labels() if x.id != label.id and _inside(x, label)]
    done = 0
    try:
        for child in inside:
            await _rename(api, child.id, new + (child.name or "")[len(old) :])
            done += 1
        await _rename(api, label.id, new)
    except MailboxServiceError as exc:
        if not done:
            raise
        raise exc.noting(
            f"{done} of the {len(inside)} folders inside have moved, the folder "
            "has not: the same change again finishes it"
        ) from None


async def delete_folder(api: GmailApi, folder_id: str) -> None:
    label = await _own(api, folder_id)
    await api.call("DELETE", f"/labels/{path_part(label.id)}")
    api.forget()


async def _rename(api: GmailApi, label_id: str, name: str) -> None:
    await api.call("PATCH", f"/labels/{path_part(label_id)}", json_body={"name": name})


def _inside(label: Label, outer: Label) -> bool:
    """Whether ``label`` is ``outer`` or nests in it."""
    name, top = label.name or "", outer.name or ""
    return bool(top) and (name == top or name.startswith(top + "/"))


def _not_the_keywords(name: str, parent: Label | None) -> None:
    """A folder at the top named like the label of the keywords would be
    no folder once made."""
    if parent is None and keywords.is_parent_name(name):
        raise BadRequestError(
            f"gmail keeps the keywords below {keywords.PARENT}: no folder of that name"
        )


def _name(name: str) -> str:
    if "/" in name:
        raise BadRequestError("a gmail label name holds no /: it nests labels")
    if name != name.rstrip():
        # Gmail would keep the name without it, and answer another.
        raise BadRequestError(
            "a folder on gmail ends in no space: gmail cuts it off its label"
        )
    return name


async def _own(api: GmailApi, folder_id: str) -> Label:
    """A label a person made: Gmail's own cannot be changed or hold others.
    One that holds the keywords is no folder."""
    for label in await api.labels():
        if label.id == folder_id and not keywords.is_keyword_place(label):
            if label.type != "user":
                raise BadRequestError(f"gmail's own folder {folder_id} stays as it is")
            return label
    if folder_id == mappers.ALL_MAIL:
        raise BadRequestError("gmail's own folder All Mail stays as it is")
    raise missing("folder", folder_id)
