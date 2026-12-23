"""The Message-ID of a mail in the indexes of PostgreSQL, which take no
NUL and no value of thousands of bytes: the sender of a mail writes it,
and one mail must not stop the sync of its account."""

from __future__ import annotations

import secrets

import pytest
from psycopg import sql

from benethos_mailbox_service.data.models import Account, ProviderType
from benethos_mailbox_service.data.providers import ThreadHeaders
from benethos_mailbox_service.data.storage import (
    IndexEntry,
    ThreadChain,
    repositories_on,
)
from benethos_mailbox_service.domain.sync.passes import chain, indexed, message_id_of

from ..postgres_helpers import connect, database, schema


@pytest.mark.parametrize(
    "header",
    [
        # Random, since the server compresses what repeats.
        f"<{secrets.token_urlsafe(3000)}@mail.example>",
        f"<{secrets.token_urlsafe(660)}>",
        "<a\x00b@mail.example>",
    ],
    ids=["long", "the longest kept", "nul"],
)
def test_a_mail_and_its_answer_are_indexed_as_one_thread(header: str) -> None:
    own, answer = ThreadHeaders(header), ThreadHeaders("<2@x>", header, (header,))
    with schema() as name:
        db = database(name)
        try:
            stores = repositories_on(db)
            stores.accounts.add(
                Account(id="acc", provider=ProviderType.IMAP, email="me@example.org")
            )
            headers = {"n1": own, "n2": answer}
            stores.index.add(
                "acc",
                [
                    IndexEntry("msg_1", "n1", "inbox", message_id_of(headers, "n1")),
                    IndexEntry("msg_2", "n2", "sent", message_id_of(headers, "n2")),
                ],
            )
            chains = [chain("msg_1", own, 20), chain("msg_2", answer, 20)]
            stores.index.thread("acc", chains, lambda: "thr")
            found = stores.index.threads_of("acc", ["msg_1", "msg_2"])
        finally:
            db.close()
    assert found == {"msg_1": "thr", "msg_2": "thr"}


def test_a_long_header_kept_as_written_is_found_after_the_update() -> None:
    """0.19.0 kept a header of up to some 2,700 bytes as the sender wrote
    it. The service asks for the digest since, so schema 34 writes it."""
    header = f"<{secrets.token_urlsafe(1100)}@mail.example>"
    with schema() as name:
        old = database(name, schema=33)
        try:
            stores = repositories_on(old)
            stores.accounts.add(
                Account(id="acc", provider=ProviderType.IMAP, email="me@example.org")
            )
            stores.index.add("acc", [IndexEntry("msg_1", "n1", "inbox", header)])
            stores.index.thread("acc", [ThreadChain("msg_1", (header,))], lambda: "thr")
        finally:
            old.close()
        db = database(name)
        try:
            with connect() as conn:
                held = conn.execute(
                    sql.SQL(
                        "SELECT header FROM {0}.message_index UNION ALL"
                        " SELECT header FROM {0}.thread_links"
                    ).format(sql.Identifier(name))
                ).fetchall()
            assert held == [(indexed(header),)] * 2
            stores = repositories_on(db)
            answer = ThreadHeaders("<2@x>", header, (header,))
            stores.index.add("acc", [IndexEntry("msg_2", "n2", "inbox", "<2@x>")])
            stores.index.thread("acc", [chain("msg_2", answer, 20)], lambda: "other")
            found = stores.index.threads_of("acc", ["msg_1", "msg_2"])
        finally:
            db.close()
    assert found == {"msg_1": "thr", "msg_2": "thr"}
