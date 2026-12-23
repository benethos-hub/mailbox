"""The Dockerfile lint: the wiring of the dockerfile-lint job in ci.yml.

hadolint runs through the organisation's workflow, which proves itself there.
What can go wrong here is the call: a pattern that misses a Dockerfile, a
registry a FROM line pulls from that the call does not trust, or a permission
beyond the upload.
"""

from __future__ import annotations

import re
from fnmatch import fnmatch
from pathlib import Path

from .repository_helpers import ROOT, job_of, read, repository_files

JOB = job_of(read("ci.yml"), "dockerfile-lint")


def _input(name: str) -> str:
    match = re.search(rf"^\s+{name}: (.+)$", JOB, re.M)
    assert match, f"the job passes no {name}"
    return match.group(1).strip()


def _dockerfiles() -> list[Path]:
    files = [
        path
        for path in repository_files()
        if "Dockerfile" in path.name or path.name.startswith("Containerfile")
    ]
    assert files, "no Dockerfile in the repository"
    return files


def test_the_job_calls_the_organisations_workflow() -> None:
    assert (
        "uses: benethos-hub/.github/.github/workflows/dockerfile-lint.yml@main" in JOB
    )


def test_the_patterns_match_every_dockerfile_of_the_repository() -> None:
    patterns = _input("files").split()
    for path in _dockerfiles():
        relative = path.relative_to(ROOT).as_posix()
        assert any(fnmatch(relative, pattern) for pattern in patterns), relative


def _images(text: str) -> list[str]:
    """The image of every FROM line that names none of the stages before
    it. An option such as --platform stands before the image."""
    images: list[str] = []
    stages: set[str] = set()
    for line in text.splitlines():
        words = [word for word in line.split() if not word.startswith("--")]
        if not words or words[0].upper() != "FROM":
            continue
        if words[1].lower() not in stages:
            images.append(words[1])
        if len(words) == 4 and words[2].upper() == "AS":
            stages.add(words[3].lower())
    return images


def test_every_registry_a_from_line_pulls_from_is_trusted() -> None:
    """An image from elsewhere is a finding, so the list names what is used."""
    trusted = set(_input("trusted-registries").split())
    for path in _dockerfiles():
        for image in _images(path.read_text("utf-8")):
            # A registry is the first path component, and only when there is
            # one and it looks like a host: python:3.15-slim is Docker Hub.
            first, slash, _ = image.partition("/")
            is_host = slash and ("." in first or ":" in first or first == "localhost")
            registry = first if is_host else "docker.io"
            assert registry in trusted, f"{path.name}: {image} comes from {registry}"


def _unpinned(text: str) -> list[str]:
    """The images of a Dockerfile without a tag or without a digest."""
    pinned = re.compile(r"\S+:[^\s:@]+@sha256:[0-9a-f]{64}")
    return [image for image in _images(text) if not pinned.fullmatch(image)]


def test_every_base_image_is_a_tag_and_a_digest() -> None:
    """With a tag alone, a release built again takes whatever the tag
    points at by then. hadolint asks for the tag alone."""
    for path in _dockerfiles():
        text = path.read_text("utf-8")
        assert _images(text), path
        assert _unpinned(text) == [], path


def test_the_check_of_the_digest_finds_a_bare_tag() -> None:
    digest = "@sha256:" + "0" * 64
    text = (
        f"FROM --platform=linux/amd64 python:3.15-slim{digest} AS build\n"
        "FROM build AS test\n"
        "FROM python:3.15-slim\n"
        f"FROM python{digest}\n"
        "from python AS build2\n"
    )
    assert _unpinned(text) == ["python:3.15-slim", f"python{digest}", "python"]


def _pythons(text: str) -> set[str]:
    """The versions of the image python a Dockerfile names."""
    found = (re.match(r"python:(\d+\.\d+)", image) for image in _images(text))
    return {version.group(1) for version in found if version}


def test_the_images_run_the_newest_tested_python() -> None:
    """A new Python is a minor to Dependabot, which groups it with the
    others: the images would run on one the suite never saw. The version
    that measures the coverage is the newest tested one, as
    test_packaging.py holds it."""
    [newest] = re.findall(r"^ +coverage-python: [\"']?([\d.]+)", read("ci.yml"), re.M)
    for path in _dockerfiles():
        assert _pythons(path.read_text("utf-8")) == {newest}, path
    assert _pythons("FROM python:3.99-slim AS build\nFROM build\n") == {"3.99"}


def test_no_dockerfile_loads_a_frontend_by_its_tag() -> None:
    """The frontend turns the file into build steps, so it decides what
    ends up in the image, and Dependabot does not raise its line."""
    for path in _dockerfiles():
        for line in path.read_text("utf-8").splitlines():
            if re.match(r"#\s*syntax\s*=", line, re.I):
                assert re.search(r"@sha256:[0-9a-f]{64}\s*$", line), path


def test_the_upload_permission_and_nothing_more() -> None:
    assert "security-events: write" in JOB
    assert "contents: read" in JOB
    assert "write" not in JOB.replace("security-events: write", "")
