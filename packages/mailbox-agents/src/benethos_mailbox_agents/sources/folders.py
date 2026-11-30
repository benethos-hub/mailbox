"""The folders of an account as the agents see them, each with its path
from the top. Nothing here imports the client: :mod:`.mailbox` hands
in the folders the service answered, read through :class:`ServiceFolder`."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ..records import FolderRef
from .answers import sound

__all__ = ["ServiceFolder", "with_paths"]


class ServiceFolder(Protocol):
    """What this module reads of a folder the service answered."""

    @property
    def id(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def role(self) -> str | None: ...

    @property
    def parent_id(self) -> str | None: ...


def with_paths(found: Sequence[ServiceFolder]) -> dict[str, FolderRef]:
    """Each folder by id, with its path, ``/`` between the names."""
    by_id = {folder.id: folder for folder in found}

    def path(folder: ServiceFolder) -> str:
        names = [sound(folder.name)]
        seen = {folder.id}
        parent = by_id.get(folder.parent_id) if folder.parent_id else None
        while parent is not None and parent.id not in seen:
            names.append(sound(parent.name))
            seen.add(parent.id)
            parent = by_id.get(parent.parent_id) if parent.parent_id else None
        return "/".join(reversed(names))

    return {
        folder.id: FolderRef(
            id=folder.id,
            name=sound(folder.name),
            role=folder.role,
            path=path(folder),
        )
        for folder in found
    }
