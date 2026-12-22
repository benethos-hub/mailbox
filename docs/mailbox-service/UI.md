# The configuration UI

How the configuration UI looks and behaves, and the rules every page
follows. The rework it began with was decided on 2026-09-27 and is
built ([roadmap](../ROADMAP.md), phase 4b).

The UI is the part of the service a person uses in the browser
([CONCEPT 1.1](concept/purpose-and-model.md#11-inside-the-service)). It runs in the same
process as the API, calls the same domain services and is not part of the
OpenAPI document. This file says how it looks and behaves. CONCEPT says
what it must do and how it is secured.

This file is the overview. It holds the goals, the rules for
building and extending with the checklist for a new page, and what was
decided. The rest is in [ui/](ui/), under the
same section numbers.

## The topics

| Topic | Sections | In short |
|---|---|---|
| [The pages](ui/pages.md) | 3 to 5 | The navigation and the click budget, the four page types with their filter bar, paging, messages and errors, and the overview. |
| [The workflows](ui/workflows.md) | 6 | Connecting an account, creating, changing and removing, users, roles and tokens, webhooks, the state of the service and the recovery key, writing mail. |
| [The look](ui/look.md) | 7 | The palette, the density, the sidebar, the components and icons, and what the pages never load from elsewhere. |

## Every section

- [1. Goals](#1-goals)
- [3. Navigation and the click budget](ui/pages.md#3-navigation-and-the-click-budget)
- [4. Page types](ui/pages.md#4-page-types): [4.1 List](ui/pages.md#41-list) · [4.2 Detail](ui/pages.md#42-detail) · [4.3 Editor](ui/pages.md#43-editor) · [4.4 Reader](ui/pages.md#44-reader) · [4.5 The filter bar](ui/pages.md#45-the-filter-bar) · [4.6 Paging](ui/pages.md#46-paging) · [4.7 Messages and errors](ui/pages.md#47-messages-and-errors)
- [5. The overview](ui/pages.md#5-the-overview)
- [6. Workflows](ui/workflows.md#6-workflows): [6.1 Connecting an account](ui/workflows.md#61-connecting-an-account) · [6.2 Creating, changing, removing](ui/workflows.md#62-creating-changing-removing) · [6.3 Users, roles, tokens](ui/workflows.md#63-users-roles-tokens) · [6.4 Webhooks](ui/workflows.md#64-webhooks) · [6.5 The state of the service and the recovery key](ui/workflows.md#65-the-state-of-the-service-and-the-recovery-key) · [6.6 Writing mail](ui/workflows.md#66-writing-mail) · [6.7 Changes, optional](ui/workflows.md#67-changes-optional) · [6.8 Connecting an app](ui/workflows.md#68-connecting-an-app)
- [7. Look](ui/look.md#7-look)
- [8. Rules for building and extending](#8-rules-for-building-and-extending)
- [10. Decided](#10-decided)

## 1. Goals

1. **Simple to use.** Every task a person comes for is reached in three
   to five clicks from the overview, counting a page open, a button and a
   form submit as one click each, and the question of a dialog as one
   more. Section 3 has the budget.
2. **A light look.** One palette in section 7, with a dark mode.
3. **Workflows from what the person knows.** Connecting an account
   starts with the address and leads from there to a sign-in at the
   provider or to a password. Setting servers by hand is possible
   before and after connecting. Section 6.
4. **Paging on every long list**, the same control everywhere.
5. **Filters that look and work alike** on every list that has them.
6. **Creating, changing and removing** look and sit alike on every
   page, whatever the record.
7. **The overview starts with the signed-in user**: who they are, what
   they may do, their accounts.
8. **Rules for growth.** A new page follows a page type, a checklist and a
   test. Section 8.

## 8. Rules for building and extending

These rules bind every page.

1. **One page, one type** of section 4. A page that fits none needs a
   new type in this file first.
2. **Routes** live in one module per area under `web/pages/routes/`,
   templates under `templates/pages/`, one template per page, named as
   the page. Partials are pieces of a page that pages include as they
   are, components are macros.
3. **The route decides nothing.** It reads the form, calls one domain
   method and renders or redirects. The mail form is the one route that
   saves and sends in two steps, and follows the id a replaced draft
   gets. Rights are the domain's. **The service checks, the page
   hides**: hiding is a convenience for the reader, never the guard, and
   a route that shows or changes something reaches the domain, which
   refuses what the caller may not do. `test_ui_rights_walk.py` opens
   every route of the UI as a signed-in user without any right and
   expects a refusal and no record changed. A form that would be refused
   for its empty fields goes out filled, so only the right can refuse
   it, and with every right the same forms go through (2026-12-22). It
   names the pages every signed-in user may open: the lists, which show
   only what the caller may see, the user's own page, password, second
   factor and time zone, the steps of a sign-in at a provider, the two
   pages an authorization server sends an app's sign-in and consent to,
   and the API's documentation. The
   page only hides what `caller.allows(...)` denies, with the same names the
   API uses in `x-permission`. The mail pages offer what the account's
   `operations` name, the caller's rights and what the account can do
   together (`web/pages/rights.py`, UNIFORM U1). The button Outbox
   follows `list_outbox` alone: a caller who opens the outbox by
   `list_sends` or `update_account` without the group `send` reaches it
   from the audit of sends or the overview instead. Which parts of a change
   they offer and what a message shows follow its `capabilities`. A
   template asks `can` alone, never a capability or a kind of account
   (U2, held by `test_code_rules.py`). The forms that connect an account
   are drawn from the description of its kind (U6,
   `components/connection.html`).
   Marks show in the words of `mailbox-common` (`mail/marks.py`), and no
   template spells a `$` keyword (U3). After a change a page takes the
   id the answer brings, never the one it had (U4). A page is tested by
   the capabilities an account has, not by its kind (U5,
   `test_ui_by_capability.py`).
4. **A page has the context it needs, nothing more.** `page` names the
   sidebar entry, `me` the user, `csrf` the token. A template does not
   compute what a route can pass.
5. **Every form that goes through is Post/Redirect/Get** with one
   message. A refused editor is shown again as 4.7 says. Every
   destructive form asks first. Every list with a filter is a `GET`.
   Enter in a field means the form's own button: a form with another
   submit button before it, such as a role to import, starts with an
   unseen copy of its own (`enter_button`). In a dialog Enter means the
   dialog's own button, also where its form has one earlier in the
   page, as Save in the head of Settings: the script sends it
   (2026-12-21).
6. **Words**: the button names of 6.2, tags in lower case but for an
   acronym (`API only`), headings in
   sentence case, the record's name in the heading of its detail page.
7. **Tests**: a page has at least one test in `tests/web/pages/test_ui_*.py` that
   opens it as a user with the right, one that shows it hidden without
   the right, and one per form. `live/mailbox-service/ui.py` walks every workflow of
   section 6 against the test accounts. The browser suite,
   `tests/browser/`, opens every page reached by links from the
   overview in Chrome, Firefox and WebKit and fails on a violation of
   the content security policy or a missing file. A page linked from
   nowhere needs a link or a test of its own there.
8. **Checklist for a new page**: route module or a route in one. The
   template of its type. A handler that changes something takes
   `Actor`, so the session's token is checked, and
   `tests/web/pages/test_deps.py` fails on one that does not. The
   sidebar entry with its right and its icon. Icons only from the sprite, a new one added in `assets/mailbox-service/icons.py`.
   Nothing loaded from elsewhere, no CDN. The tests of rule 7. A line
   in the table of section 3 and, if it changes a workflow, in
   section 6. The roadmap item. A CHANGELOG entry only when a person
   using the API notices.
9. **The keyboard and the screen reader** (2026-12-22): every page has
   one `h1` and one `main`, the sign-in pages too. A page of the layout
   starts with the link "Skip to the content", out of sight until the
   keyboard reaches it, and Enter on it puts the focus on `main`
   (`test_ui_landmarks.py`, `browser/test_keyboard.py`). The focus ring
   is 2 px in the accent colour on every control the keyboard reaches:
   inside the head of a folding card and a tab, apart from a filled
   button by 2 px. Cancel and Escape close a form at a row and give the
   focus back to the button that opens it. A menu closes when the
   keyboard leaves it, as on a click elsewhere and on Escape. A
   question opens with the focus on its Cancel, a dialog with fields
   with the cursor in its first field. A table
   wider than its card is a stop of the keyboard, whose arrows scroll
   it, under the name of its card and "scrolls sideways"
   (`browser/test_phone_tables.py`). A group of ticks or choices is a
   group named by the label of its field, and the chip of a filter says
   which filter it removes (`test_ui_groups.py`).

## 10. Decided

- 2026-09-27: the rework as this file describes it.
- 2026-09-27: the recovery key only for `admin`, after the
  password once more (6.5).
- 2026-09-27: the sync state in the worker's memory, the last sign-in
  stored (5, 6.5).
- 2026-09-27: a delivery log for webhooks (6.4).
- 2026-09-27: the Changes page not in phase 4b (6.7).
- 2026-09-27: a lighter background. The other colours follow from the
  contrast rule of section 7.
- 2026-10-06: the filters of Sends, Users, Accounts and Webhooks at the
  API as well, the UI's query names those of the API (4.5).
- 2026-10-06: keywords in the UI, on one message at a time, those of
  the mail protocol not changed there (4.4).
- 2026-10-06: Accounts and Users paged like their lists in the API,
  Roles not (4.6).
- 2026-10-09: icons with tooltips in place of words on what repeats
  per row, Bootstrap Icons as an own sprite, the primary action and
  the Danger button keep their word (7).
- 2026-10-09: no CDN, everything the UI loads kept under `static/` (7).
- 2026-10-09: the account menu in the sidebar's foot, the sidebar
  folding to icons, dots for what needs a look, Mail search, the
  Status page gone into the overview and the Accounts list (3, 5, 6.5).
- 2026-10-09: a related list creates at its head and acts on its rows,
  the form at a row unfolding under it. Removing on the row only for
  entries without a detail page. A batch for devices, tokens and
  users, none for accounts, roles and webhooks (4.1, 4.2, 6.2).
- 2026-10-09: the user page in tabs Rights, Access, Activity, the grant
  editor in lines, a batch of the Users list (6.3).
- 2026-10-09: a batch of users, tokens or devices is all or nothing
  (4.1).
- 2026-10-09: Mail and Sends on each row of the Accounts list, Verify on
  the account page alone. The message's actions in its header, its
  keywords as chips (4.1, 4.4).
- 2026-10-09: webhooks changeable, a Change card and a new signing
  secret on their page, with the API's `update_webhook` and
  `renew_webhook_secret` (6.4).
- 2026-10-09: the page's own dialog in place of the browser's
  question, copy buttons beside every secret shown once, relative
  times in lists (7).
- 2026-10-09: the Service card of the overview to everyone with
  `accounts.read` (5).
- 2026-12-12: the times of the UI in the zone each person chooses,
  else in the browser's, else in UTC, where they were in the zone of
  the machine. The page Time zone, from the account menu and the
  foot (3).
- 2026-12-12: a mail row of two lines with unread mail marked and a
  short date, the pager above the mail lists as well, Delete for good
  among the batch's actions, the keywords as a fact, Newer and Older on
  a message, the pages of one account under Accounts (3, 4.4, 4.6).
- 2026-12-12: a filter bar without a search field open, the limits of
  a grant and Send later folded, Cc and Bcc in one row, the servers of
  an account folded, the one-time password box only with the UI, the
  same rights once on the user page and the overview, ids cut in the
  audit's rows (4.5, 5, 6.1, 6.3, 6.5, 6.6).
- 2026-12-12: on a phone the entries behind a button, the head of a
  page on three lines, the mail lists stacked (3, 7).
- 2026-12-15: the state of the accounts stays on the overview and the
  Accounts list, with no page of its own. The Accounts list shows the
  sends of each account, the Service card the figures of the whole
  service to those with `metrics`. Both reload their state every 30
  seconds by asking for it, not by a push (5, 6.5).
- 2026-12-20: the page Settings sorts its settings into groups by
  subject, folds each group and has a search field of its own, a `GET`
  of the page that `GET /v1/settings` does not take (6.5).
- 2026-12-21: the page Settings is one form saved at once: a field per
  setting, one Save with one proof for every change, the values typed
  kept and marked after a refusal. The app of a provider and taking a
  value from the configuration stay steps of their own. A folding card
  shows a chevron (4.2, 6.5).
- 2026-12-21: devices and passkeys of the second factor alike, each
  removed at its row with the same dialog, no batch for devices
  (4.2, 6.3).
- 2026-12-21: the password, the time zone and the own addresses on a
  tab Settings of the own page, which every user opens. The account
  menu keeps Your page, Second factor and API documentation, the entry
  shown marked (3).
- 2026-12-22: Settings is the first tab of a user's page. The own page
  opens on it, another user's on Rights, and a form of Rights comes
  back to Rights (6.3).
- 2026-12-22: a user's name and its description stand at the top of
  the tab Settings, in a card of their own, changed by whoever may
  change the user and shown as facts to anyone else. The name left the
  card Change of the tab Rights (3).
- 2026-12-22: the card that changes a user's or a role's rights is
  titled by what it holds, **Change rights and sign-in** on another
  user's page, **Change rights** on the person's own and on a role's.
  Its button stays **Save** (3).
- 2026-12-22: a form that belongs to a card ends in it, its buttons the
  card's last row, as the standard and not a rule without exception.
  Editor pages keep theirs under the last card, the page Settings in
  its head (4.3).
