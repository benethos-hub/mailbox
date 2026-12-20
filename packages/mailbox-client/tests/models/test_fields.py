"""Every record named like a schema of docs/mailbox-service/openapi.json, or named
after one in ``SCHEMA_OF``, holds each of its fields. A field the API
adds and the client forgets fails here."""

from __future__ import annotations

import dataclasses
import json

import pytest

from benethos_mailbox_client import models

from ..repository_helpers import OPENAPI

CONTRACT = OPENAPI
SCHEMAS = json.loads(CONTRACT.read_text("utf-8"))["components"]["schemas"]
# A field named like a keyword of Python.
RENAMED = {"from": "sender"}
# Fields a record names otherwise than its schema.
RENAMED_IN = {"Sending": {"max_sends_per_day": "max_per_day", "sends_left": "left"}}
# Fields a record holds beyond its schema.
KEPT = {"Page": {"not_answering": "incomplete as text, from before the records"}}
# Records that share a name with a schema but hold something else.
OTHER = {
    "Attachment": "the bytes of an attachment, the API's are its metadata",
    "WebhookDetail": "the webhook beside its posts, the API's is flat",
}
# Records named otherwise than the schema they read.
SCHEMA_OF = {
    "Sent": "SendResult",
    "Page": "MessagePage",
    "NotAnswering": "AccountFailure",
    "Changes": "ChangePage",
    "Sending": "MeSending",
    "User": "UserInfo",
    "Token": "TokenInfo",
    "NewPassword": "PasswordSetResult",  # pragma: allowlist secret
    "ConnectedApp": "ConnectionInfo",
    "Activity": "ActivityRecord",
    "Reference": "MessageReference",
    "Permissions": "PermissionCatalogue",
    "Status": "ServiceStatus",
    "Worker": "WorkerStatus",
    "AccountHealth": "AccountSync",
    "StoredCredential": "CredentialInfo",
    "DeviceSignIn": "DeviceOAuthStarted",
    "DeviceSignInState": "DeviceOAuthState",
    "AttachedFile": "Attachment",
}
# Records held to no schema, each with its reason.
UNHELD = {
    "Health": "/health answers an object of strings, no schema of its own",
    "NewToken": "TokenCreated, as the token and its secret",  # pragma: allowlist secret
    "NewWebhook": "CreatedWebhook, read apart into the webhook and its secret",
    "Outcome": "BatchResult, read apart into the ids done and those failed",
    "Failed": "an item of BatchItemResult that failed, its error and code",
    "OutgoingFile": "a file the caller sends, no answer of the API",
    "Paged": "a page of any list, each item held by its own record",
}
RECORDS = sorted(
    name
    for name in models.__all__
    if SCHEMA_OF.get(name, name) in SCHEMAS
    and name not in OTHER
    and dataclasses.is_dataclass(getattr(models, name))
)


def test_records_are_held_to_the_schemas() -> None:
    assert len(RECORDS) > 20
    assert set(SCHEMA_OF) <= set(RECORDS)


def test_a_record_held_to_no_schema_says_why() -> None:
    """A record whose name is no schema escapes the test of its fields:
    it is named here or in ``OTHER``, with its reason."""
    records = {
        name
        for name in models.__all__
        if dataclasses.is_dataclass(getattr(models, name))
    }
    assert records - set(RECORDS) == set(UNHELD) | set(OTHER)


@pytest.mark.parametrize("name", RECORDS)
def test_a_record_holds_every_field_of_its_schema(name: str) -> None:
    fields = {f.name for f in dataclasses.fields(getattr(models, name))}
    renamed = {**RENAMED, **RENAMED_IN.get(name, {})}
    schema = SCHEMAS[SCHEMA_OF.get(name, name)]
    wanted = {renamed.get(p, p) for p in schema.get("properties", {})}
    assert fields - set(KEPT.get(name, {})) == wanted
