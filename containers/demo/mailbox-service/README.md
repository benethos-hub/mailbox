# <img src="../../../assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Demo

The mailbox service to try on your own machine, with two mailboxes of
invented mail. One command makes it all: a mail server of its own,
the service in front of it, a second user with narrower rights, and
the MCP server when you want it. Every mail in it is invented. No real
account belongs in it, and no mail leaves it. To try the MCP server as
a connector of an assistant, behind a public address:
[the demo with the connector](../mailbox-service-with-mcp-connector/README.md).

<picture>
  <source srcset="../../../assets/demo/mailbox-service/architecture/architecture-dark.png" media="(prefers-color-scheme: dark)">
  <img src="../../../assets/demo/mailbox-service/architecture/architecture.png" alt="The demo is one compose project on your machine, reachable on the loopback address alone. A browser, scripts and apps reach the mailbox service over HTTP, its UI and its REST API. An MCP client reaches the MCP server, which starts with the profile mcp. The service reaches Stalwart, the mail server of demo.test, over IMAP and SMTP. Scripts with the profile tools make the mailboxes anna and ben, fill them with invented mail and check that no mail leaves. The mail network has no way out.">
</picture>

**Contents**

- [What it needs](#what-it-needs)
- [Start it](#start-it)
- [A tour in five steps](#a-tour-in-five-steps)
- [What stays inside](#what-stays-inside)
- [Remove it](#remove-it)
- [The files](#the-files)

## What it needs

Docker with compose and a POSIX shell: on Linux, in WSL, or in Git Bash
with Docker Desktop. A clone of this repository, since the demo uses
scripts of the security test and the invented mail of the agents' live
setup. Python on the host is not needed: the scripts run in a container
of the service's image.

The demo listens on two ports of the loopback address alone:
`127.0.0.1:37080` for the UI and the API, `127.0.0.1:37000` for the MCP
server.

The service gets no more than 2 GiB of memory and the MCP server 1 GiB,
as in production. In a measured run the demo took far less:
[SIZING.md](../../../docs/mailbox-service/SIZING.md).

## Start it

```
sh containers/demo/mailbox-service/setup.sh
```

It runs the release of the service this checkout names.
`MAILBOX_VERSION=X.Y.Z` names another release,
`MAILBOX_DEMO_SERVICE=local` builds the images from the checkout instead.
An earlier demo is removed first, so each run starts anew.

What it makes:

- Stalwart as the mail server of the domain `demo.test`, with the
  mailboxes `anna@demo.test` and `ben@demo.test` and a test CA of its own.
- The service with its administrator `admin` and both mailboxes
  connected. `anna` holds the invented mail of the agents' live setup:
  folders, a thread, an attachment, an invoice that passes the sender
  check. `ben` holds three mails of its own. Each mail arrived at the
  time it is dated, days back, so a search by day finds it on its day
  and the newest comes first.
- A user `guest` whose role reads `ben` alone.

The last lines name the address, `http://127.0.0.1:37080/ui`, the user
`admin` and the file that holds the password,
`secrets/service-admin`. The password is never printed. The file holds
`admin:` and the password after it.

## A tour in five steps

1. **Search.** Sign in, open Mail, choose `anna@demo.test` and search
   for `Rechnung`. Four mails come up.
2. **Read a thread.** Open `Re: Angebot für das Projekt` in anna's
   inbox and its thread: the question anna sent and the answer, two
   mails. The invoice `Ihre Rechnung R-2026-1101` shows the sender
   check passed and its PDF.
3. **Send from one account to the other.** Write a mail from anna to
   `ben@demo.test`. It arrives in ben's inbox. A mail to any other
   address is refused, see [What stays inside](#what-stays-inside).
4. **Make a token and call the API.** On your user's page make a token,
   then open `http://127.0.0.1:37080/ui/docs` and try a call with it,
   such as the list of accounts. The token of `guest`, in
   `secrets/token-guest`, lists `ben` alone and is refused for `anna`.
5. **The MCP server.** Start it beside the demo:

   ```
   docker compose --profile mcp up -d
   ```

   in this folder. It listens on `http://127.0.0.1:37000/mcp` and acts
   as the administrator. A client sends the bearer token
   `MAILBOX_MCP_BEARER_TOKEN` of `secrets/mcp.env`. How to connect
   Claude and other clients: the
   [README of the MCP server](../../../packages/mailbox-mcp/README.md).

## What stays inside

Stalwart delivers within `demo.test` alone and relays nothing. A
recipient outside is refused at the mail server, also from a signed-in
sender, and the service answers the send with an error. At the end of
each setup a check proves it: a recipient outside is refused, a mail
from anna to ben arrives, a send through the service to the outside is
refused, the queue is empty. When the check fails, the setup removes
the demo and stops.

Stalwart publishes no port and sits on a network of its own with no
way out, so no mail leaves it, whatever its own rule says. The service
reaches it there and the host on a second network. Only the service and
the MCP server reach the host, on the loopback address.

## Remove it

```
sh containers/demo/mailbox-service/down.sh
```

It removes the containers, volumes and network of the project
`mailbox-demo`, the images built with `MAILBOX_DEMO_SERVICE=local`,
`secrets/` and `.env`. Images pulled from a registry stay.

The certificates of the demo hold for 90 days. After that no account
reads or sends mail any more: `setup.sh` makes the demo anew.

## The files

| File | What it is |
|---|---|
| `compose.yaml` | Stalwart, the service, the `tools` container (profile `tools`) and the MCP server (profile `mcp`) |
| `setup.sh` | makes the demo anew |
| `down.sh` | removes it |
| `demo.py` | the demo's own steps: the test CA, the accounts and the user `guest` in the service, the mail of `ben` |
| `.env` | made by `setup.sh`: the images and the user the scripts run as. Not versioned |
| `secrets/` | made by `setup.sh`: passwords, tokens, keys, the test CA. Not versioned |

The scripts it shares with the security test, `prepare.py`, `seed.py`
and `inside.py`, live in
[containers/pentest/mailbox-service/](../../pentest/mailbox-service/).
The invented mail lives in
[containers/live/mailbox-agents/mail.py](../../live/mailbox-agents/mail.py).
