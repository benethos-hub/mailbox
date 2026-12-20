"""One PostgreSQL image in every folder of containers/: the one of the
test database, which the suite and CI run against, pinned by digest
where a folder pins its images, and without a variant."""

from __future__ import annotations

import re

from .compose_helpers import CONTAINERS
from .repository_helpers import ROOT

# An image line of a compose file, its image alone.
IMAGE = re.compile(r"^\s*image:\s*[\"']?([^\s\"']+)", re.MULTILINE)


def _postgres_images() -> dict[str, list[str]]:
    """Each compose file of containers/ with the PostgreSQL images it names."""
    found: dict[str, list[str]] = {}
    for path in sorted(CONTAINERS.rglob("*.y*ml")):
        named = [
            image
            for image in IMAGE.findall(path.read_text(encoding="utf-8"))
            if image.split("@")[0].split(":")[0].endswith("postgres")
        ]
        if named:
            found[path.relative_to(ROOT).as_posix()] = named
    return found


def test_every_folder_runs_the_one_postgresql_image() -> None:
    # The test database sets the image the suite and CI run against.
    [reference] = _postgres_images()["containers/test-database/compose.yaml"]
    assert re.fullmatch(r"postgres:\d+", reference)
    same = re.compile(re.escape(reference) + r"(@sha256:[0-9a-f]{64})?")
    other = {
        path: images
        for path, images in _postgres_images().items()
        if not all(same.fullmatch(image) for image in images)
    }
    assert other == {}
    assert len(_postgres_images()) > 4
