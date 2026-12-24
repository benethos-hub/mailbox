# Concept: connected apps

Part of the [concept](../CONCEPT.md): section 7.9.

## 7.9 Connected apps

> **Experimental:** it may change a lot or go away. [What that means](../../EXPERIMENTAL.md).

A person can connect a program to their mailbox through an
authorization server: an assistant such as Claude or ChatGPT signs in,
the person allows it, and the program gets a token of its own. Such a
program is an **app**, what the person allowed a **connection**.

Without an authorization server in the settings, the default, none of
this exists: no route, no page, no check, and the service behaves as
before.

### The three parts

```
 app ──► MCP server ──► REST API of the service
  │                        │ asks: whose token?
  │                        ▼
  └─ browser ──► authorization server ──► sign-in and consent
                                          in the UI of the service
```

- **The authorization server** does the protocol: the addresses an app
  discovers, the registration of an app, the code with PKCE, the
  tokens and their renewal.
- **The service** stays the one place where a person signs in, where
  the consent is asked, where rights are decided, and where a
  connection is seen and ended.
- **The MCP server** carries the caller's token to the service.

The three parts set up together behind one public address, with
invented mail:
[the demo with the connector](../../../containers/demo/mailbox-service-with-mcp-connector/README.md).
In operation, with the published images:
[CONNECT.md](../CONNECT.md).

### The names

`connect` is the feature, in the domain, the data layer and the
activities. A connection is what a person allowed an app: in the
service the record `AppConnection`, `ConnectionInfo` in the API,
`CallerConnection` for the caller of a request, and the field
`connection` of a link, which names the app. In the client it is
`ConnectedApp`, and `MeConnection` for the caller's own. Two older
names mean other things: `Connection` in the service's
`data/models/connections.py` is how accounts of one kind are
connected, and `Connection` in the client's `environment.py` is where
the service is and the token that opens it.

### The seam

The service reaches the authorization server through a seam of its own
(`data/connect/`, ARCHITECTURE 8), cut into what a server can do, as the
mail providers are:

| Capability | What it is | Who has it |
|---|---|---|
| `AuthorizationServer` | what a token is: whether it holds, its user, its app, the addresses it is for, until when. Whether the server answers | every server |
| `HandsSignIn` | the sign-in and the consent handed to the pages of the service, accepted for a user or refused | a server without pages of its own |
| `KeepsConnections` | the connections of a user, ending one, ending all | some servers |
| `KeepsApps` | the registered apps with the date of each, removing one | some servers |

Whatever server stands behind the seam issues and renews the tokens,
keeps data of the service with a token and hands it back when the
token is asked, and ends a connection with every token of it.

Ory Hydra stands behind it, through its admin API
(`data/connect/hydra.py`), the one module that knows Hydra. The records
the seam speaks in are the service's own. A token is opaque and asked
for at the server, not a signed token checked offline: ending a
connection then holds at once.

Refresh tokens rotate: each renewal gives a new one. The authorization
server keeps the previous one good for a short grace time, 30 seconds
in the test authorization server, the demo with the connector and the
production folder with connected apps, so a
client that lost the answer to a renewal and repeats it stays
connected. Without one, Hydra ends every token of the connection when
the previous one is used once more. An operator who
runs an authorization server of their own sets the same. Ending a
connection still ends every token of it at once, inside the grace time
too.

### The sign-in and the consent

The authorization server hands the sign-in and the consent of an app
to the UI of the service ([ui/workflows.md](../ui/workflows.md) 6.8).
For each the service decides, without the network:

- **May this app start?** Every address it registered to go back to is
  HTTPS on a host of `MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS`, on its
  default port, or HTTP to this computer while
  `MAILBOX_SERVICE_CONNECT_LOOPBACK` is on. The host is taken apart
  and compared, never a prefix of the address, so
  `claude.ai.example.org` or `claude.ai@example.org` is not
  `claude.ai`. One address that fails refuses the app, at the server
  and on a page of the service.
- **May this user connect?** As for the token below: may sign in to
  the UI, a password, and a second factor where one is asked.
- **What is the token for?** The address the app asked for, when it is
  one of `MAILBOX_SERVICE_CONNECT_RESOURCES`. The one address set, when
  the app asked for none. Else the request is refused. The service
  reads the `resource` values from the authorization request as the
  app sent it, since Hydra does not read them itself, and gives the
  address to the token as data of its own, which Hydra hands back with
  every token of the connection, renewed ones too. Hydra's own audience
  is not used. An app that sends its request another way, pushed or
  as a signed object, asks for no address: with one address set it
  gets that one, with more it is refused.

The app's name is the one it gave itself, shown without control
characters and cut to 80 characters, and decides nothing. The consent
is remembered until the connection is ended. A sign-in or a consent
the server does not know ends on an error page of the service, with
nothing of the server's text. One used before Hydra v26.2.0 still
hands out, and accepts again: the service then asks as for a new one,
and a code the app gets that way is redeemed with the app's own PKCE
verifier alone (measured 2026-12-18). The audit keeps
`connect.made`, `connect.denied`, `connect.app_refused` and
`connect.user_refused`, never a challenge.

### The token of a connection

An app calls the REST API with the token the authorization server gave
it, as a bearer. A bearer that starts with `mbx_` is an API token and
goes the way it always went. Any other goes to the authorization
server, which says whether it holds. Its answer is kept for 30 seconds
at most, and no longer than the token holds, 10,000 answers at most,
found by a digest of the token. A connection ended through the service,
by its API or its UI, is refused at once, since the service drops what
it kept for it. One ended at the authorization server alone is refused
within 30 seconds at most, sooner for a token near its expiry.

The token is taken when it holds, names one of
`MAILBOX_SERVICE_CONNECT_RESOURCES` among its addresses, and its user
could make the connection now: the user exists, is not disabled, may
sign in to the UI, has a password and, unless
`MAILBOX_SERVICE_CONNECT_SECOND_FACTOR` is off, a second factor. Then
the app acts with every right of its user, as an API token does, but
for three things. It makes no way to sign in and removes none: an API
token, a password, the second factor and its devices, and switching the
UI sign-in off, answer `403` through a connection, for every user, its
own included. It makes no webhook and changes none. And it neither
reads nor changes the settings of the service
([PERMISSIONS.md](../PERMISSIONS.md)).

- A token not taken answers as a wrong API token does, `401`, and
  counts a failure for the address ([LIMITS.md](../LIMITS.md)). It
  answers `401` also while the address is locked out, so that its app
  renews it. A token
  the authorization server does not take, such as one that ran out,
  leaves nothing more, as an API token the service does not know. Where
  the server named a user and an app, the activity
  `auth.connection_refused` names why, in fixed words: it is for another
  address, its user may not connect. Never the token or its digest.
- The authorization server away answers `503 service_unavailable` with
  `Retry-After` and counts nothing. An answer of it the service does
  not understand is `502 connect_error`.
- The requests of a connection count per user and app, so two apps of
  one user do not share a limit.
- `GET /v1/me` names the connection in `connection`: the app's id, its
  name and the addresses its token was made for, of those in
  `MAILBOX_SERVICE_CONNECT_RESOURCES`. An MCP server in front of the
  service reads it to take only a token made for its own address.
  `connection` is null for an API token.
- The audit names the caller `connect:<app>`.
- A connection makes a link to an attachment, as an API token does.
  The link belongs to the user and the app of the connection. When it
  is used, it holds while that user could make the connection now, as
  with a send in the outbox, and, where the authorization server keeps
  connections, while the user still has that app connected there. The
  service asks the server only once the secret matched. An ended
  connection ends its links with the one `404` of every link. The
  server away keeps the link, counts nothing, and answers `503` with
  `Retry-After`. A session of the UI makes no link.
- A send a connection queued in the outbox runs as its user while that
  user could make the connection now, and ends `failed` with
  `forbidden` once it could not, as the send of a revoked token does.
  A connection that expires at the authorization server on its own
  ends none of its sends: they were allowed when queued, and run for
  `MAILBOX_SERVICE_OUTBOX_RETRY_HOURS` at most.
- A connection ended at the authorization server holds here for 30
  seconds at most, the time an answer is kept.

### Seeing and ending a connection

A user sees and ends its own connections without a right, another
user's with `list_connections` (in `users.read` and `users.manage`) or
`end_connection` (in `users.manage`), and only while holding every
right that user has, as for its tokens
([PERMISSIONS.md](../PERMISSIONS.md) 5). A connection reads: the app's
id, the name it gave itself, the hosts its sign-in goes back to, and
since when it is allowed.

- `GET /v1/users/{user_id}/connections`, paged by the app's name, and
  `DELETE /v1/users/{user_id}/connections/{app_id}`, `204`. Without an
  authorization server both answer `404`, as for a resource that is
  not there. The right is asked first: a caller without it gets `403`
  on every installation.
- The user's page, tab Access, has a section Connected apps beside the
  tokens, with a button to end one ([ui/workflows.md](../ui/workflows.md)
  6.8). The server away, the section says so and the rest of the page
  stands.
- An ended connection is refused at once here, not after the 30
  seconds an answer is kept. The sends it left waiting in the outbox
  are cancelled, as a person cancels one (`cancelled_by_user`). A send
  in an attempt at that moment ends with it once the attempt did not
  send: `cancelled`, or `unknown` where it may have gone out. One that
  went out stays sent. The count the end names holds the sends
  cancelled at once. The audit keeps `connect.ended`.
- A deleted user's connections end with it, after the deletion, and
  the sends they left waiting are cancelled. A server away does not
  hold the deletion up: the user is gone, so its tokens are refused
  anyway. The audit keeps `connect.gone_with_user`.
- Anyone may register an app, before anybody signs in, and the server
  keeps every registration. With a server that keeps its apps, the
  service removes once a day, and when it starts, every app
  registered more than a day ago that no connection of any user
  names. An app a connection names stays, whatever its age, and so
  does one the server gives no date. A server away ends the round,
  the next comes a day later. The activity log says how many went,
  `connect.apps_removed`, not the audit.
- `GET /v1/status` says in `authorization_server` whether the server
  answered, asked with a wait of three seconds at most, and the card
  Service of the overview names it. Without a server the field is
  null.

### Settings

| Setting | Default | What it does |
|---|---|---|
| `MAILBOX_SERVICE_CONNECT_SERVER` | unset | `hydra`. Unset: no connection at all |
| `MAILBOX_SERVICE_CONNECT_ADMIN_URL` | unset | where the service reaches the server's admin API |
| `MAILBOX_SERVICE_CONNECT_ALLOW_HTTP` | `false` | plain HTTP to another host for that address, as between containers on one network. HTTP to this computer is always allowed |
| `MAILBOX_SERVICE_CONNECT_RESOURCES` | unset | the public addresses of the MCP servers whose tokens the service takes, a JSON list. Each is https with a host and without a user, a query or a fragment: another stops the start, also while no server is named |
| `MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS` | `["claude.ai","chatgpt.com"]` | the hosts an app's sign-in may go back to over HTTPS, each a bare name or IPv4 address: a scheme, a port, a path or a wildcard stops the start |
| `MAILBOX_SERVICE_CONNECT_LOOPBACK` | `false` | whether an app may go back to this computer over HTTP, as a program on a person's own computer does |
| `MAILBOX_SERVICE_CONNECT_SECOND_FACTOR` | `true` | whether a connection needs a second factor of its user |

With a server set, `serve` refuses to start, each time naming the
setting:

- without the admin address or the resources,
- without `MAILBOX_SERVICE_PUBLIC_URL`, since the server sends browsers
  to the pages of the service by it,
- with an admin address on plain HTTP to another host while
  `CONNECT_ALLOW_HTTP` is off,
- with a resource that is no HTTPS address or a redirect host that is
  no host,
- on SQLite or in memory: connected apps run on a database server only.

Four of the seven change while the service runs, once the database
is the source of the settings (7.10): the resources, the redirect
hosts, the loopback and the second factor. The resources the
configuration names always apply, and those stored are added. The
server, its admin address and the plain HTTP to it are read at the
start alone.

The default redirect hosts are those the two assistants publish for a
sign-in going back, as read on 2026-12-18: the hosted Claude apps use
`https://claude.ai/api/mcp/auth_callback`, ChatGPT
`https://chatgpt.com/connector_platform_oauth_redirect` or an address
per connection under `https://chatgpt.com/connector/oauth/`.

### In operation

[CONNECT.md](../CONNECT.md) is the operator's document: the production
folder with connected apps, adding an assistant, the lifetimes of a
connection, Hydra's janitor, backup and update, the move of an
installation, and what to check when an assistant does not connect.

### Decided

**Decided 2026-12-18:**

- Ory Hydra is the authorization server of the first build. The seam
  stays open for others, so it is cut into capabilities and not shaped
  after Hydra.
- The hosts an app's sign-in may go back to are a setting, by default
  those of Claude and ChatGPT. An app on this computer is a switch,
  off by default.
- A connection needs a second factor of its user, as a setting that is
  on by default. A user without a password cannot connect: it has API
  tokens.
- Connected apps need PostgreSQL. Whoever runs an authorization server
  runs a database server for it in any case.

**Decided 2026-12-23:**

- Hydra takes no registration that names an address of a private range
  and asks none itself (`CLIENTS_HTTP_DISALLOW_PRIVATE_IP_RANGES`). The
  demo with the connector has the setting first. The production folder
  gets it once assistants have registered through it from outside.
  Since 2026-12-24 the production folder has it as well: Claude and
  ChatGPT registered through the demo with the setting on, and neither
  names an address for its keys (`jwks_uri`).
