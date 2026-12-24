# Limits

Every limit the service puts on its callers' requests and on its own
requests to mail servers, and how the limits work together. The
service limits callers to protect itself and to slow down guessing. It
paces itself to protect the mail servers of its accounts, whose owners
get locked out when a client asks too much (CONCEPT 5.9).

The numbers below are the defaults. Most limits are settings of the
service, `MAILBOX_SERVICE_*` in its `.env`, named in the column "Set
by". Each of them changes on the page Settings and with `settings set`
while the service runs, once the database holds the settings, but for
`MAILBOX_SERVICE_SYNC_WATCHERS` and
`MAILBOX_SERVICE_PASSWORD_HASHES_AT_ONCE`, which are read at the start.
A change of the requests a minute applies at the next request, and
each caller starts afresh under the new number. A lockout keeps the
end it was given. When each of the others applies:
[concept 7.10](concept/settings.md#when-a-change-applies). What each
limit logs is in [LOGGING.md](LOGGING.md) 5.9. How to
report a weakness is in [SECURITY.md](../../SECURITY.md).

## 1. Overview

Towards the callers of the service:

| Limit | Counts | Default | Past it | Set by |
|---|---|---|---|---|
| Requests with a credential | per API token, per UI session, per connected app of a user | 120 a minute, 60 at once | `429 rate_limited` | `MAILBOX_SERVICE_RATE_LIMIT_PER_MINUTE` |
| Requests without a credential | per client address | 30 a minute, 15 at once | `429 rate_limited` | `MAILBOX_SERVICE_RATE_LIMIT_ANONYMOUS_PER_MINUTE` |
| Files of a page without a session | per client address, under `/ui/static` and `/ui/docs/static` | 120 a minute, 60 at once | `429 rate_limited` | four times `MAILBOX_SERVICE_RATE_LIMIT_ANONYMOUS_PER_MINUTE` |
| Request body | per request | 40 MiB, 64 KiB in the UI for a step of a sign-in and for a form without a known session | `413 payload_too_large` | fixed |
| Items of a page | per list, `limit` | 200, and 50 for `list_threads` | `422` | fixed |
| Ids in one request | per `get_message_summaries` and per `batch_messages` | 100, an id given twice counts once | `422` | fixed |
| Users of a batch | per batch on the page Users, an id given twice counts once | 100 | nothing changes, the page says so | fixed |
| Text of a record | per record of the audit, and per line kept for the log page | 8,000 characters, the start and the end of a longer one | the rest is left out, the log on stderr has it | fixed |
| Recipients of a mail | per send and per draft, each address once | 100 | `400 bad_request` | fixed |
| Attachments of a mail | per send and per draft, together, those a draft keeps among them. The attachments of an original that is forwarded come on top | 25 MiB | `400 bad_request` | fixed |
| A mail as a whole | per send and per draft, as it is written, with everything a forward carries | 40 MiB | `400 bad_request` | fixed |
| Lifetime of an API token | per token, `expires_at` | 3650 days ahead | `400 bad_request` | fixed |
| A send at a set time | per send, `send_at` | at most 30 days ahead, a minute in the past at most, with a time zone | `400 bad_request` | fixed |
| Failed sign-ins per address | wrong API tokens, wrong UI passwords, wrong codes of a second factor, the password or code asked again before a step such as the recovery key, and links to attachments that do not hold, alike | 10 in 15 minutes lock the address for 15 minutes | `429 rate_limited` for a wrong credential, the UI names the minutes. A valid token passes. A link answers `404`, a valid one too | `MAILBOX_SERVICE_SIGN_IN_FAILURES`, `MAILBOX_SERVICE_SIGN_IN_LOCKOUT_MINUTES` |
| A link to an attachment | per link | once, for 120 seconds | `404`, the same for every refusal. `502` where the mail server failed: the link holds | `MAILBOX_SERVICE_LINK_SECONDS`, fewer with `expires_in` |
| Failed sign-ins per name | UI password, the code of a second factor, the password or code asked again before a step such as the recovery key | 10 in 15 minutes, from any address, make the name wait 1 minute | `429 rate_limited` | the same failures, `MAILBOX_SERVICE_SIGN_IN_NAME_WAIT` |
| Password hashes | at once, for the whole service | 2 | the next one waits | `MAILBOX_SERVICE_PASSWORD_HASHES_AT_ONCE` |
| UI session | per session | ends after 8 hours without a request, and after 24 hours however used. A part of a page that reloads itself makes no request in this sense ([authentication](authentication/service.md)) | sign in again | `MAILBOX_SERVICE_SESSION_IDLE_HOURS`, `MAILBOX_SERVICE_SESSION_MAX_HOURS` |
| UI sessions | per user | 10 | a new sign-in ends the oldest | `MAILBOX_SERVICE_SESSIONS_PER_USER` |
| A secret shown once | per session, e.g. a new token or recovery codes | 5 minutes until the page that shows it | gone, make a new one | `MAILBOX_SERVICE_SHOWN_ONCE_MINUTES` |
| Code of a second factor | per pending sign-in, between the password and the code | 5 minutes, 5 wrong codes or passkeys | sign in again with the password | fixed |
| Wrong codes of an app | per user, from any address, at the sign-in and to confirm a step on the pages | after 5 none is taken for a minute, after 5 more for two, then twice as long each time, up to a day. A right second step clears nothing. A day without a wrong code takes 5 off the count, a new password or the second factor removed ends it | the pages name the minutes. A passkey or a recovery code passes | fixed |
| Second factor not confirmed | per session adding a device | 15 minutes from showing the QR code or asking the browser for a passkey | start again | fixed |
| Devices of a second factor | per user and method: TOTP devices, passkeys | 10 each | the page offers no further device | fixed |
| Sign-ins of an account with its provider, left open | per user and way, in the browser or with a code | 5 | a further one drops the oldest | fixed |
| Discoveries | per user | 10 in any minute, each domain's findings kept a day | `429 rate_limited` | `MAILBOX_SERVICE_DISCOVERY_PER_MINUTE`, the day is fixed |
| Sends | per user and account, under a grant | `max_sends_per_day` in any 24 hours | `429 send_limit_reached` | the grant |
| Recipients | per send, under a grant | the grant's `recipients` | `403 recipient_not_allowed` | the grant |
| Cursors of `GET /v1/messages` | per user, and for the whole service, in memory | the last 50, and 1,000, each for a day after its last use | `400`, "invalid cursor": the list starts again | fixed |
| Pages of an account read for one page of `GET /v1/messages` | per account, per request | 10 | the page is shorter, or empty, with a `next_cursor` to read on | fixed |

Towards the mail servers:

| Limit | Counts | Default | Past it | Set by |
|---|---|---|---|---|
| IMAP and POP3 pace | per account, commands and SMTP sends. A read of summaries by id counts once per folder it touches, on POP3 once | 60 a minute, 10 at once | the request waits | `MAILBOX_SERVICE_IMAP_REQUESTS_PER_MINUTE`, `MAILBOX_SERVICE_IMAP_BURST`, the account's `max_requests_per_minute` |
| Unreachable server | per IMAP or POP3 account. A send over SMTP is tried once and neither starts the pause nor waits for it. A send through the outbox is tried again, see the row below | 3 attempts with backoff, then a pause of 30 seconds, doubled up to 15 minutes | `502 provider_unavailable`, the account shows `unreachable` | `MAILBOX_SERVICE_IMAP_ATTEMPTS`, `MAILBOX_SERVICE_IMAP_FIRST_PAUSE`, `MAILBOX_SERVICE_IMAP_LONGEST_PAUSE` |
| Outbox attempts | per send put into the outbox | again after 1, 2, 5 and 15 minutes, then every 30, while the provider is away or busy or refuses for now, every 30 minutes while a sign-in is refused, once a send limit frees up, all for 48 hours from when it is due. One of unclear outcome looks into the sent folder after 15 minutes | the send fails, its draft stays, a webhook hears `message.send_failed` | `MAILBOX_SERVICE_OUTBOX_RETRY_HOURS`, the steps are fixed |
| Rejected login | per account, SMTP included | no new attempt until the credential is replaced or the account is verified | `502 provider_auth_failed`, the account shows `needs_reauth` | fixed |
| Watched accounts | for the whole service | 50 at once, an IMAP one waiting in IDLE in a thread of its own, a JMAP one on its event source | further accounts are polled only | `MAILBOX_SERVICE_SYNC_WATCHERS` |
| Microsoft Graph | per account | 4 requests at once for a read of summaries by id, and a pause as long as Graph's `Retry-After`. Requests of a JSON batch that Graph puts off with `429` are asked again one by one, up to 3 times in all, and not at all when Graph names a wait above 10 seconds | the request waits, or `502 provider_unavailable` | Graph |
| Gmail API | per account | 8 requests at once for one listing or a read of summaries by id, and a pause as long as Gmail's `Retry-After`. Gmail's own quota is 250 units a second per account. A `403` for the quota counts as busy. An error of Gmail's own side, such as `500 backendError`, is tried twice more after a pause of up to 1 and 2 seconds, where the request changes nothing when it runs twice | the request waits, or `502 provider_unavailable` | Gmail, the 8 are fixed |
| One step towards an IMAP, POP3 or SMTP server | per step, its login and its attempts together, beside the 30 seconds of each read, 300 for the answer to a mail sent | 300 seconds, 900 for a send, 10 for a probe. A read in which nothing arrives may end 30 seconds later. At a stop of the service the requests under way have 30 seconds, then each is cancelled. A step has 5 seconds more and a send 60. Whatever stops the service should wait 100 seconds before it ends the process, as the compose files do | `502 provider_unavailable`, a send that may be out is looked for. The server rests as one that did not answer | fixed |
| What an IMAP or POP3 server sends in answer | per call, whatever size it states | 80 MiB of an IMAP server, 41 MiB and 2,000,000 lines of a POP3 server | `502 provider_error`, the connection ends | fixed |
| JMAP server | per account | as many requests at once as the session's `maxConcurrentRequests`, 4 where it names none, and a pause as long as its `Retry-After` | the request waits, or `502 provider_unavailable` during the pause | the server |
| Webhook posts | per webhook | 8 attempts, 30 seconds after the first failure, doubled up to 1 hour, 10 seconds for the whole post | the events are dropped | `MAILBOX_SERVICE_WEBHOOK_*` |

The MCP server's own, towards the model:

| Limit | Counts | Default | Past it | Set by |
|---|---|---|---|---|
| An attachment | per `get_attachment` | 10 MiB for an image, a PDF or text | refused | fixed |
| An attachment as the file itself | per `get_attachment` with `as_file` | 20 MiB, any type. A client may take less in one result | refused | `MAILBOX_MCP_AS_FILE_BYTES`, 50 MiB at most |
| Files handed over as themselves | for the whole MCP server | one at a time, until its client took the answer. The next waits 30 seconds for its turn. With `passthrough` and `oauth` the turns go round by user, so a user's further files wait behind the others' first | refused | fixed |
| Writing an answer | per answer of the MCP server over HTTP | 60 seconds until the client took it. A stream that stays open is held to it for each message, not for the time between | the connection is closed | fixed |
| An image | per `get_attachment` | 5 MiB as an image | named only | fixed |
| PDF pages | per `get_attachment` | 10 pages, 4 megapixels a page and 12 together | refused above 10, smaller images | fixed |
| Rendering a PDF | per `get_attachment` | 30 seconds, one PDF at a time | refused | fixed |
| A side of an image or a PDF page | per `get_attachment` | 8,000 pixels | an image is named only, a page comes smaller | fixed |
| A subject, a name and a file name of a mail | each | 1,000 characters | cut | fixed |
| The addresses of a header and the attachments of a mail | per mail, each header by itself | 50 | the rest counted in a note | fixed |
| Files fetched to attach | for the whole MCP server, and with `passthrough` and `oauth` per caller as well | 8 at once, 2 of them for one caller | one more is refused at once | `MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE`, `MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER` |
| Open MCP sessions with `passthrough` and `oauth` | per user of the service | 50 at once, one without a request for 30 minutes ends | `429` with `Retry-After` for one more, the open ones go on | fixed |
| Mails in one change | per `update_messages` | 100 | refused | fixed |
| Mails of a conversation | per `get_thread` | the newest 20, which share `max_chars` | the older ones are left out | fixed |
| Hits of a search or a list | per call, `limit` | 50 at most | refused | fixed |
| Changes of `whats_new` | per call, `limit` | 200 at most | refused | fixed |
| New files of a mail | per `create_draft`, `update_draft` and `send_message`, together | 25 MiB, held before the service is asked for a file by its `source` | refused, nothing saved or sent | fixed, the service's |
| Fetching a file to attach | per URL, one after another | 30 seconds to connect and read, status 200 alone, no redirect followed, nothing compressed | refused, nothing saved or sent | fixed |

Every `429` carries `Retry-After` in seconds. A limit of `0` switches the
limit on requests off. The other limits can be set, not switched off.

## 2. A request, step by step

The limits apply in this order. The first that refuses answers.

1. **Before the app.** A request without a credential counts against its
   client address. A credential is any `Authorization` header on a path
   under `/v1` or a session of the UI the service knows. A request under
   `/v1` that no valid token counted in step 2, a wrong one or a path
   that does not exist, counts against its address when it is answered,
   and is answered `429` when none is left. `/health` is never counted,
   `/v1/health` counts as every route of `/v1`.
   A request to a link, `/v1/links/...`, counts against its address at
   once, whatever it carries, and is answered `404` when none is left.
   So does a step of a sign-in, `/ui/login`, `/ui/login/code`, the
   way back from a provider, `/ui/oauth/{provider}/callback`, and the
   way of an app to its sign-in and consent, `/ui/connect/login` and
   `/ui/connect/consent`, even with a session, since none of them
   reads it.
   A file a page loads, under `/ui/static` or `/ui/docs/static`, counts
   against a limit of its own per address, four times as large, when the
   request carries no session, and not at all with one. So the files of
   the pages of a sign-in leave its steps their tries.
2. **The credential**, in the API before a byte of the body is read. So a caller
   it does not know cannot make the service hold one.
   - API without a token: `401`. It counted against its address in
     step 1, and counts no failure.
   - API with a token: a wrong, expired or revoked token counts a
     failure for the address and answers `401`, or `429` while the
     address is locked out. Another scheme than `Bearer`, or a bearer
     without a token, is a wrong token. A valid one passes, locked out or not, and
     counts against the token.
   - API with the token of a connected app
     ([concept/connect.md](concept/connect.md)): as with an API token, and a valid one counts against its user and
     app. A refused one counts a failure as well, and answers `401` also
     while the address is locked out, so that its app renews it. During
     the lockout it counts nothing. The
     authorization server away answers `503` and counts no failure.
   - A link to an attachment: an address locked out gets `404`, for a
     valid link too. A link that does not hold counts a failure for the
     address and answers the same `404`. A link a connected app made
     asks the authorization server once its secret matched. An ended
     connection is a link that does not hold. The server away answers
     `503` and counts no failure.
   - UI with a session: the request counts against the session, a
     step of a sign-in against its address (step 1).
   - The UI's sign-in form: the address's lockout and the name's wait
     first, then the password is hashed, two at a time. Both are asked
     again once the hash is there. So forms sent at once learn the
     outcome of 10 passwords and no more, and the others answer that the
     limit is reached, right or wrong.
3. **While the body is read.** A body above 40 MiB is refused as soon as
   it grows past the limit. In the UI the limit is 64 KiB for what
   anyone can send: a step of a sign-in, and a form without a known
   session. Some pages read the fields of a form before they check the
   session.
4. **The domain.** Rights first (`403`, or `404` for an account the
   caller may not see). Then the discovery limit, or the send limit,
   where only mails that went out or may have count.
5. **The mail server.** The account's pace makes the request wait. A
   rejected login, an unreachable server or a pause Graph, Gmail or a
   JMAP server asked for refuses it.

## 3. How they work together

**Refused or slowed.** The limits towards the callers refuse at once and
say when to come back. The pace towards a mail server makes a request
wait instead, so it takes longer. A waiting request holds a worker
thread. A client that works on one IMAP account meets the pace of 60 a
minute before its own limit of 120, as far as its requests reach the
server.

**A wrong token.** A request with a bearer token under `/v1` passes the
limit per address, and a wrong token is left to the sign-in throttle.
The token of a connected app that is not taken counts as a wrong token,
but answers `401` also from an address locked out: many apps reach the
service through one MCP server, and an app renews its token only when it
reads `401`.
After 10 failures within 15 minutes the address is locked out for 15
minutes: every wrong token from it answers `429`, without being told
that it is wrong. A valid token passes during the lockout and clears no
failures. A token cannot be guessed, so the lockout hides nothing a
valid token could reveal, and a client with a stale token behind an
address it shares with others must not stop them. A session of the UI
is not checked against the lockout either. Only a successful sign-in in
the UI clears the failures of its address. An MCP server whose callers
bring their own token answers a token the service refused with `401`
for the default window of 15 minutes without asking again, so one
caller's stale token does not lock its address out.

**A link.** Its secret has 128 characters, so it cannot be guessed
either. A link that does not hold counts as a wrong token, and every
refusal is the same `404`: a locked-out address learns nothing, not even
that it is locked out.

**Guessing a password.** A sign-in in the UI takes two requests without
a credential: the page and the form. With 30 a minute per address that
allows about 15 attempts a minute, and the tenth failure locks the
address. The limit per name covers guessing from many addresses: 10
failures at one name make it wait a minute, from anywhere, so its owner
is never locked out for long. It holds for forms sent at once as for
forms sent one after another. Two hashes at a time keep a flood of forms
from taking the memory. The others wait.

**Guessing a code.** A user with a second factor gets no session for the
right password, only a pending sign-in for five minutes. Each wrong code
counts as a failed sign-in for the address and the name, and the fifth
ends the pending sign-in: the next try starts with the password again.
The brakes are cleared once the code is right, not before. A code of six
digits has a million values, of which three are taken at a time, one
step either way. Whoever guesses knows the password and may come from
many addresses, so the brake that counts is the wait per user, which
grows with the wrong codes (decided 2026-12-22): 55 codes are
checked on the first day and 5 on each day after it, whatever the
addresses and however often the owner signs in meanwhile. That is a
chance of about 2 in 10,000 on the first day and of 6 in 1,000 in a
year ([AUTHENTICATION.md](AUTHENTICATION.md)). The
owner is not kept out: a passkey and a recovery code pass meanwhile. A
new password ends the wait, as whoever guessed knew the one before, and
so does the second factor removed.

**Many clients at one address.** Behind a reverse proxy the service sees
the proxy's address, unless `MAILBOX_SERVICE_FORWARDED_ALLOW_IPS` names
the proxy. Then every visitor shares the 30 requests a minute without a
credential and one lockout. Signed-in callers keep their own limit per
token or session, and a lockout of the shared address stops only the
wrong credentials behind it: a client with a stale token is refused,
the others pass.

**The MCP server.** It calls the API with one token, so all its tools
share one limit of 120 a minute. At start it asks `/v1/health` for the
version and `/v1/me` for its rights. While it runs it asks both again
every `MAILBOX_MCP_RIGHTS_SECONDS`, 60 by default, and when a tool is
refused for a missing right, at most every 5 seconds, unless the
setting is 0: then it asks only at start. Each request counts against
the token like any call. Past the limit
the model reads "too many requests, try again in N seconds".
With the program `passthrough` of the MCP server each client brings a
token of its own, and each token has its own 120 a minute. The server asks
`/v1/me` once per token and interval. A wrong token of a client counts
as a failed sign-in of the MCP server's address, so a lockout of that
address stops wrong tokens alone, and a valid one passes, as for many
clients behind one address above. With the program `oauth` each assistant
brings the token of its connection, and all of them reach the service
from the MCP server's address. A token of a connection that is not
taken answers `401` also while that address is locked out, so an
assistant renews it.

**A monitor.** Prometheus asks `GET /v1/metrics` with one token, and
each scrape counts against it like any call: one every 15 seconds takes
4 of the 120 a minute. A wrong token of the monitor counts as a failed
sign-in of its address, like any other.

**Sending.** A send passes the limit on requests, then the grants: their
recipients and their `max_sends_per_day`. A recipient no grant allows
answers `403 recipient_not_allowed`. A refused or failed attempt
sent nothing and does not count. A send whose outcome is unknown, such
as one whose connection broke while the server took it, may have gone
out and counts, and so does a direct send still in progress. A repeated
request with the same `Idempotency-Key` within 24 hours answers the
first result, or `502 provider_unavailable` where the first may have
gone out, and sends nothing again. After a send that failed or was
refused it runs anew. Its SMTP connection passes the account's pace
like any IMAP command. A send through the outbox is checked with the
rights of the user who queued it at each attempt, and a reached send
limit makes it wait for its next attempt.

**Discovery.** It counts per user, 10 in any minute. A domain looked up
within the last day is answered from the cache, and no source is asked
again. The mail servers found are still read, four at most, and the
lookup still counts.

**The log.** Each limit writes one line when it engages, not one per
refused request: a lockout when it starts and when it ends, a limit on
requests when a caller first runs out. It engages anew once the caller
kept within it for as long as its burst takes to fill, about 30 seconds.
One that goes on above its rate stays one line, though a request of it
passes now and then. At 2 or 3 a minute the burst is one request, so
each that passes counts as a new start. The limit on sends is the
exception: each send it stops writes a line, and a record in the audit
of sends. The access log has every refused request.

## 4. State

The limits on requests, the sign-in throttle, the wait on wrong codes of
an app, the pending sign-ins, the discovery counts and the paces are
kept in memory, in the one process of the service. A
restart forgets them. Each is capped, so spoofed addresses cannot grow
the memory: 10,000 addresses or callers, the one idle longest forgotten
first, and 1,000 domains in the discovery cache. The sign-in throttle
forgets failures before lockouts, and of the lockouts the one that ends
soonest.

The send limit counts the audit of sends in the database, and the
results of an `Idempotency-Key` are stored there for 24 hours. Both
survive a restart.
