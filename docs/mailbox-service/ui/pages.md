# UI: the pages

Part of [UI.md](../UI.md): sections 3 to 5.

## 3. Navigation and the click budget

The sidebar has three groups, named by what a person looks for:

| Group | Pages | Who sees it |
|---|---|---|
| (top) | Overview, Mail search | everyone |
| Mailboxes | Accounts, Sends, Webhooks | Accounts with `accounts.read` on at least one account or with `accounts.connect`, Sends with `audit` on at least one account, Webhooks with `webhooks.manage` |
| Service | Users, Roles, Audit, Log, Settings, Recovery key | Users and Roles with `users.read`, Audit with `audit` in `service`, Settings with `settings.manage` in `service`, Log and Recovery key for the admin |

Each entry has its icon. **Mail search** is the list across every
account the person may read: the filter bar first, the cursor in its
search field. The mail of one account is on the account's page.

The foot of the sidebar is the **account menu**: one button with the
initial in a circle, the name and the roles. It opens a menu upwards:
"Signed in as" the name, then Your page, Second factor with its state
(on or off), API documentation (the page `/ui/docs`, Swagger UI over
the OpenAPI document, which needs a sign-in like every page of the UI,
and where `/docs` leads; a slim bar of its own above Swagger UI, with
its own stylesheet, has the icon and the name leading back to `/ui` and
"Calls need a token" with a link to the tokens on the user's page,
2026-12-22), and Sign out, still a form that posts, in red as the
entry that ends the session ([look](look.md), red on a control).
The entry of the page shown is marked, as the sidebar's entries are. A
click elsewhere or Escape closes it. It is the one place for what is
the person's own: the overview repeats only the two next steps of a
new user, the second factor while it is off and a token while there is
none (5).

**Your page** is the person's own user page, which every user opens,
also without `users.read`: it shows the user and its rights, and no
other user (2026-12-21). Its tab **Settings**, the first of a user's
page and the one the own page opens on (2026-12-22), holds what the
person sets for themself. Its first card, **Name and description**,
holds the user's name and an optional description of one line, at
most 200 characters, of what the user is or is for. Whoever may change
the user (`update_user` over a user the caller covers) saves both with
the card's Save, which posts to a route of its own, so the roles and
grants of the tab Rights are never sent from there. Anyone else, the
user itself without that right among them, reads both as facts. A
refusal marks its field and keeps what was typed (2026-12-22).
**Change your password** holds the new
password twice, and its button asks the current password in the
page's dialog, with a second factor that factor too (4.7). The
**Time zone** shows the zone that holds. The **Addresses to fetch
files from** are the person's own addresses the MCP server may fetch a
file to attach from. Whoever holds `set_own_attach_urls` edits them as
a list in the page and saves it once (4.2), after the password once
more in its dialog, and a code or a passkey with a second factor.
Without the right they are shown to read. Those of the installation
stand beside them, not changeable. A file is fetched for a draft or a
mail to send: a user who may do neither, keeps no address and may set
none sees neither card. A last line gives the state of the
second factor and links to its page. The page Password stays where a one-time password leads
after the sign-in. The addresses `/ui/time-zone` and `/ui/attach-urls`
only take the tab's forms, and a link to either answers as a page that
does not exist (2026-12-21). On another user's page the tab shows the zone that
user chose, to read, and the user's addresses, which whoever may update
the user edits.

**Times** are shown and read in one zone per person: the one the
person chose on the tab Settings of their page, else the one the browser names in
the cookie `mailbox_ui_zone`, which the page's own script writes, else
UTC. Without the script and without a chosen zone the times are in
UTC. The server alone formats and reads a time. A time to the minute
carries the zone's short name, the short date of a list carries it in
its title, and the log writes the offset. The foot of every page in the
layout names the zone, and links to the tab Settings of the own page
for whoever is signed in. It names the version of the service to whoever is signed in
alone. "Send at"
and "Valid until" are read in that zone, a time it skips at a clock
change is refused, and a day of a filter starts at midnight in it. The
choice of the zone is a field the browser searches by any part of a
name, "Berlin" finds Europe/Berlin, from every name of the zone data.
Empty, it names "As this browser" with the zone the browser named. A
name the data does not know is refused at the field. The choice is the person's
own, for no one else, and kept with the user, not in the API.

A button beside the brand **folds the sidebar** to a narrow bar of
icons, each word its tooltip, the account menu its avatar alone. The
choice is the viewer's own, kept in the browser (`localStorage`). Under
860 px the sidebar is a bar along the top: it does not fold, and the
account menu is the avatar at its end. Between them a button **Menu**
opens the entries as a list with their groups, a `details` element as
the account menu is, so it works without a script (2026-12-12).

A **dot** beside Accounts says an account the person may see the
status of needs a new sign-in, cannot be reached, fails to sync, cannot
be used, or has a send of the last day that failed or whose outcome is
unknown. One
beside Webhooks says a webhook of theirs fails. The page brings them
along, nothing is polled. Changes, if built, is a tab of the account
page, not a sidebar entry.

Every page has a **top bar** with its heading, one line under it that
says where the person is, and the page's **primary action** at the right.
Detail pages carry a **breadcrumb** in that line: Accounts ›
name@example.org › Inbox. A person always sees a way back without the
browser. The pages of one account's mail (its folders, a message, a
conversation, New message, Drafts and Outbox) belong to Accounts, which the
sidebar marks there, and their breadcrumb starts with it (2026-12-12).
A user without the page Accounts, who may read mail but neither list
nor connect accounts, finds its accounts on the overview: the
breadcrumb starts with Overview there.
Mail search keeps its own entry for the list across every account.
A page outside the layout has no sidebar and names its way on in its
card: the sign-in pages a way back in, the consent of an app how to be
someone else, the page after it **Back to the app**, and the API
documentation the bar that leads back to `/ui`.

The click budget, counted from the overview after signing in:

| Task | Clicks | Path |
|---|---|---|
| Read a mail of one account | 2 | Mail on its row of the overview or of Accounts, the message |
| Read the newest mail of every account | 2 | Mail search, the message |
| Reply to a mail | 5 | Mail search, the message, Reply, Send, Send in the dialog |
| Cancel a send that waits in the outbox | 4 | Mail on its row of the overview, Outbox, Cancel send, Cancel send in the dialog |
| Connect an account | 4 | Accounts, Connect, Look up, Connect (or Sign in with the provider) |
| Connect an app | 1 | Allow on the consent page the app opened (6.8) |
| Change an account's password | 3 | Accounts, the account, Save |
| Create a user with rights | 3 | Users, New user, Create |
| Give a user the rights of a role as a template | 4 | Users, the user, the role under From a role and Import, Save (besides choosing the accounts) |
| Give a user a token | 4, 5 once it has one | Users, the user, Access, (New token), Create token |
| Revoke a token | 5 | Users, the user, Access, Revoke, Revoke in the dialog |
| End a connected app | 5 | Users, the user, Access, End, End in the dialog |
| Add a webhook | 3 | Webhooks, New webhook, Create |
| Change a webhook | 3 | Webhooks, the webhook, Save |
| See why a webhook fails | 1 | Webhooks |
| See which account is not syncing | 1 | Overview, or Accounts (its dot shows on every page) |
| Show the recovery key | 3 | Recovery key, Show, Show in the dialog |
| Read the service log | 1 | Log |
| See the settings that apply | 2 | Settings, the group, or Open all |
| Find a setting | 2 | Settings, Search |
| Change settings | 4 | Settings, the group, Save, Save in the dialog (every change of the page at once, besides the typing) |
| Take the settings into the database | 3 | Settings, Take into the database, Take in the dialog |
| Change the app of Microsoft or the client of Google | 4 | Settings, Connecting accounts, Change the Microsoft app or Change the Google client, Change in the dialog |
| Show the times in another zone | 3 | the account menu, Your page, Save |
| Change one's own password | 4 | the account menu, Your page, Change password, Change password in the dialog |
| Change one's own addresses to fetch files from | 4 | the account menu, Your page, Save, Save in the dialog (besides Add or Remove for each address) |
| Change a user's addresses to fetch files from | 5 | Users, the user, Settings, Save, Save in the dialog (besides Add or Remove for each address) |
| See who changed a user | 1 | Audit, or 4: Users, the user, Activity, What was done to it |

A task that needs more than five clicks is a bug of the navigation, not
of the person.

## 4. Page types

Every page is one of four types. A type fixes where things sit, so a
person who knows one page knows the next.

### 4.1 List

A table of records with a heading, the count, the filter bar (4.5), the
rows and the pager (4.6). The primary action at the top right creates a
record: **New user**, **Connect an account**, **New webhook**. A row
opens its detail page by its name. A record with a detail page is
removed there alone, in its Danger card, never from the list. A row
carries only what its detail page's header offers, as icons, and the
tick box of a batch whose actions sit in one bar above the table:
mail lists have one, and Users (disable, enable, give a role, take a
role, the role chosen in the bar).

With the script the bar counts the ticked rows in its label ("2
ticked", "None ticked"), keeps Apply locked until a row is ticked and
its action and every field the action shows are chosen, and starts the
action at an empty "Choose …". The box in the head is ticked when every
row is, empty when none is and mixed between. The question before
Apply names the action and the count from the action's own sentence
("Disable 2 users?", "Take the role readers from 2 users?"), red for
what removes. Without the script the bar works as a plain form.

A batch of what the service keeps, users and tokens, is all or
nothing: it changes every ticked entry or none. Where one entry is
refused, nothing changes, and the message names each refused entry
with the reason. A batch of messages acts on the mail server, which
cannot take back a part: it says how many messages it could not change
and why, each reason once.

An empty list says so in one line, and for whoever may create it repeats
the primary action under that line (**No webhook yet.** with **New
webhook**). While it is empty without a filter it shows no filter bar,
and a table shows no column heads over nothing. With a filter the bar
stays, so the filter can be taken back. A list whose entries are made
elsewhere says where they come from: an empty Drafts names Save in the
mail form, the connected apps that an app connects from its own side,
the devices and the passkeys what can be one.

Lists: Accounts, Users, Roles, Sends, Webhooks, Mail, Drafts, Outbox,
Audit, Log, and Changes if it is built (6.7).

### 4.2 Detail

One record. Cards from top to bottom, always in this order:

1. **Facts**: what the record is. Read-only, with tags for its state.
2. **Related lists**: tokens of a user, devices of the second factor,
   deliveries of a webhook. The folders of an account are on its mail
   page (4.4) and work the same way. A related list creates
   at its head and acts on its rows. The plus in the card's header
   (with its word, e.g. **New token**) opens the form as the first row,
   open at once while the list is empty. A pencil on a row unfolds the
   form that changes it under the row, with Save and Cancel. A bin
   removes it after a question, in the page's dialog, which holds the
   fields a removal needs (a device: the password and a code). Entries
   with no detail page of their own are removed only there. Lists with
   a batch have a tick box per row, one in the head for all, and a bar
   above the table: tokens revoke the ticked ones. Devices and passkeys
   have none, each is removed at its row.
   Without the script every form shows at once.
3. **Change**: the form that edits the record, saved with one **Save**
   button. Fields the caller may not change are not shown. Its title
   names what it holds where the record has more than one card to
   change it: **Change rights and sign-in** on a user's page,
   **Change rights** on the person's own and on a role's.
4. **Danger**: the last card, always. One button, red, with a question
   before it: **Remove account**, **Delete user**, **Delete role**,
   **Remove webhook**. It says what happens and what stays.

A list of values the record keeps, such as a user's addresses to fetch
files from, is edited in its card and saved once (2026-12-21): a field
per entry with its bin, a field for a new entry with **Add**, and one
**Save** for the whole list. Save opens a dialog that names each
address it adds and takes out and asks the proof once, as the dialog
of Settings names its changes, and the dialog's **Save** saves. An
address that breaks a rule is refused before the dialog, so a mistake
costs no attempt. Nothing reaches the service before that Save, and
leaving the page drops what was typed. Save shows only once the list
differs from the one the service holds, and a list as it was saves
nothing and asks nothing. A refused Save shows the list as typed with
the reason, and a wrong proof opens the dialog again. Without the
script every field is sent as it stands: an emptied field takes its
entry out, a filled new one adds it (`components/lists.html`).

The list is one framed block, no wider than 640 px: a row per entry
with thin lines between, as high as a text field, so an empty list
stands at the height of the fields beside it (2026-12-21), its field
without a frame until it has the focus, its bin at the row's end, and the new entry as the last row,
named by its placeholder, with the plus beside it. The entries stay
fields. The part takes the kind of its entries: no field corrects or
capitalises, an address brings the keyboard of an address, and the
rule an entry meets stands as the hint under the block.

The page Settings is one form of that kind for the whole page
(2026-12-21): a field for each setting changed there, the rows of a
list among them, and one **Save** with one proof for every change. The
head of the page, which stays in view, holds the count of the changes,
**Discard** and **Save**, with the script once something is changed. A
changed field is marked, a folded card counts its own, **Open all** and
**Fold all** act in the page. The Save asks the service first: a value
it refuses comes back in its field, marked with its rule, its card
open, and no dialog. Otherwise the page comes back with what was typed
and a dialog that lists each change and asks the proof once, each as
its label, a colon at it and what changes, "Hours a session lives
without a request: 8 to 81." (2026-12-21). A wrong
proof comes back with the dialog open. **Reset to default** puts the
default into the field, and a later change of the field takes it back.
The steps that stay their own, such as the app of a provider, wait
while something is changed, and each says so beside itself: "Waits for
your 2 changes: save or discard them first." Leaving the page asks
first. Without the script every field is sent as it stands, **Reset to
default** is a tick, and the dialog stands in the page.

A setting is one row of its group, a line between two. The label
stands in a column of one width on every card, so the values line up.
Beside it, in this order: the value or its field with its tags, the
help as whole sentences, what the configuration names where that
differs, and the variable of the configuration small at the end. On a
phone the label stands above its value.
A number shows as a person types it, "8" and not "8.0", in its field
and in the dialog, and a field compares numbers as numbers: "8.0"
typed where "8" stands is no change.
A number's field says its rule under it, "A whole number, at least
1.", and **Reset to default** names the default, "Reset to default
(8)". A number outside its rule comes back refused at its field in
those words, and "inf", "nan" or a number too large to hold as
"inf is no number." (2026-12-21).
The group Connecting accounts shows the app of each provider as one
block, **Microsoft app** and **Google client**, each with its facts and
its buttons. An empty client id says what holds then: "the project's
app" for Microsoft, "none" for Google. Where no account of the kind is
connected, the dialog of the app says so in a sentence of its own, not
as "0 connected accounts".
The kinds of account that can be connected are ticked, not typed: a
tick for each kind the service knows, and "None ticked: every kind can
be connected." under them.

A person finds the delete button of a record in the same place on every
detail page, and never anywhere else. The entries of its lists have
their bin on their row.

Detail pages: Account, User, Role, Webhook, Message, Conversation.

### 4.3 Editor

A page of one form that creates a record needing more than a line:
Connect an account, New user, New role, New webhook, New message. It
has
**Create** (or
**Send**) as the primary button and **Cancel** back to the list. A record
that needs one or two fields (a token, a folder) is created
from the card it belongs to, not from an editor page. A stored draft
opens in New message, its **Delete draft** among the form's buttons.

Which shape a form takes follows from what it asks. One or two plain
fields open where they belong, at the row or in the card: a new token,
a folder's new name, a keyword. A step that asks first, for the proof,
a choice or a plain yes, is the page's dialog, with the fields the step
needs: the folder of a move, the name of a new device with the
password, the app of a provider. A record that needs more than a line
is created on an editor page.

Where the buttons of a form stand:

- **A form that belongs to a card**: its buttons end the card, as its
  last row, the primary first and Cancel beside it (2026-12-22), as on
  the other cards: the card Name and description and the time zone of
  a user's page, the password on the page Password and on the tab
  Settings, New message, each way of Connect an account. This is the
  standard, not a rule without exception: a page places them otherwise
  where that serves it better, and no test forbids the other place.
- **An editor page**: the primary first, Cancel beside it, under the
  last card (New user, New role, New webhook). Connect an account has
  its Cancel alone at the end only while no form with a Connect is
  open. Where there is no way back, as when a password must be changed
  first, there is no Cancel. The page Settings keeps its Save in its
  head (4.2).
- **A dialog**: Cancel first, the primary last.
- **The head of a page**: the primary last.

### 4.4 Reader

The mail page of an account: folders on the left, the list beside
them. A message opens on a page of its own, the breadcrumb the way back
to its folder. Opened from the list of a folder, it links **Newer** and
**Older**, the messages beside it in that list with its search and its
page, and at the page's end Older leads to the list's next page. The
page reads that page of the list once more for it, one call of the
list, which an IMAP account's pace counts ([LIMITS.md](../LIMITS.md)).
Opened by its address alone it shows neither (2026-12-12). Every form
of the page carries the list it was opened from, so Mark read, a star,
a keyword or Move come back to the message with Newer and Older. Move
to the trash and Delete for good go on to the next message of that
list, without one back to the list, or to the message's own folder. A
reply or forward goes back to the message and its list, with Cancel as
after Send (2026-12-21). Opened from Mail search, the message keeps the
search the same way: its breadcrumb reads Mail search and leads back to
the hits, and Newer and Older walk them across the accounts
(2026-12-21). The head of a message starts with the two that delete,
a gap after them, then Newer and Older, the other actions as icons and
Reply at the right, so Delete for good is never the neighbour of Reply.
The id ends the facts, with a button that copies it (2026-12-21). Not a
three-pane client. It has
the filter bar and the pager of every other list. The batch bar above the list asks for a folder only
while "move to" is chosen, and the head of the list ticks every row.
Delete for good is the last of the batch's actions, not a button of
its own, and asks first (2026-12-12).

A row of a mail list is two lines ([look](look.md)): the sender by its
name and the subject, the start of the text under the subject. An
unread mail has a dot before its subject, the word "unread" for a
screen reader, and its sender in the heavy weight of its subject. A
folder with the role sent or drafts, and the page Drafts, list by the
column To in place of From: the first two recipients by their names,
"and 1 more" for the rest, every address as its title (2026-12-21). A
row in a folder with the role drafts, also in Mail search of one,
opens the mail form of the draft, as on the page Drafts (2026-12-21).
The mail page, Drafts and Outbox share one head: the same buttons in
the same size, Outbox, Drafts and New message, each but the page
itself, New message as the primary. An empty Drafts says "No drafts."
and how a draft comes there (2026-12-22). A draft the caller may write
but not open, since no grant reads mail in its folder, stands there
without a link, and Save as draft leads to that list and says why
(2026-12-23). For a caller who may not list drafts either it comes back
to New message and says the same. A
mail list and the sidebar show no count of unread mail. The folders and
the breadcrumb of a folder show its count where the provider gives one.
The date is short: the time
today, the day and month this year, the year as well before, the whole
time as its title (2026-12-12).

The header of a message holds what can be done with it, each as far as
the caller may: **Reply** with its word, then as icons Reply to all,
Forward, Download original, Mark read or unread, Star, Move (the dialog
asks the folder, and no move offers the drafts folder), Move to the trash and Delete for good (the dialog
asks first).

An attachment and the original are always a file to save, never shown
in the page. The UI answers an attachment as `application/octet-stream`,
whatever type the mail claims, so the browser of a signed-in user never
renders it. The API answers the attachment's own type instead
([API, messages](../concept/api-mail.md#63-messages)).
Decided 2026-12-06.

Where the account keeps threads and the caller may read them, the list
of a folder switches between its messages and its conversations, each
conversation where its newest message in the folder is. The
conversations have no search and no batch. A conversation's row is
built as a message's: the first three names on one line with every
address as its title, the dot for unread, the subject and its snippet
on a line each. The tags "3 messages" and "2 unread" stand from two
messages on (2026-12-21). A conversation opens its own
page: its facts, then its messages in every folder, oldest first, each
with its folder. Below the text of a message a card names the others of
its conversation and opens the conversation's page.

Beside the sender a message shows the receiving server's check of its
domain (CONCEPT 6.3) as a tag: `checked: example.com`, `check failed`
or `not checked`, the reason as its title. A list shows only
`check failed`. The account page names `sender check` among what the
account can do, and the **Change** card of an IMAP, POP3 or JMAP
account takes the server's name.

A message shows its keywords as a row of its facts, as chips, and the
list shows them as tags (2026-12-12). Whoever may change the message removes one
with the x on its chip and adds one with the field beside them.
Keywords starting with `$`, such as `$answered`, belong to the mail
protocol: they show beside the flags, in words where they have one
(answered, forwarded, draft, junk, phishing), and are not changed in
the UI. Those a server notes for itself, such as `$hasnoattachment` or
`$notjunk`, do not show.

### 4.5 The filter bar

One component above every list that filters. Always the same shape:

- one text field **Search** with the button, first
- **More filters**, folded, with the fields of that list in a grid
- a list without a search field, such as Outbox, shows its fields open
  with the button **Show**, no fold (2026-12-12)
- the active filters as **chips** under the bar, each removable, and
  **Clear**
- a filter is a `GET` query, so a filtered list has a URL to keep

The options per list, with the same names where the field is the same:

| List | Search | More filters |
|---|---|---|
| Mail | text | folder and accounts (the mail of every account), from, to, subject, from day, before day, unread, starred, with attachments |
| Sends | recipient | account, who, outcome, from day, before day |
| Users | name or description | role, disabled, API only |
| Accounts | address | provider, status |
| Webhooks | url | account, failing |
| Outbox | – | state |
| Changes, if built | – | account, event, from day |
| Log | text in the message or source, the placeholder says so | the least level, without requests |
| Audit | record id | who, activity (an area or a name), from day, before day |

Mail's filters are the API's query parameters, a test holds them
together (`test_openapi.py`). Sends, Users, Accounts, Webhooks and Audit
have their filters at the API as well, by the same list methods of the
domain and with the same query names, held together by a test too. A
day in the UI is a time with a zone at the API. The account of Sends is
`accounts` at the API, and API only of Users is `ui_sign_in=false`
there. Drafts have no filter bar: no
provider searches its drafts. The drafts folder in Mail can be searched.
The Log's flag "without requests" (2026-12-22) leaves out the line
uvicorn writes for each request, the page's own files among them, and
keeps every other line at any level. Whether such lines are written at
all is `LOGGING.md`'s. The time of a line is a date and does not break.

Sends are one list for every account the caller may audit, the account
one of its filters, paged with one cursor across the accounts.

A page that shows all its rows at once searches in the page as well
(2026-12-21): Settings, Webhooks, and Accounts while its list fits on
one page. With the script the field narrows the rows as it is typed,
by the address of an account and the URL of a webhook, case ignored.
Settings looks in the words its search on the server looks in, so both
find the same rows: the label, the help, the name, the variable and
the stored value of a setting, the title and the description of a
group, never a tag or a mark (2026-12-21). Nothing is loaded and what was
typed elsewhere stays. A group of Settings without a row left is
hidden, one with a row left opens, and "No setting holds these words."
stands where nothing is left. The button **Search** loads only where
the page came with a search or another filter changed, so a link with
a search, and the page without the script, search on the server as
before.

### 4.6 Paging

Every list that can grow beyond one page pages with the cursor of the
domain and shows one pager under the table: **Newest** back to the first
page, **Older** for the next. A mail list and a folder's conversations
show it above the table as well, so a long page needs no scroll to go
on (2026-12-12). Accounts and Users, sorted by address and
by name, name them **First** and **Next**. The page size is one
constant, `PAGE_SIZE` of `web/pages/templates.py`. The conversations of
a folder and the Activity tab have one of their own in their route
module. A paged card shows no count in its header, since there is no
total. Roles, tokens and webhooks list everything.

### 4.7 Messages and errors

A form that goes through answers with a redirect and one message, shown
once at the top of the next page (Post/Redirect/Get, CONCEPT 1.1).
Success in green, a refusal in the page's own words in red, never a
status code. An editor that is refused is shown again at once, with
what was typed and the reason at the top, and answers `400`, or the
status of the domain's refusal where a provider or a right refused (the
connect page and the mail form). A password
is never shown again. An action without fields, such as a delete, goes
back to its page with the reason. A page that cannot be shown at all is
the error page with a way back.

An error that belongs to one field stands at that field, made by one
part, `invalid` and `field_error` of `components/ui.html`: the field is
framed red, the reason stands under it, the control carries
`aria-invalid` and `aria-describedby` and takes the cursor. The notice
at the top adds "The field is marked below." where the page marks one.
The refusal names its field where it is raised, `field` of
`MailboxServiceError` and of `FormError`, by its name in the API, which
answers without it. No page reads the words of a message to find a
field (2026-12-22). The new password and its repeat are marked wherever
one is set, Connect and an account's page mark the password a provider
refused, the page Settings each value it refused, a list at the field
of its new entry, New user, New role, New token, a webhook, the mail
form and New keyword each field a refusal names. An editor of rights names a refused
grant by the number it shows, removed rows not counted, unfolds that
row alone with its limits and marks the field there. A new grant that holds
limits and neither an account nor a right is refused, never dropped
(2026-12-22). A dialog that is
refused opens again with what was typed in it, through
`failing(..., typed=)`, and the cursor in the password. A password, a
code or another secret is never kept. A dialog the page no longer has,
since another tab or another person did the step meanwhile, leaves its
refusal at the top of the page. All of this travels as one record,
`Left` in `web/pages/session.py`, to the page shown again or to the
next one.

A field says its rule before it refuses. The rule stands as the hint
under the field, a whole sentence: "A whole number, at least 1." under
a number of Settings, "At least 15 characters." under a new password,
the rule of an entry under a list. A field that may stay empty says so
there where it is not plain, "Optional." before what it is for. A field
carries the attributes of its kind: a password names itself current or
new to a password manager, a code brings the digits and takes the one
a phone offers, and the name at the sign-in and an entry of a list are
neither corrected nor capitalised.

Every step that asks the proof, the password once more and a second
step with a second factor, asks it in the page's dialog, opened by the
step's button: Second factor, Recovery key, Settings, the two lists
of addresses and Change password, on the page Password and on the tab
Settings of the own page (2026-12-22). `confirm_fields` writes the one sentence that says what
is asked, "Your password confirms it is you." or "Your password and a
second step confirm it is you.", and the dialog's text says what the
step does, never the proof again. The dialog's button repeats the word
of the button that opened it: Settings saves with **Save**. Whatever
replaces a credential asks first: a one-time password for a user who
has a password, a new signing secret of a webhook, new recovery codes
and the app of a provider.

A form is sent once. On a submit that goes on to the server
`static/js/busy.js`, loaded on every page, marks the form `aria-busy`
and locks its buttons a tick later, once the browser took the button
pressed into what it sends. A second submit sends nothing, so a double
click makes one token (2026-12-22). A form that may take long says that
it works, with a spinner on the button pressed: Connect, Verify, Look in
the mailbox, Send and Sign in carry `data-busy`, a parameter `busy` of
`action` and `link_button`. When the browser shows the page again from its
history, all of it is undone. Without the script the form posts as
always.

The Password page names a password someone else set for what it is:
the field of its dialog reads "One-time password", "The one you signed
in with." under it. The card holds the new password and the new
password again, and Change password, or Enter in one of them, checks
both in the browser before the dialog opens. A refused proof stands at
the top of the page, the dialog closed and the cursor in the new
password, which is typed once more: a password is never sent back in a
page (2026-12-22). While it must be changed, a page asked for in its place says
"Choose a password of your own first." on the Password page, a part
that reloads itself goes there without a word. The rule "At least 15
characters." stands under the new password. The fields of the card
stand one under another, each as wide. An eye beside every password
field of the UI shows what was typed and hides it again, struck through
while it shows, its tooltip then "Hide …": the sign-in, the cards of a password, the proof in a
dialog, an account's password and the secret of a provider's app, all
through the one macro `show_button` (2026-12-22). The repeat refuses in
the browser while it differs from the new one, so a slip costs nothing.
Without the script the eye is not shown and the server says the same.

The error page speaks to the person. A missing right reads "You may not
open this page. It needs the right to list users.", a record that is
gone "This user does not exist, or no longer.", an address with no page
"There is no page at this address.", under the headings "Not allowed"
and "Not found". The domain's text stays small under the sentence, so
the operation it names can still be read. The sentence names no id: a
right missing on an account reads "on this account" (2026-12-22).

No value of the API stands in a page as it is stored. Each enum has one
table of words in `web/pages/words.py`, used by its tags, the options
of its filter, their chips and the messages: `needs_reauth` reads
"needs new credentials", `imap` "IMAP", the code of a failed send "a
recipient not allowed". A filter offers only the kinds of account the
installation offers, and a kind chosen by its address. A count is
counted, "1 account", never "account(s)". Writing a mail has one word:
**New message**, the button and the page.

One thing has one name in every page. A **device** is an authenticator
app, a **passkey** is a passkey, and the **second factor** is both
together: "It is the last one", the column "Name", the button "Remove
the second factor". The list Users names its column **Own rights**, and
a user whose rights all come from its roles reads "by its roles" there,
never a dash. A date that has none says why: a token that never expires
reads "never", one not used "not yet". A dash stands only where no
value is set, such as a setting that holds none. A token is named by its
**Name**, and its card says where it goes: the API as a Bearer token,
the MCP server as `MAILBOX_SERVICE_TOKEN`. An empty list of connected
apps says that an app connects from its own side. The rights bound to
no account are **Service rights** wherever a label stands, with
**Groups** over their ticks and **Single rights** over the field of
operation names. A state names the page that changes it, not a
variable: the Service card links a switched off sync to its setting
for whom may open Settings. It says "No account is connected yet."
before the first account, not "All is well", and "none" for a count
of 0. A secret shown in a card is tagged by what holds for it: "shown
this once" for a token, a one-time password and a signing secret, "gone
when you leave this page" for the recovery key, which can be shown
again with the password. The page that sends the browser back to an
app says what was decided: "Connecting" after Allow, "Denied. Nothing
was shared with the app." after Deny, with **Back to the app**. Where
an app cannot connect yet, the page speaks to the person: "You have no
second factor yet." with the way to set one up, and any other reason
as a sentence of its own, without that advice. Where a value comes
from has one word: the **configuration** is the settings file and the
environment together. The page Settings explains it once in its head
and tags each value `default`, `from the configuration` or `changed
here`. The line under its heading says what holds now, by where the
settings come from: from the database, that a field changes its
setting with Save and that a setting tagged `read at the start`
changes in the configuration, with a restart. From the configuration,
that they change here once taken into the database.

The sign-in page says why it shows. A request that brings a session the
service no longer knows, after the idle time, a restart or a password
changed elsewhere, lands there with "Your session ended. Sign in
again." in a neutral notice, and the browser forgets the session, so it
is said once. A browser that brought none sees the form alone, a sign
out says "Signed out.". The page asked for is kept through every step
of the sign-in, the password, the second factor and a change of the
password that is due, and the sign-in ends there. The sign-in page and
the page of the code each name a way back in for whoever lost the
password or the second factor
([AUTHENTICATION, the sign-in](../authentication/sign-in.md)).

A success names what was done, with the number and the record: "2
users disabled.", "3 messages marked read.", "The role readers given to
1 user.", "Connection to Claude ended.", never "2 done." or "changed".

A refusal is a sentence: a capital and a full stop. A text that starts
with what was typed, such as "abc is no number.", keeps it as typed.
The refusals a person meets most are said in the page's words, with
"you" and the label of the field: "Your password is not right.", "Name
at least one recipient in To, Cc or Bcc.", "Grant 1 may send: name the
addresses in Send only to.". A form refused for a missing right or a
record out of reach says it as the error page does, in the notice of
the page it comes back to: "You may not do this. It needs the right to
delete user.", "This account does not exist, or no longer.", never the
domain's "missing right: delete_user" or a whole id. A batch names each
record it refused with that sentence (2026-12-22). The texts of the
domain stay as they are, for the API and the log. The pages put them into their words in one
place, `web/pages/refusals.py`. A form checks what it knows before the
model, such as a webhook without an event, and what a model refuses is
named by the field and a reason in our words, "Events: choose at least
one", never a validator's sentence.

Where the browser goes afterwards, the `back` a form carries or the
`next` of the sign-in, is a path of this UI, never another site. A value
with a scheme, a host or a dot segment, also written as `%2e%2e`, lands
on the route's own fallback instead, the list the form belongs to or the
start of the UI. So does a path outside `/ui`, and a value whose host
cannot be read, such as `//[`.

## 5. The overview

The first page after signing in. Its cards, in order:

1. **You**: name, roles, what the rights add up to, the last sign-in
   (stored with the password), and the second factor, on or off with a
   link to set one up. Without an active token it says that the API and
   the MCP server need one, with a link to the tab Access of the
   person's page where they may make one, else that an administrator
   makes it, and nothing to whom may not see its tokens (2026-12-22).
   The account menu has the other links. The
   card says at a glance whether this user may read mail and send it
   anywhere, the warning the API and the MCP server also give.
2. **Your accounts**: one row per account with its address, status
   and what you may do there. Its Mail button opens the account's mail,
   the address opens the account. When every account holds the same
   rights, they stand once above the table and the column is left out
   (2026-12-12). The column Sending, the limits of a user's sends,
   stands only where the user may send from one of them. The warning
   tag stays with each account it applies to.
   Without an account the card says so: with Connect an account for
   whoever may connect one, else that an administrator gives rights on
   one (2026-12-22).
3. **Service**: only for those with `accounts.read`: accounts that need
   attention (needs new credentials, unreachable, sync failing, a send of the
   last day failed or of unknown outcome), webhooks failing.
   Each line links to the page that fixes it. When all is well, it says
   so in one line. Under it the sync worker: running and its interval,
   or switched off and why, push with how many accounts it watches of
   how many it may, its last pass. To those with `metrics` as well the
   webhooks of every user with those that fail, and how often the
   database went away since the service started. The card asks for its
   state again every 30 seconds and swaps itself alone (2026-12-15).
