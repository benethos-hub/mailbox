# UI: the look

Part of [UI.md](../UI.md): section 7.

## 7. Look

- **Palette**: light and bluish. Background a cool off-white, cards
  white, borders a light blue-grey, text a dark blue-grey, the accent a
  clear blue used for links, the primary button and the active
  navigation entry. State colours stay: green ok, amber warn, red bad,
  each with a soft background for tags and notices. Dark mode keeps the
  same tokens with dark values, chosen by the system. No colour of the
  stylesheet stands outside the tokens: the shadows of a menu and a
  dialog (`--shadow-lifted`, `--shadow-dialog`), the one at the edge of
  a table that goes on (`--shadow-edge`) and the veil behind a
  dialog (`--veil`, set on `::backdrop` itself) have dark values too.

  The tokens of `app.css`. Every text colour keeps 4.5:1 (WCAG AA for
  small text) against every background it is used on, in both modes.
  `test_ui_frame.py` computes it from the stylesheet.

  | Token | Light | Dark |
  |---|---|---|
  | `--bg` | `#f9fbfe` | `#0f1420` |
  | `--surface` | `#ffffff` | `#171d2b` |
  | `--surface-2` | `#eef3fa` | `#1f2736` |
  | `--border` | `#dde5f0` | `#2c3648` |
  | `--border-strong` | `#c9d3e1` | `#3a4659` |
  | `--text` | `#14213d` | `#e6ebf5` |
  | `--text-muted` | `#56657e` | `#9aa8bf` |
  | `--text-faint` | `#5f6e86` | `#8391a8` |
  | `--accent` | `#2560c8` | `#6ea0ff` |
  | `--accent-soft` | `#e8f0fc` | `#1d2c4a` |
  | `--on-accent` | `#ffffff` | `#0f1420` |
  | `--ok` | `#13703f` | `#4ac98a` |
  | `--ok-soft` | `#e5f5ec` | `#173326` |
  | `--bad` | `#b5301c` | `#f0776a` |
  | `--err-soft` | `#fdefed` | `#3a1f1f` |
  | `--warn` | `#955204` | `#e0a458` |
  | `--warn-soft` | `#fdf5e8` | `#33291a` |

- **Density**: row height 40 px, card
  padding 20 px, one type size for text and one for the small line under
  a name. A row of a mail list is two lines (2026-12-12): the sender by
  its name, or its address when it has none, the subject and the date on
  the first, the start of the text on the second. A line too long ends
  in an ellipsis, the whole stands in its title, and the date never
  breaks. At 1280 px such a row stays within 64 px, which the browser
  suite measures.
- **Icon and logo**: the project's 3D icon from `assets/brand/` heads
  the sidebar and is the favicon. The 3D logo with its word mark
  and its claim, "The mail client for AI agents and automations",
  stands above the card of the pages outside the layout
  (`bare.html`): the sign-in page, the page of the code after the
  password, the page a provider sends the browser back to, and the
  pages of connecting an app (6.8), in dark mode
  with a light word mark. `assets/build.py` makes the copies in
  `static/img/`.
- **Sidebar**: light, not dark, with the accent on the active entry.
  Collapses to a top bar under 860 px.
- **Phone**: under 860 px the actions in the head of a page go to a
  line of their own where they do not fit beside the heading, and
  wrap there. The head of a page stays in view while the page
  scrolls, under 560 px only where it holds Save, as on Settings, and
  scrolls away elsewhere. Under 560 px the head of a page puts the
  heading, the trail and the actions each on a line of their own, the
  trail cut at its end, and a row of a mail list is a block: the sender
  and the date on a line, the subject and its snippet, then the rest
  (2026-12-12), its tick box before the sender. A row of the log and of
  the audit is a block as well: the time, its tag and its way on on a
  line, the rest each on a line below. A label stands above its value,
  in the facts of a page as on Settings, and the recovery codes stand in
  one column. Under 860 px the card of the folders beside the mail is
  folded, its head "Folders · Inbox" naming the folder shown, and opens
  without a script. In a wider window it stands open, its head the
  card's own, where the browser can show a folded card's content.
  The browser suite holds the main pages to it at 390 and at 700 px:
  no page wider than the window, no control past its card
  (`browser/test_narrow_pages.py`).
  Other tables keep their columns. Under 860 px the actions of a row
  stay at the right edge of a table wider than its card, with a
  shadow while more of it lies beyond, and the column Credentials of
  Accounts is left to the account's page (2026-12-22). The buttons
  of a form wrap to a second line where the window is too narrow.
- **Components**: the parts pages share are macros in
  `components/ui.html`, the grant editor in `components/grants.html`, the
  connection fields in `components/connection.html`, the rows of the
  audit in `components/audit.html`, the fields of a webhook in
  `components/webhook.html`, the step of the second factor in
  `components/factor.html`, the form a person changes their own
  password with in `components/password.html`, a list edited in the
  page and saved once in `components/lists.html`. The filter bar, the pager, the related
  list, the Danger card, the secret card and every icon are macros. A
  tag, a field and a plain button may be written in the page with the
  classes of `app.css`. `filter_bar` with its chips, `facts`, `related`
  and `breadcrumb` are among them.
- **Icons**: a hand-picked set of [Bootstrap Icons](https://icons.getbootstrap.com/)
  (MIT), one sprite `static/img/icons.svg` with the licence beside it.
  `assets/mailbox-service/icons.py` names them and makes the sprite from the npm
  package of a pinned version, checked by its SHA-256. A new icon is a
  line there. The macro `icon(name)` draws one in the colour of the
  text around it. The primary action of a page (Create, Save, Send,
  Connect, New message, Mail) and the red button of the Danger card keep
  their word, with an icon beside it. Everything repeated per row is
  an icon alone, its word the tooltip (`title`) and, with the record's
  name, what a screen reader hears (`aria-label`). A touch screen
  shows no tooltip: there and in a narrow window every icon gets its
  word back, Copy, Forward and Revoke as well, by the default of the
  macros. Pencil, bin, plus, envelope and the eye of a password field
  are plain on their own and stand alone, but the envelope of Mark
  read and Mark unread, which names its word (2026-12-22). There a finger finds room as well: an
  icon or small button is at least 40 px each way, the small field
  beside it as high, a tick box 20 px, also beside words that wrap, and
  the controls of a row stand 8 px apart. A link that looks like a
  button holds its icon and word in the middle of that height, as a
  button does.
- **Tooltips** are the browser's own `title`, no part of our own
  (2026-12-21). A tooltip names a thing in a few words, and what a
  person needs to decide stands in the page, never in a tooltip alone.
  Every mark that is not plain by itself carries one: an icon alone,
  a tag of a right with its plain words (`right_word`), what an account
  can do, where a setting's value comes from and that it is read at
  the start, a user of the API alone, the dot of unread mail, a text
  cut short with its whole text, such as a user's description under
  its name. A count, a state such as active or
  connected and a name stand plain.
- **One icon, one meaning**: an icon says one thing on every page, and
  two controls side by side never share one. A new meaning takes an
  icon of its own.

  | Icon | Means |
  |---|---|
  | `pencil` | change this row or this part |
  | `pencil-square` | write a new mail |
  | `file-earmark-text` | the drafts |
  | `send` | send now |
  | `hourglass-split` | the outbox, and putting a mail into it |
  | `send-check` | the sends, what went out |
  | `download` | save a file to this computer |
  | `file-earmark-arrow-down` | take from the configuration into the database |
  | `box-arrow-in-down` | import a role into a form |
  | `slash-circle` | revoke a token |
  | `x-circle` | end the connection of an app |
  | `trash` | remove |
  | `plus-lg` | add or create |
- **A locked control looks locked**: a button the page locks
  (`disabled`, or `aria-disabled="true"` on a link) is faded to half,
  shows no hand and does not change when pointed at. What it waits for
  stands beside it: the label of a batch bar counts the ticked rows, a
  step of Settings says "Waits for your 2 changes: save or discard
  them first.", and a notice says that the browser asks for a passkey.
- **A remark is neutral, a success green**: a plain notice (`notice`)
  says how something is, on the colours of the page. Green
  (`notice ok`) is the message that a form did what it was asked,
  amber (`notice warn`) and red (`notice err`) what needs a look. A
  remark that stands at several places is one sentence, kept once in
  the code, such as where passkeys work.
- **A tag's colour has one meaning**: blue (`tag accent`) is a right
  and nothing else, a group in the text's font and a single right in
  the font of a name, both of one size. A grey outline (`tag`) is a
  fact, such as "you", "default", "changed here" or "recommended".
  Green, amber and red are a state. What waits for the person, such
  as "changed, not saved", is amber.
- **Red on a control** says that it removes or ends something: the
  button of the Danger card, Revoke, Delete draft, the bin of a row
  and the button of a question that cannot be undone. An icon button
  of that kind is red at rest as well, where the other icon buttons stay
  quiet until pointed at: a touch screen points at nothing (2026-12-22).
  A locked one stays faded. Sign out in the
  account menu is red as the entry that ends the session, the one red
  control whose step a new sign-in takes back.
- **A fold says what it holds**: its head names the content and, where
  it has them, the count or the values set, "Grants · 1", "Limits · at
  most 5 a day, folders", "Folders · Inbox", a group of Settings with
  "2 not default". What a person comes for most stands open or one
  fold deep: the accounts and the rights of a grant stand open in its
  row, and only its limits fold once more.
- **Distances**: cards stand 16 px apart (`--gap`), also inside a form
  that holds several of them. Fields stand 12 px apart, in a grid and
  one under another outside it.
- **A card's head**: the title, then its description in small muted
  text, then what stands at the right. A folding card's head, its
  summary, looks the same with its chevron before the title. On a
  phone the description takes a line of its own under the title.
- **Controls side by side are alike in form**: the same height, font
  size, inner spacing and radius, on one line. Colour and weight still
  say what a control does: a delete stays red, the main action stays
  filled. A batch bar and the form at a row use the small size
  (`small`, 30 px high), for its selects as well. A bar of fields
  without a search puts its fields and Show on one line. Cancel is a
  button everywhere. The tools over the grants of a form, Add a grant
  and the choice of a role with Import, are small as well.
- **One height for the normal size** (2026-12-22): a text field's
  height is the measure, 38.5 px (`--control` in `app.css`). A text,
  date or choice field, a button and the row of a list stand at it in
  every browser. An empty list shows only the row for a new entry and
  is one text field high, and with entries it grows by rows of that
  height. The small size stays 30 px. An icon button of the normal
  size stands at it as well, and is at least as wide: Delete for good
  in the head of a message, beside Newer, Older and Reply. A tick, a
  text of several lines, a link button, a small icon button and an
  entry of a menu keep their own height. Under 860 px and on a touch
  screen the measure is 40 px, the height a small control has there
  for a finger, so a row of both stands even. The bin and the plus of
  a list then take the height of a row inside its frame, so an empty
  list stays one field high.
- **A row takes the size of what leads it** (2026-12-22): where a text
  field, a choice field or a main button of the normal size leads a
  row, the buttons beside it are of the normal size too, such as Add
  beside a new keyword, the eye beside a password, Reset to default on
  Settings and Newer and Older beside Reply. Where small buttons lead,
  the tools over the grants or the bar for ticked rows, a choice field
  there is small as well. A small icon button keeps its size, and so do the
  bin and the plus in the row of a list. `tests/browser/test_row_sizes.py`
  holds the pages that had a small button beside a normal field to it.
- **The question before a form**: a form that changes much carries
  `data-confirm`, the question and in a sentence after it what happens
  and what stays. `app.js` asks it in the page's own dialog, with the
  form's button word (`data-confirm-label`) and its icon, and red
  where it cannot be undone (`data-confirm-danger`). A screen reader
  hears the question and the sentence (`aria-describedby`). Escape and
  Cancel close it, nothing is sent. Where the action is itself a
  Cancel, such as Cancel send, the way back reads "Keep it". Without
  the dialog the browser asks.
- **The question before an editor is left**: an editor carries
  `data-unsaved`, the mail form and the editors of rights of a user
  and a role, New user and New role among them. With a field that holds
  other than the page brought, or shown again with what was typed
  (`data-typed`: refused, or a role loaded), the browser asks before
  the page is left. The form's own buttons leave without it. The page
  Settings asks the same way while it counts a change. Another form of
  the page, such as Sign out or the time zone beside the editor of a
  name, asks in the page's dialog, "Leave without saving?", before it
  is sent (2026-12-23): the browser would ask once it was sent, and the
  form could be sent a second time meanwhile.
- **Copy**: every secret shown once has a copy button beside it, the
  recovery codes one for all of them. Where the browser offers no
  clipboard, a page not on https or localhost, the button selects the
  text instead.
- **Times in lists**: tokens, devices, sends, the outbox, webhooks, deliveries
  and the last sync of an account show a time under a day ago as "3 minutes ago", older ones as date
  and time, the full stamp always as the tooltip (macro `ago`). Audit,
  log, the facts of a record and the message keep the full stamp.
- **Keys**: `/` puts the cursor in the page's search field, Escape
  closes the dialog.
- **No inline style or script**: the content security policy stays.
  htmx only where a page asks the service again by itself: the
  sign-in with a code, and the table of Accounts and the card Service
  of the overview, which reload every 30 seconds. Every other form is a plain post, and a
  destructive one asks first through `data-confirm`. A redirect
  answered to htmx is `204` with `HX-Redirect`, which htmx follows as
  a whole page. `web/pages/templates.py` alone reads and writes the
  headers of htmx, so another version of htmx touches one module of
  Python (`test_code_rules.py`).
- **Nothing from elsewhere**: no CDN. Every script, style, font and
  image the UI loads is kept under `static/`, as htmx and the icons
  are. A test checks the templates and the stylesheet for it.
  `assets/mailbox-service/vendor/package-lock.json` records the version of each, for
  the freshness report, and a test holds it to what the UI ships. A
  new version of htmx moves the file, its note with the digest of the
  file in its npm package, and the lockfile together. The page `/ui/docs`
  keeps its copy of Swagger UI the same way, in
  `web/pages/docs/vendor/swagger-ui/`, and the lockfile records it too. The browser
  suite (section 8, rule 7) is the one check that runs its JavaScript:
  it runs outside the default test run, and the CI job `browser` runs
  it.
