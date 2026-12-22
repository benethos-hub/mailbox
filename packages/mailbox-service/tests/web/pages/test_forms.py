"""What a form holds, turned into what the domain takes."""

from __future__ import annotations

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData, UploadFile

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import FolderCreate
from benethos_mailbox_service.errors import BadRequestError
from benethos_mailbox_service.web.pages.forms import (
    FormError,
    FormFailedError,
    entries_of,
    failing,
    model_of,
    text_of,
    texts_of,
    whole_number,
)

from ...conftest import browser_user
from ...ui_helpers import csrf_of, sign_in


class _NamedError(FormError):
    pass


def test_a_model_from_a_form() -> None:
    assert model_of(FolderCreate, {"name": "Projects"}).name == "Projects"


def test_what_the_model_refuses_is_a_form_error() -> None:
    with pytest.raises(FormError, match="^Name: "):
        model_of(FolderCreate, {"name": ""})
    with pytest.raises(_NamedError, match="^a name, please$"):
        model_of(FolderCreate, {}, error=_NamedError, message="a name, please")


def test_a_field_as_text() -> None:
    form = {"name": "  Anna ", "empty": None}
    assert text_of(form, "name") == "Anna"
    assert text_of(form, "name", strip=False) == "  Anna "
    assert text_of(form, "empty") == "" and text_of(form, "missing") == ""


def test_a_file_sent_under_the_name_of_a_text_is_no_text() -> None:
    """Its ``repr`` was taken as what was typed, a user of that name made."""
    form = FormData(
        [("name", UploadFile(BytesIO(b"x"), filename="n.txt")), ("name", "")]
    )
    assert text_of(form, "name") == "" and texts_of(form, "name") == []
    only = FormData([("name", UploadFile(BytesIO(b"x"), filename="n.txt"))])
    assert text_of(only, "name") == ""
    # An entry of a list may be empty: the field of a new one.
    assert entries_of(form, "name") == [""] and entries_of(only, "name") == []


def test_a_file_among_the_addresses_is_no_address(
    app_client: TestClient, services: Services
) -> None:
    name, password = browser_user(services, service=["attach.own"])
    sign_in(app_client, name, password)
    token = csrf_of(app_client.get("/ui").text)
    answer = app_client.post(
        "/ui/attach-urls",
        data={"csrf_token": token, "step": "review"},
        files=[("attach_urls", ("x.txt", b"hello", "text/plain"))],
        follow_redirects=False,
    )
    assert "UploadFile" not in answer.text
    assert answer.status_code == 303


def _refused(error: BadRequestError | None) -> None:
    """The domain, which refuses with ``error``."""
    if error is not None:
        raise error


def test_a_refusal_loses_the_name_of_its_field_alone() -> None:
    for error, said in (
        (BadRequestError("name: fill it in", "name"), "fill it in."),
        (BadRequestError("None: of these is right"), "None: of these is right."),
    ):
        with pytest.raises(FormFailedError) as failed, failing("/ui"):
            _refused(error)
        assert failed.value.left.error == said


def test_what_the_model_refuses_names_its_field() -> None:
    with pytest.raises(FormError) as refused:
        model_of(FolderCreate, {"name": ""})
    assert refused.value.field == "name"


def test_a_whole_number_is_written_in_the_digits_0_to_9() -> None:
    assert whole_number("30") == 30 and whole_number("007") == 7
    assert whole_number("9" * 18) == int("9" * 18)
    # isdigit takes each of these, int refuses them or should not be asked.
    for text in ("", "\u00b2", "\u0663", "9" * 19, "9" * 5000, " 3", "-1", "+1"):
        assert whole_number(text) is None, text
