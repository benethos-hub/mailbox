# UI: the workflows

Part of [UI.md](../UI.md): section 6.

## 6. Workflows

### 6.1 Connecting an account

Starts with the address and nothing else. One page, three steps, the
next step appears under the last one:

1. **Address.** One field, **Look up**. The lookup asks the discovery
   sources (CONCEPT 5.8) and, from the domain, which OAuth providers this
   deployment offers. It answers the page itself, no redirect: it
   changes nothing, and the address stays out of the access log.
2. **How to connect.** One card per way, the recommended one first:
   - a provider the deployment signs in with (Microsoft, Google):
     **Sign in with Microsoft**, the address as the login hint, no
     password field, and beside it **Sign in with a code**. That one
     opens a page with the code and the provider's link, which asks
     every few seconds by htmx and goes on to the account once the
     person signed in. **Check now** asks without script. Where the
     provider cannot send the browser back, as with the project's app
     away from localhost, only the code is offered. Google offers no
     code for Gmail: **Sign in with Google** stands alone. A sign-in
     at the provider that fails goes back where it began (2026-12-22): the
     connect page with the address in its field, the account's page
     for one signed in again. The messages name the provider as its
     button does, Google for Gmail, and a sign-in that is done says
     **connected**, or **signed in again** for an account that was
     connected before
   - a provider found with servers: the password field, then
     **Display name**, optional, a name for the account in the lists
     here, the servers folded under **Servers**, and whether the source
     is trusted. The cursor stands in the password of the first such
     card (2026-12-22), and in that of the first card set up by hand
     where nothing was found. Which source found a way stands under
     **What the sources answered**, not in the head of its card
   - nothing found: the first card to set up by hand open at once, with
     the server fields
   One card per kind set up by hand is always there: **Set up IMAP by
   hand**, **Set up POP3 by hand** and **Set up JMAP by hand**, each
   with what to know of its kind. They are folded. Only the first one
   is open when nothing was found. A kind of account the deployment does not offer is not shown
   at all.
   Where no source names a provider the deployment signs in with, its
   **Sign in with** stays offered: a custom domain can be at Microsoft.
   Not where a preset knows the domain: that domain is the provider's
   own, and no other sign-in is shown.
   Where a way was found, everything else stands behind one closed
   line, **Other ways to connect**: the sign-in no source named, the
   cards set up by hand and what the sources answered. The page then
   shows the way found and that line. Where nothing was found, they
   stand on the page itself, as before (2026-12-14).
3. **Connect.** The domain tries the servers before storing anything.
   Success lands on the account page with **connected**. A refusal comes
   back to this page with the fields kept, in the card **2. Try again**
   (2026-12-22). The reason stands under the password where the
   provider refused it, at the field a setting cannot be, such as a
   port, and else at the top of the card (2026-12-24). Its fold
   **Servers** stays closed where the provider refused the sign-in, the
   servers were right, and opens where they could not be reached or
   were refused here. Under the card **Other ways to connect** looks
   the address up again.

After connecting, the account page's **Change** card edits the servers,
the display name, the password and the name of the receiving server,
for IMAP, POP3 and JMAP accounts.
The servers stand in a fold **Servers**, open after a refused change
and after a look into the mailbox. There **Look in the mailbox**, under
the field of the receiving server's name, shows the page again with what
was typed, the password apart (2026-12-24), and with the names receiving
servers wrote into the newest ten mails, each with a copy button, how
many mails carry it and in how many it is on top, for the field of the
receiving server's name. It shows for whoever holds
`list_server_names` as well as `update_account`.
The page reads nothing from the mailbox without it.
OAuth accounts have
**Sign in again** and, where the provider offers codes, **Sign in again
with a code** instead of a password.
An account that needs attention carries its fix in its notice at the
top (2026-12-22): **Sign in again** where the provider no longer
accepts the token, **Verify** where it could not be reached. **Verify**
says in its tooltip what it does, and a refusal stands in the
provider's words, without a prefix that called every refusal
unreachable. **Look in the
mailbox** reads through `server_names`, as
`GET /v1/accounts/{account_id}/server-names` does.

### 6.2 Creating, changing, removing

The same places on every record, from 4.2: create from the list's
primary action or from the plus of the card the entry belongs to,
change in the Change card or with the pencil on the entry's row, remove
in the Danger card or with the bin on the entry's row. A folder's
pencil sits at the folder shown: a new name saves at once, another
place inside asks first. Folders with a role (inbox, sent, ...) have
neither, and one line under the folders says where a folder is
changed. What the page knows will be refused is not offered: a role
some user holds names them in its Danger card, "Held by guest. Take
the role from them first.", with a link to Users filtered by the role,
and a folder that holds messages or folders says so in place of its
bin, "Holds 12 messages. Only an empty folder can be deleted." The
same words everywhere:
**New**, **Create**, **Save**, **Cancel**, **Remove** for things that
exist elsewhere (an account, a webhook), **Delete** for things that
exist only here (a user, a role, a folder), **Revoke** for a token.

### 6.3 Users, roles, tokens

New user: name, an optional description of one line, where it signs
in, roles as tick boxes, grants in the grant editor. A template is no tick box, but where the user holds one.
**From a role** with **Import**, right of **Add a grant**, loads a role
into the form, on New user, New role and the page of a user: its
grants are added as rows without their accounts, marked with the role,
the cursor in the first of them, and nothing is stored before the
form's button ([PERMISSIONS.md](../PERMISSIONS.md) 8.7). The hint
under Roles tells the two apart: a ticked role is held and its rights
follow it, an import copies its grants once. A loaded row asks to
check its folders only where it holds folders. **Signs in to** is "the API only" by default, or "the UI
and the API" (CONCEPT 7.5, the UI sign-in switch). With the UI, a
tick box, set at first, has the service make a one-time password and
show it once, as a token. The box shows for a caller with
`set_password`, and only while "the UI and the API" is chosen: hidden,
it is not sent (2026-12-12). A new user of the API only lands on its
tab Access with "x created. It has no token yet: make one below.",
where the first token is made, for a caller who may make one. The
Users list names a user by its name
and roles, without its id, and its description on a line under the
name, cut at 60 characters with "…" and then whole as the tooltip
(macro `sub_line`). The card You of the Overview shows it under the
name as well, the head of the user's page whole, and a role's page as
the tooltip of each user that holds it (2026-12-22). The search of
the list, "Name or description", finds in both. A list of accounts, users, roles or webhooks
names its count once, in the head of its card.

A user that signs in to the API only has the tag **API only** in the
list and on its page, and the list filters by it. Its page has no
Password card. The card **Change rights and sign-in** switches the UI sign-in in its field
**Sign-in** with the same two choices as New user, "the API only" or
"the UI and the API", beside the tick for disabled, but not for the
signed-in user itself. On the tab Access a link **Change** beside the
fact "To the UI" leads to that field. Switched on, the Password card
offers a one-time password. While the user has a password, it asks
first, as Set password beside it does: "Replace this user's password?
The old one stops working at once." The Users list ticks users and disables,
enables, gives or takes a role of all of them at once: each change goes
through the domain as one change of that user would, recorded per
user. All or nothing (4.1): where the caller may not change one of
them, none changes and those are named with the reason. Nobody
disables itself that way either. New role is an editor page too. It takes the path
`/ui/roles/new`, so a new role cannot be named `new`. Only one stored
before that rule can be, and the UI cannot open it. It offers four
templates, Reader, Agent, Sender and Operator
([PERMISSIONS.md](../PERMISSIONS.md) 8.7), each a button that adds its
grants to the form and keeps what was typed, and **Empty form**, which
asks first while something was typed. It loads a role as the pages of
a user do: the id is typed, and a loaded grant may stay without an
account. Nothing is stored until the role is created, and Sender wants
the recipients named. A grant a template or an import filled shows
open, and so after a refusal, as on the page of a role. The card
Grants says before Create that a role with no account in any grant
is a template nobody holds. The page Roles tags a template, and the
page of one says what it is.

The user page has four tabs, each an address of its own (`?tab=`),
drawn by the service, in this order: **Settings**, **Rights**,
**Access** and **Activity**. Without a tab named, the person's own page
opens on Settings and another user's on Rights, and a form of Rights
comes back to Rights (2026-12-22). **Rights** holds the facts, the effective rights
and the card **Change rights and sign-in**, which no longer holds the name, titled **Change rights** on the person's own page, where it holds no sign-in (2026-12-22), **Access** with the sign-in (to the UI, the second
factor, the last sign-in, and for the person's own page a link to the
tab Settings, where the password changes, and one to Second factor). In the effective rights, accounts with the
same rights and the same sending share a row that names them, "every
account" when all accounts share it and it holds just what the grants
on every account give, as an account added later would get
(2026-12-12). The tab **Settings** starts with the card **Name and
description**, saved by whoever may change the user ([pages.md](pages.md)
3), and shows the user's **Addresses to
fetch files from**, which the MCP server may
fetch a file to attach from for that user beside those of the
installation (the setting `attach_urls`). Whoever may update the user
edits the list in the card and saves it once ([pages.md](pages.md)
4.2), each address held to the rules of the setting, after their own
password once more, and a code or a passkey with a second factor
(2026-12-21). The card of the rights asks no password
and leaves the list as it is. A person with `set_own_attach_urls`
keeps their own on the same tab of their own page, with the same
proof, and the tab holds their password and time zone as well
([pages.md](pages.md) 3). The API reads a list and changes none. The page Password asks for the current
password and the new one twice, and with a second factor that factor
too, but not at the forced change after the sign-in. The Access tab
holds as well the Password card for another user, its
devices, the tokens and, while the service names an authorization
server, the connected apps (6.8). The last tab is **Activity**. The Danger card stays below
the tabs, the same on each. A form that comes back refused shows its
tab. Activity is the user's newest ten activities of the audit, for
`audit` in `service`, with links to all of them and to what was done to
the user. A role's page has no tabs: facts, **Change rights**, Danger. Its
heading is the role's name, as a user's is the user's (UI.md 8). In
the Roles list the count of a role's users links to the Users list
filtered by that role. A token is
created at the head of the Tokens list and shown once.

The grant editor, on a user's and a role's page alike, shows one line
per grant as it reads. Its pencil unfolds the grant's fields under it,
its bin marks it removed, struck through, a tick box under the icon,
and the line then says "removed at Save · click the bin to keep it",
shown by the tick alone, with no script.
**Add a grant** at the top unfolds an empty grant, and with the script
adds a further one at each click, each with a bin that takes it out
again. Without the script the empty grant shows, one more at each
Save. Nothing is stored before the one Save of the card of the rights. A fold
names what it holds: **Grants · 1** stands open, **Service rights · 2**
folded, and **Limits · at most 5 a day, folders** names the limits set.
On New user the grants come before the service rights. In a grant's
fields the accounts, the rights and under them the single rights stand
open, as single rights widen a grant. Each right, of a grant and of
the service, is a tick on a line of its own with what it gives in
plain words beside it, "mail.read read mail, folders, threads and
attachments". Its operations stay the tooltip. Its limits (sends per day,
folders, valid until and send only to) stand in the fold **Limits**,
open when one of them holds a value, also after the form came back
refused (2026-12-12). Sends per day and Valid until stand side by side
in its first row, then each list on a row of its own, so a list that
grows moves only what stands under it (2026-12-21). The folders and the recipients are lists, as on
the page Settings ([pages.md](pages.md) 4.2): a row per entry with its
bin, the new entry as the last row, Enter adds it. They are saved with
the form, a refusal marks the field of the new entry.

The second factor ([AUTHENTICATION.md](../AUTHENTICATION.md)) has a page of
its own, **Second factor**, reached from the foot of the sidebar and the
person's own user page. The line under its title says with a tag
whether the second factor is on or off. It has a card per method of the
second factor and one for the recovery codes. The card **Authenticator app (TOTP)**
lists the devices with their name, when each
was added and last used. **Add a device** asks in a dialog for its name
and the password, and with the second factor on already that factor,
then shows the QR
code with the key as text and a field for the first code, in two
numbered steps, Cancel beside the button. The first
device brings the ten recovery codes, shown once, with a button that
copies them all and offered as a text file to download. The pencil on
a device's row takes the new name, its bin the password and a code in
the dialog. A passkey's row works the same way: devices and passkeys
are each removed at their row, with the same dialog, and neither list
has a batch. The
Recovery codes card says how many are left, and **Make new codes** in
its head makes new ones after the password and the second factor in a
dialog. New ones show once in a card of their own, **Your new recovery
codes**. Another user's page lists its devices to a user with
`get_second_factor`, with **Remove** for one to a user with
`remove_totp_device`, as the bin on its row, and **Remove the second
factor** to a user with
`remove_second_factor`. After the password, a user with a factor sees
the code page, **Confirm it is you**, outside the layout as the
sign-in is.

Every step that asks for the second factor shows one method at a time
(`components/factor.html`), in a group named **Confirm it is you**: a
passkey where the user has one and the browser makes them, else the
code of an authenticator app, else a recovery code. The passkey is a
framed block that says what the browser will ask, the code fields set
their text in the monospace font. **Try another way** lists the methods
of the user, each a button with a line that says what it is, and a pick
shows its field. A passkey picked there asks the browser at once when
the form lacks nothing else. Where the passkey shows, the form's own
button asks the browser for it, then sends the form with the button
that sent it, its name and value along, such as `step=save` of the
Save of Settings (2026-12-22). A passkey picked under Try another way,
where no button was pressed, sends with the dialog's own button, as
Enter there does. A page offers one challenge for all its steps: the
session keeps the last one offered. While the browser
asks, the buttons are locked and a notice says it waits. A passkey not
used says so in that notice. While the list shows, the form's buttons
are locked until a pick. Nothing stores the method used. After a wrong
code the code page, a dialog opened again and the page Password show
the field of that code first again. Without
`passkey.js` the field of the first code shows alone, and it takes a
code of the app and a recovery code alike.

A dialog of the second factor whose form is refused, a wrong code or
password, opens again on the page that follows, the message in it and
not at the top of the page, but for Change password: its refusal stands
at the top with the dialog closed, since the new password is typed anew
([pages](pages.md)). Without JavaScript the dialogs and the
forms of a row stand open in the page, and the buttons that open and
close them are hidden. On a phone the description in the head of a
card has a line of its own under the title.

The card **Passkeys** works as the one of the authenticator apps.
**Add a passkey** asks in a dialog for its name and the password,
and with a factor on the second factor, then shows **Make the
passkey**, which asks the browser, Cancel beside it. `passkey.js`
offers a passkey only
where the browser makes passkeys, and the page says so where it makes
none, at an address or over HTTP. Another user's page lists its
passkeys beside its devices, with **Remove** to a user with
`remove_passkey`.

### 6.4 Webhooks

The list shows the URL, the events, the accounts, the last delivery and
the last error as a red tag with the reason. New webhook from the list:
URL, events as tick boxes, each with a short line on what it tells the
receiver, and the accounts as two choices, **Every account you may
read, also later ones** and **Only these** with the tick boxes of the
accounts under it (2026-12-22). With the script the two exclude each
other: Every account takes the ticks away, and a tick chooses Only
these. A form that sends both, as a page without the script can, is
refused and keeps what was ticked. The secret is shown once on the detail page after creating, as a
token is, in the card **Your new signing secret**. The detail page has
the facts, the last deliveries, the Change card, the card **Signing
secret** and Remove. Before its first post a webhook is "not tried yet",
in the list and on its page, and never "ok" (2026-12-22). A delivery
shows its whole id, cut to its start by the stylesheet, with the whole
as its title and a button that copies it. The service keeps the last
20 attempts of each webhook: when, the events, the receiver's status
code and the error. The Change card holds the fields of New webhook,
filled. Saving keeps the deliveries, where the posts stand and the
secret. **New secret** asks first, since the one before stops at once,
and shows the new one once, as after creating.

### 6.5 The state of the service and the recovery key

The state of the service has no page of its own. The Accounts list shows each account's
status, last sync and last error, and in the column Outbox the sends
that wait and those of the last day that failed or whose outcome is
unknown, each count a link to the outbox where the person may open it.
The overview's Service card shows the worker and, while the service
names one, whether the authorization server of connected apps
answers. The Webhooks list the
webhooks with their last delivery, and the dots of the sidebar say
where to look (3). The table of the Accounts list and the Service card
ask for their state again every 30 seconds, with the filter and the
page shown, and swap themselves alone. While the tab is hidden they do
not ask, and they ask at once when it shows again. They keep the place
of the person: they do not dim while they ask, do not ask while the
focus is inside them, and a table scrolled sideways stands where it
stood after the swap (2026-12-22). A reload that fails leaves what the
page shows, and asks again. Such a reload asks
nothing of a provider, only the authorization server whether it
answers, and does not count as use of the session
([AUTHENTICATION.md](../AUTHENTICATION.md)). The worker keeps its last
pass and each account's last sync and last error in memory, so they
are empty after a restart until the first pass. `GET /v1/status`
answers the same for the API.

The recovery key page shows the key once after **Show**, with the
warning of the CLI, and only to a user with `admin`. **Show** asks in a dialog for the user's password again, and for the second factor when the
user has one ([AUTHENTICATION.md](../AUTHENTICATION.md) 7). The key is never
stored or logged, the log only says that it was shown and to whom.

The Audit page lists the audit of administration of
[AUDIT.md](../AUDIT.md), newest first, to a user with `audit` in
`service`: sign-ins, failed ones and refused tokens, and who changed
users, tokens, roles, accounts and webhooks. Each row has the time, who
and how they came, the activity and what was done, and the outcome. An
id inside what was done shows its start, the whole as its title, and
the time does not break. What was done links to the page of its
record, a user, an account, a webhook or a role, while the record
exists and the reader may open that page (2026-12-22). An icon at the
row's end, **Everything about this record**, narrows the list to the
record of the row (2026-12-12), and is left out on the list narrowed to
it. Where it gets its word back, in a narrow window, the word is the
shorter **This record**, so the column that stays at the right edge
leaves the outcome in view. The card of a user's activity links the same way. What is stored
and what the API answers stay whole. Unlike the log it outlives
a restart, for `MAILBOX_SERVICE_AUDIT_DAYS` days.

The log page lists the newest lines of the service log, newest first,
to the same admin alone: they name users, client addresses and
accounts. The service keeps the last 1000 lines of requests and the
last 1000 others of its process in memory (2026-12-23), so a warning
stays however many requests come after it, and the page starts empty
after a restart. Each line has its
time, level, source and message, a traceback with it, and every secret
the service holds masked (CONCEPT 7.4). The filter bar searches the
message and the source and sets the least level.

The Settings page shows the settings the service reads while it runs,
to a user with `settings.manage` in `service` (CONCEPT 7.10): a card
per group, folded, with its description and a tag "2 not default"
where some of its settings are not at their default. **Open all**,
**Fold all** and one link **Changes in the audit** stand in the head of
the page. The bar above the cards is the bar of every list
(4.5): a search field lists the settings that hold its words under
their groups, opened, the filter **Group** shows one group and **not
default** the settings not at their default. Each filter is a chip
and a load of the page, as the search.
Each setting with its value, a tag `default`, `from the configuration`
or `changed here`, its variable and a line of help. The configuration
is the settings file and the environment together, one word on the
page, explained once in its head. A secret shows set
or not set, never its value or the path of its file. The settings read
at the start alone are not on it but the two of the card **This
installation**, which change in the configuration with a restart.

Every card changes its settings while the database is their source,
**Connected apps** with the mark experimental, all in one form of the
page saved at once (4.2): a tick for a yes or no, a field for a number,
a choice for one of a setting's values, such as the level of the log, a
field per entry of a list with **Add** and a bin, and **Reset to
default**. **Save** and **Discard** stand at the head with the count of
the changes, shown once something is changed. A changed field is
marked, a folded card counts its own, and **Open all** and **Fold all**
keep what was typed. The Save shows a refused value in its field with
its rule, or else a dialog that lists each change, the value now and
after, and says what it ends: a limit set to 0 is off, a shorter
session time ends older sessions at their next request, a shorter time
to keep records removes the older ones within the hour, for good, and
an interval of 0 switches the syncing off. The dialog asks for the
password once more, and for the second factor when the user has one,
once for every change. The changes are saved together, with one
message, and each is in the audit, which the link **Changes in the
audit** opens. A wrong password keeps what was typed. An entry the
configuration names is tagged `from the configuration` and has no
field.

Two steps stay their own, each with its dialog. **Take from the
configuration** takes the value the configuration names for one
setting. The card **Connecting accounts** changes the app of each
provider: **Change the Microsoft app** and **Change the Google client**
take the client id, the secret in a field that is never filled, empty
to keep the one of the same client id, and for Microsoft who may sign
in. The dialog says how many accounts of the provider, of every user,
a new client id, another tenant or a removal asks to connect again. A
new secret for the same client id is tried on a connected account
first: one the provider refuses is not written, and the message says
whether it was tried. **Remove** goes back to the project's app or ends
Gmail over the API, **Take from the configuration** names the line
that still holds the secret. These steps wait while the form holds a
change, and the page asks before it is left with one. While the
configuration is the source a card at the top offers **Take into the
database** with the same dialog. The other cards say that they are read
from the configuration for now. A user who may read
the settings and not change them sees no field.

### 6.6 Writing mail

A message's page offers **Reply**, **Reply to all** and **Forward**,
each opening the form of a new message with the original named. A forward goes quoted in
the text or as an attachment. The form shows who gets the answer and
what it answers: To, Cc and Subject filled as the service would fill
them from the original, a line From with the account, and a fold **The
original** with its text. The question of Send and of Put in outbox
names the recipients the fields hold (2026-12-21). The form takes the text, an HTML version if
wanted, and files. **Send** asks first and sends at once. While To,
Cc and Bcc are empty on a new message it does not ask: the service
refuses it and marks the field. **Save as
draft** stores it, and a stored draft opens in the same form to save,
send or delete. A draft is replaced as a whole and may get a new id from
the provider: the form goes on with the id the answer brings (U4). Each
time the form is shown it carries a new idempotency key, so a second
click on Send answers the first result, or that the first may have gone
out, and never sends twice. A refused form comes back with
what was typed and ticked, its files to be chosen again: a browser cannot
be handed files. A draft that was saved before its send was refused holds
them already and shows them (2026-12-22).

**Put in outbox** asks first and puts the message, or the draft, into
the account's outbox: it is kept as a draft and goes out in the
background, also while the mail server is away. **Send at** names when,
in the person's zone (3), at most 30 days ahead. It stands in a fold
**Send later**, open when it holds a time. Send with a time there sends
nothing and comes back with what was typed and a sentence that names
Put in outbox, on a new message and on a draft (2026-12-21): no button
of the form passes over a field the form shows. Cc and Bcc share one row, and
one line under the buttons says what each does (2026-12-12). The person lands on **Outbox**, reached
from the mail page and from Drafts too, and from a count of the
overview's service card for whoever may open it: each send with its recipients, when it is due, its
state and its tries, filtered by state. A send that waits has **Cancel
send**, for whoever queued it and whoever manages the account. A send
whose outcome is unknown says so: it is not sent again, and its draft
stays for the person to look whether it arrived. Sends lists the
outcomes of the outbox too, each with a link to it.

Drafts and the outbox name each other (2026-12-22). A draft that waits
in the outbox carries the tag "in the outbox" with its time, in Drafts
and in its folder, and its form says so: saved with a change, the send
is cancelled, since only what was put in the outbox goes out. The
outbox names each send by the subject of its draft, a link to it.

### 6.7 Changes, optional

A list of the change feed per account, newest first: event, message,
when. It shows what webhooks would have received, which helps when a
receiver reports nothing. Built last, if at all.

### 6.8 Connecting an app

> **Experimental:** it may change a lot or go away. [What that means](../../EXPERIMENTAL.md).

A person connects an app, such as Claude or ChatGPT, from the app
itself ([concept/connect.md](../concept/connect.md)). The app sends the
browser to the authorization server, which hands the sign-in and the
consent to the UI. The pages stand outside the layout, as the sign-in
does:

1. **The way in.** The server sends the browser to `/ui/connect/login`
   and later `/ui/connect/consent`. A page of this site sends it on, so
   the browser brings its session: one coming from another site leaves
   a cookie of `SameSite=Strict` behind. The page loads nothing.
2. **The sign-in.** Without a session, the sign-in of the UI with its
   second factor, then back. An app that goes back to a host the
   service does not allow is refused on a page of its own, and the
   browser stays here. A person who may not connect yet, without a
   second factor where one is asked, reads what is missing and a link
   to the page Second factor.
3. **The consent.** The name the app gave itself, marked as such. The
   hosts it goes back to, as the thing to judge it by. The person
   signed in. What the app will be able to do: every account the person
   may use with its rights, and the service rights. **Allow** and
   **Deny**. An app the person allowed before is not asked again.
   Under them a line for someone else signed in on this browser: "Not
   you? Sign out and start connecting in the app again." (2026-12-22)
4. **The way on.** Either answer goes on to the server through a page
   of its own, so no form leaves the UI: the content security policy
   lets a form go to this site alone. The app learns there whether it
   was allowed.

The apps a user connected are on the tab Access of its page, in the
section **Connected apps**: the name each gave itself, the hosts it
goes back to, since when it is allowed, and **End** with the
confirmation every removal has. Ended, the app is locked out at once
and what it left waiting in the outbox is cancelled, a send in its
attempt at that moment once the attempt did not send. The section shows
to the user itself and to a caller who covers the user, the button to
whom may end it. While the authorization server does not answer the
section says so, and the rest of the page stands. Deleting a user ends
its connected apps and removes its webhooks, and the Danger card says so.
The message after it names how many webhooks went (2026-12-23).
