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
- ``status``: whether the service reaches the authorization server, as
  ``GET /v1/status`` says inside the network, with the administrator's
  token.

Every secret goes to a file under ``secrets/``, none to the terminal.
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import prepare

SECRETS = Path("/secrets")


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


def status() -> None:
    admin = (SECRETS / "token-admin").read_text(encoding="utf-8").strip()
    said = prepare.api(admin, "GET", "/v1/status")
    if said.get("authorization_server") is not True:
        raise SystemExit(
            "connector: the service does not reach the authorization server"
        )
    say("the service reaches the authorization server")


STEPS = {"secrets": make_secrets, "status": status}


def main() -> None:
    os.umask(0o077)
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        raise SystemExit(f"connector: one of {', '.join(STEPS)}")
    STEPS[sys.argv[1]]()


if __name__ == "__main__":
    main()
