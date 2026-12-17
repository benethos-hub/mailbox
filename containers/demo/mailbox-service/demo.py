"""The steps of the demo that are its own, called by setup.sh in the
container ``tools``. The mail server and the service are set up by
prepare.py and seed.py of the security test, which this script and
setup.sh call with the demo's domain and accounts from the environment.

One step per call:

- ``tls``: a CA of the demo and a certificate for ``mail.demo.test``,
  with ``cryptography`` of the service's image, so the host needs no
  openssl.
- ``service``: the administrator's password set and a token made, both
  mailboxes connected, a role that reads ``ben`` alone and a user
  ``guest`` with it, the guest's token, and ``secrets/mcp.env`` for the
  MCP server.
- ``seed``: the invented mail of the live setup into ``anna``, a few
  mails of its own into ``ben``.

Every secret goes to a file under ``secrets/``, none to the terminal.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import prepare
import seed

SECRETS = Path("/secrets")
DOMAIN = prepare.DOMAIN
HOST = prepare.HOST
ANNA, BEN = prepare.ACCOUNTS[:2]
# The MCP server's address as clients on the host use it.
MCP = "127.0.0.1:37000"


def say(text: str) -> None:
    print(f"demo: {text}", file=sys.stderr)


def tls() -> None:
    """A CA valid for 90 days and a certificate of the mail server."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    folder = SECRETS / "tls"
    folder.mkdir(exist_ok=True)
    now = datetime.now(UTC)
    until = now + timedelta(days=90)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mailbox demo CA")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(until)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    server = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(until)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        # Python checks strictly: the server's certificate names its CA's key.
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    (folder / "ca.pem").write_bytes(ca.public_bytes(pem))
    (folder / "server.pem").write_bytes(server.public_bytes(pem))
    (folder / "server.key").write_bytes(
        key.private_bytes(
            pem,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    say(f"a CA of the demo and a certificate for {HOST}")


def wait_for_mail_server(seconds: float = 90) -> None:
    """Stalwart answers on IMAP and on submission, which a restart takes
    a while to reach."""
    end = time.monotonic() + seconds
    for port in (993, 465):
        while True:
            try:
                socket.create_connection((HOST, port), timeout=3).close()
                break
            except OSError:
                if time.monotonic() > end:
                    raise SystemExit(f"demo: {HOST}:{port} does not answer") from None
                time.sleep(1)


def mail_accounts() -> dict[str, dict[str, str]]:
    """The two mailboxes the mail server made, by name: their address and
    password."""
    found: dict[str, dict[str, str]] = json.loads(
        (SECRETS / "mail-accounts.json").read_text(encoding="utf-8")
    )
    return found


def service() -> None:
    wait_for_mail_server()
    accounts = mail_accounts()
    admin = prepare.admin_token("demo")
    prepare.write_secret("token-admin", admin + "\n")
    connected: dict[str, str] = {}
    for name in (ANNA, BEN):
        say(f"the mailbox {name} connected to the service")
        settings: dict[str, object] = {
            "host": HOST,
            "port": 993,
            "security": "tls",
            "smtp_host": HOST,
            "smtp_port": 465,
            "smtp_security": "tls",
        }
        if name == ANNA:
            # The server whose entry of Authentication-Results counts: the
            # invented invoice of mail.py that passed carries one of it.
            settings["authserv_id"] = "mail.agents.test"
        account = prepare.api(
            admin,
            "POST",
            "/v1/accounts",
            {
                "provider": "imap",
                "email": accounts[name]["address"],
                "display_name": f"{name.capitalize()} (invented mail)",
                "settings": settings,
                "credentials": {"password": accounts[name]["password"]},
            },
        )
        connected[name] = str(account["id"])
    say(f"a role that reads {BEN} alone, and the user guest with it")
    prepare.api(
        admin,
        "POST",
        "/v1/roles",
        {
            "id": "demo-reader",
            "grants": [
                {"accounts": [connected[BEN]], "allow": ["accounts.read", "mail.read"]}
            ],
        },
    )
    guest = prepare.api(
        admin, "POST", "/v1/users", {"name": "guest", "roles": ["demo-reader"]}
    )
    made = prepare.api(
        admin, "POST", f"/v1/users/{guest['id']}/tokens", {"name": "demo"}
    )
    prepare.write_secret("token-guest", prepare.token_of(made) + "\n")
    prepare.write_secret(
        "ids.json", json.dumps({"accounts": connected}, indent=2) + "\n"
    )
    prepare.write_secret(
        "mcp.env",
        "\n".join(
            [
                "# Made by setup.sh of the demo: the administrator's token, and",
                "# the bearer token a client of the MCP server sends.",
                f"MAILBOX_SERVICE_TOKEN={admin}",
                f"MAILBOX_MCP_BEARER_TOKEN={secrets.token_urlsafe(32)}",
                "",
            ]
        ),
    )


def _mail(
    sender: str, to: str, subject: str, body: str, days_ago: float, mid: str
) -> EmailMessage:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, to, subject
    message["Date"] = format_datetime(datetime.now(UTC) - timedelta(days=days_ago))
    message["Message-ID"] = f"<{mid}@{DOMAIN}>"
    message.set_content(body)
    return message


def ben_mail(anna: str, ben: str) -> list[EmailMessage]:
    """A few invented mails of ben's own: one of them from anna, so a reply
    between the two has something to answer."""
    return [
        _mail(
            f"Anna <{anna}>",
            ben,
            "Lunch on Friday?",
            "Hi Ben,\n\nshall we try the new place on Friday at noon?\n\nAnna",
            1,
            "ben-lunch",
        ),
        _mail(
            f"Team Calendar <calendar@{DOMAIN}>",
            ben,
            "Planning meeting moved to Thursday",
            "The planning meeting moves to Thursday, 10:00. Invented.",
            3,
            "ben-planning",
        ),
        _mail(
            f"Office <office@{DOMAIN}>",
            ben,
            "The printer on floor 2 is fixed",
            "It prints again. Invented, as every mail of the demo.",
            6,
            "ben-printer",
        ),
    ]


def fill() -> None:
    accounts = mail_accounts()
    anna, ben = accounts[ANNA], accounts[BEN]
    count = seed.fill(anna["address"], anna["password"])
    say(f"{count} invented messages in {ANNA}")
    found = ben_mail(anna["address"], ben["address"])
    seed.append(ben["address"], ben["password"], found)
    say(f"{len(found)} invented messages in {BEN}")


STEPS = {"tls": tls, "service": service, "seed": fill}


def main() -> None:
    os.umask(0o077)
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        raise SystemExit(f"demo: one of {', '.join(STEPS)}")
    STEPS[sys.argv[1]]()


if __name__ == "__main__":
    main()
