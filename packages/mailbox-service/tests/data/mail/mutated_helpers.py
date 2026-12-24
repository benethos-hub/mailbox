"""Two mails and what chance makes of them, for the tests that read them."""

from __future__ import annotations

import random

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


def mutated(chance: random.Random) -> bytes:
    """One of the two mails, changed in up to six places."""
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
