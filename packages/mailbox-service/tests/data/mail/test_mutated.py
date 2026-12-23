"""Mails a program made and chance changed, a few hundred of a fixed
seed: each one lists, opens, hands out its files and is answered, and a
draft of it goes out or is refused. What such a run found once stands as
a case of its own in ``test_decode``."""

from __future__ import annotations

import random
from contextlib import suppress
from datetime import UTC, datetime

import pytest

from benethos_mailbox_service.data.mail import compose, convert, outbound
from benethos_mailbox_service.data.mail.parse import ParsedMessage
from benethos_mailbox_service.data.models import Message
from benethos_mailbox_service.errors import BadRequestError

PLAIN = b"""From: =?utf-8?q?J=C3=BCrgen?= <juergen@example.org>
To: "Doe, Jane" <jane@example.org>, bob@example.org
Subject: =?iso-8859-1?q?Gr=FC=DFe?= from =?utf-8?b?w7xiZXI=?=
Message-ID: <1@example.org>
In-Reply-To: <0@example.org>
References: <0@example.org>
 <00@example.org>
Date: Tue, 22 Dec 2026 10:00:00 +0100
MIME-Version: 1.0
Content-Type: text/plain; charset="iso-8859-1"
Content-Transfer-Encoding: quoted-printable

Gr=FC=DFe =
aus K=F6ln
"""
MIXED = b"""From: a@example.org
To: b@example.org
Subject: Files
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="outer"

--outer
Content-Type: multipart/alternative; boundary="inner"

--inner
Content-Type: text/plain; charset=utf-8
Content-Transfer-Encoding: 8bit

Gr\xc3\xbc\xc3\x9fe
--inner
Content-Type: text/html; charset*=utf-8'en'utf-8
Content-Transfer-Encoding: base64

PHA+R3LDvMOfZTwvcD4=
--inner--
--outer
Content-Type: application/pdf; name="=?utf-8?q?=C3=BC.pdf?="
Content-Disposition: attachment; filename*0*=utf-8''%C3%BC; filename*1*=.pdf
Content-Transfer-Encoding: base64
Content-ID: <file@example.org>

JVBERi0xLjQ=
--outer
Content-Type: message/rfc822

Subject: Inside
Content-Type: text/plain; charset=cp1252

within
--outer--
"""
# What a change puts in, beside single bytes.
PIECES = [
    b"\x00",
    b"\xff",
    b"\n",
    b"\r\n\r\n",
    b"=?utf-8?b?",
    b"=?x\x00?q?=FF?=",
    b"?=",
    b"boundary=",
    b"charset=idna",
    b"charset*=a\x00b'en'x",
    b"Content-Transfer-Encoding: base64\n",
    b"Content-Type: message/rfc822\n\n",
    b"--outer\n",
    b'"',
    b"\\",
    b"\xed\xa0\x80",
]


def _mutated(chance: random.Random) -> bytes:
    raw = bytearray(chance.choice((PLAIN, MIXED)))
    for _ in range(chance.randint(1, 6)):
        at = chance.randrange(len(raw))
        what = chance.randrange(5)
        if what == 0:
            raw[at] = chance.randrange(256)
        elif what == 1:
            del raw[at : at + chance.randint(1, 40)]
        elif what == 2:
            raw[at:at] = chance.choice(PIECES)
        elif what == 3:
            until = at + chance.randint(1, 200)
            raw[at:at] = raw[at:until]
        else:
            lines = bytes(raw).split(b"\n")

            lines.insert(chance.randrange(len(lines)), chance.choice(lines))
            raw = bytearray(b"\n".join(lines))
    return bytes(raw)


@pytest.mark.parametrize("seed", range(8))
def test_a_mail_chance_changed_is_read_and_answered(seed: int) -> None:
    chance = random.Random(seed)
    for _ in range(60):
        raw = _mutated(chance)
        try:
            _used(raw)
        except Exception as exc:
            raise AssertionError(f"{type(exc).__name__} for {raw!r}") from exc


def _used(raw: bytes) -> None:
    """A refusal is an answer, any other failure is one of the service."""
    parsed = ParsedMessage(raw)
    fields = {**convert.summary_fields(parsed), **convert.message_fields(parsed)}
    message = Message(id="m", account_id="a", folders=[], keywords=[], **fields)
    assert message.model_dump_json()
    convert.stored_draft(raw)
    compose.references(raw)
    for each in message.attachments:
        with suppress(BadRequestError):
            assert convert.attachment_of(raw, each.id).data is not None
    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    with suppress(BadRequestError):
        out = outbound.outgoing(raw, now, "<new@example.org>")
        assert out.message_id and out.raw
    with suppress(BadRequestError):
        outbound.without_attachments(raw)
