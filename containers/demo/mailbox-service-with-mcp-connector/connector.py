"""The steps of the demo with the connector that are its own, called by
setup.sh in the container ``tools``. The mail server, the service's
administrator and the invented mail are set up by the scripts of the
demo and of the security test, which setup.sh calls with the demo's
domain and accounts from the environment.

One step per call:

- ``secrets``: the passwords of both databases and of the service's
  role, and Hydra's system secret, with ``secrets`` of the standard
  library, so the host needs no openssl. ``secrets/hydra.env`` holds
  Hydra's database address with its password, and its system secret.
- ``files``: five mails from ``ben`` to ``anna``, each with an invented
  PDF of a set size, up to the largest file the MCP server hands over
  and one byte above it. Only with ``MAILBOX_DEMO_FILES=1``.
- ``status``: whether the service reaches the authorization server, as
  ``GET /v1/status`` says inside the network, with the administrator's
  token.

Every secret goes to a file under ``secrets/``, none to the terminal.
"""

from __future__ import annotations

import os
import random
import secrets
import sys
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import demo
import prepare
import seed

SECRETS = Path("/secrets")
MIB = 1024 * 1024
# The files of the step ``files``, by what the mail calls the size. The
# largest is what get_attachment hands over with as_file where no setting
# says another, the last one byte more.
FILES = {
    "1 MiB": MIB,
    "3 MiB": 3 * MIB,
    "10 MiB": 10 * MIB,
    "20 MiB": 20 * MIB,
    "20 MiB and one byte": 20 * MIB + 1,
}


def say(text: str) -> None:
    print(f"connector: {text}", file=sys.stderr)


def make_secrets() -> None:
    hydra_password = secrets.token_hex(24)
    # The address of Hydra's database, with its password.
    database = "hydra-postgres:5432/hydra?sslmode=disable"
    dsn = f"postgres://hydra:{hydra_password}@{database}"  # pragma: allowlist secret
    prepare.write_secret("database_admin_password", secrets.token_hex(24))
    prepare.write_secret("database_password", secrets.token_hex(24))
    prepare.write_secret("hydra_database_password", hydra_password)
    prepare.write_secret(
        "hydra.env",
        "\n".join(
            [
                "# Made by setup.sh of the demo with the connector.",
                f"DSN={dsn}",
                f"SECRETS_SYSTEM={secrets.token_hex(32)}",
                "",
            ]
        ),
    )
    say("the passwords of both databases and Hydra's system secret")


def pdf(words: str, size: int) -> bytes:
    """A PDF of one page that shows ``words``, ``size`` bytes long. An
    object no page names fills it, with bytes that do not compress and
    are the same at every run."""
    shown = f"BT /F1 18 Tf 60 760 Td ({words}) Tj ET".encode("ascii")
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        page,
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(shown), shown),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    def written(filling: bytes) -> bytes:
        filled = b"<< /Length %010d >>\nstream\n%s\nendstream" % (
            len(filling),
            filling,
        )
        out, places = bytearray(b"%PDF-1.4\n"), []
        for number, body in enumerate([*objects, filled], start=1):
            places.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        table = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(places) + 1)
        out += b"".join(b"%010d 00000 n \n" % place for place in places)
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(places) + 1)
        return bytes(out + b"startxref\n%010d\n%%%%EOF\n" % table)

    room = size - len(written(b""))
    return written(random.Random(size).randbytes(room))


def file_mail(sender: str, to: str) -> list[EmailMessage]:
    """One mail for each of FILES, the smallest the oldest."""
    now = datetime.now(UTC)
    found = []
    for at, (called, size) in enumerate(FILES.items()):
        message = EmailMessage()
        message["From"], message["To"] = f"Ben <{sender}>", to
        message["Subject"] = f"A file of {called}"
        sent = now - timedelta(hours=len(FILES) - at)
        message["Date"] = format_datetime(sent)
        message["Message-ID"] = f"<file-{at + 1}@{prepare.DOMAIN}>"
        message.set_content(f"Hi Anna,\n\nhere is a file of {called}. Invented.\n\nBen")
        message.add_attachment(
            pdf(f"Invented, a file of {called}: {size} bytes", size),
            maintype="application",
            subtype="pdf",
            filename=f"invented-{at + 1}.pdf",
        )
        found.append(message)
    return found


def files() -> None:
    accounts = demo.mail_accounts()
    anna, ben = accounts[demo.ANNA], accounts[demo.BEN]
    mails = file_mail(ben["address"], anna["address"])
    seed.append(anna["address"], anna["password"], mails)
    say(f"{len(mails)} mails with a file in {demo.ANNA}: {', '.join(FILES)}")


def status() -> None:
    admin = (SECRETS / "token-admin").read_text(encoding="utf-8").strip()
    said = prepare.api(admin, "GET", "/v1/status")
    if said.get("authorization_server") is not True:
        raise SystemExit(
            "connector: the service does not reach the authorization server"
        )
    say("the service reaches the authorization server")


STEPS = {"secrets": make_secrets, "files": files, "status": status}


def main() -> None:
    os.umask(0o077)
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        raise SystemExit(f"connector: one of {', '.join(STEPS)}")
    STEPS[sys.argv[1]]()


if __name__ == "__main__":
    main()
