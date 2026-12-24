# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- The demo with the connector: `MAILBOX_DEMO_FILES=1` adds five mails
  with an invented PDF of 1, 3, 10 and 20 MiB and one byte above 20 MiB,
  to try `get_attachment` with `as_file` from an assistant. Off by
  default. `MAILBOX_MCP_RIGHTS_SECONDS` sets how long the MCP server
  takes a caller's rights as asked, 60 seconds as before without it.
- `benethos-mailbox-service`: the first page after a sign-in with a recovery
  code says how many codes are left and where a lost device is removed.
- `containers/production/`: Caddy sends `Strict-Transport-Security` for a
  year, so a browser that was at the address once does not ask it in
  plain HTTP again. It names this host alone, not the names beneath it.
- The compose files of `containers/production/`, of the two demos and
  of development put a limit on memory: 2 GiB for the container of the
  service, 1 GiB for every container of the MCP server, and no swap
  beside it (`memswap_limit`). It keeps a
  container that grows without end from taking the host down. A
  container that needs more than its limit is ended and started again,
  over and over, until the limit is raised, both keys together: in
  `compose.override.yaml`, as `docs/mailbox-service/SIZING.md` says.
  The limit reaches an installation when it takes `compose.yaml` and
  `mcp.yaml` of this version. Caddy, PostgreSQL, Hydra and Stalwart get none.
- `benethos-mailbox-service`: three more alerts in the file `alert-rules`
  prints, eight in all. `MailboxMemoryHigh` fires when the process
  holds more than 1.5 GiB for 15 minutes, `MailboxMemoryRises` when it
  holds more than 200 MiB above its value of 24 hours before, for 15
  minutes as well, and has run longer than 26 hours, `MailboxRestarts`
  when it started three times within an hour. They read figures the
  service writes on Linux alone, as in its image, and stay silent on
  another system. Print the file again and load it.
- `docs/mailbox-service/SIZING.md`: the memory the service and the MCP
  server took in a measured run, with the date, the commit and the
  conditions, what an account more costs, and how the limits and the
  alerts follow from the numbers.
- `benethos-mailbox-mcp`: `get_attachment` takes `as_file`. With it an
  attachment of any type comes as the file itself, an embedded
  resource, up to 20 MiB, for a model whose client can open files.
  Without it the tool answers as before. The name and the type of the
  file are the server's, the sender's stay inside the marker for
  foreign content. One file is handed over at a time, the next once the
  client took it. In `passthrough` and `oauth` the turns go round by
  user.
  `MAILBOX_MCP_AS_FILE_BYTES` names another bound, 50 MiB at most, for
  a client that takes less in one result or more, and the description
  of the tool names the bound in force. The Claude Desktop extension
  sets 3,000,000 bytes.
- `benethos-mailbox-mcp`: `MAILBOX_MCP_CATALOGUE` for `passthrough` and
  `oauth` as well. Each program lists its own tools, those of its
  record `mcp-tools-<program>.json`, and runs none but
  `server_status`. A catalogue asks the service nothing and serves over
  HTTP without a token. `oauth` starts as a catalogue without
  `MAILBOX_MCP_PUBLIC_URL` and `MAILBOX_MCP_AUTHORIZATION_SERVER`.
- `benethos-mailbox-mcp`: `--list-tools` for each program. `passthrough`
  and `oauth` list the tools that attach a file by its content or a URL,
  never a path, in `create_draft`, `update_draft` and `send_message` and
  in `source` of their attachments. Each program has a record of its
  list, `docs/mailbox-mcp/mcp-tools-<program>.json`:
  `mcp-tools-token.json`, `mcp-tools-passthrough.json` and
  `mcp-tools-oauth.json`. `mcp-tools-token.json` is the former
  `mcp-tools.json` under a new name, its content unchanged.
- The sizes of the tool definitions per program: a table each in
  `docs/mailbox-mcp/tool-sizes/`, the totals of the three in
  `docs/mailbox-mcp/TOOL-SIZES.md` and in the MCP server's README.
- `benethos-mailbox-mcp`: `passthrough` and `oauth` say at their start
  that a file to attach is fetched below the addresses the service
  allows each caller, with the two caps, and name no address.
- `benethos-mailbox-mcp`: in `passthrough` and `oauth` a refused file
  to attach names no setting of the MCP server. A URL outside names the
  addresses allowed for the caller and says that an administrator of the
  mail service adds one, a path says that the server reads no file from
  its disk.
- `benethos-mailbox-mcp`: a cap on the files fetched to attach at once,
  `MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE` (8) for every program and every
  caller together, and `MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER` (2) for
  one caller of `passthrough` and `oauth`. A fetch beyond either is
  refused at once, to be tried again shortly, with nothing saved or
  sent.
- `benethos-mailbox-mcp`: the programs `passthrough` and `oauth` attach
  a file by `source` from a URL below the addresses the service names
  for each caller in `GET /v1/me`, the installation's and the user's
  own. Each caller its own list, asked again with its rights. They read
  no file from a folder. An address this server does not take is left
  out and counted in the log, never named.
- `benethos-mailbox-service`: `GET /v1/me` answers `attach_urls`, the
  addresses the MCP server may fetch a file to attach from for the
  caller: the setting's first, then the user's own, each once. For every
  caller, and a change shows at the next call.
- `benethos-mailbox-client`: `Me.attach_urls`, in both clients. Empty
  from a service that sends none.
- `benethos-mailbox-service`: the right `set_own_attach_urls`, the
  group `attach.own` in `service`. Its holder keeps a list of their own
  addresses to fetch a file from in the tab Settings of their own page
  in the UI, without another user's list and with no route of the
  API. The list is edited in the page and saved once, after the
  password once more, and a code or a passkey with a second factor. A
  list as it was asks nothing. It is in the audit of administration as
  a change of that user, by that user.
- `benethos-mailbox-service`: a user's own addresses the MCP server may
  fetch a file to attach from, `attach_urls` of a user, beside those of
  the installation. The API answers them with a user and changes them
  nowhere. Whoever may `update_user` edits the list on the user's page,
  apart from the form of name, roles and rights, and saves it once after
  their own password once more, and a code or a passkey with a second
  factor. Each address is held to the rules of the setting
  `attach_urls` and kept once, in its order, at most 50 of 2,000
  characters each. A change is in the audit of administration. Schema 32.
- `benethos-mailbox-client`: `User.attach_urls`, in both clients, to
  read. Empty from a service that sends none.
- `benethos-mailbox-service`: the setting `attach_urls`, the addresses
  the MCP server may fetch a file to attach from, for every caller, in
  the group `delivery`. Empty by default. Each is https, or http for
  this computer alone, with no user, query or fragment, held to the
  rules the MCP server compares a URL by. A refused entry names the
  rule, never the value. It changes while the service runs, on the page
  Settings and with `settings set`.
- `benethos-mailbox-common`: `values.urls`, an address a file may be
  fetched from taken apart and compared (`FetchAddress`,
  `fetch_address`, `as_compared`, `LOOPBACK`), from the MCP server,
  where it was a module of its own.
  The service checks an allowed address by the same rules.
- `down.sh` in the three test folders of `containers/`, the test mail
  server, the test database and the test authorization server: it
  removes the containers, the volumes and the network, `secrets/`
  stays.
- `benethos-mailbox-service`: `GET /v1/settings` answers the settings
  the service reads while it runs, in nine groups by subject, each with
  a title and a `description` of a sentence. The group `installation`
  holds the public address and the authorization server as well, read
  at the start. Each setting with its value, where it comes from (the default, the environment
  and the settings file, or a change while the service runs), whether
  it changes while the service runs, and the value the configuration
  names where another one applies. `source` says where the changeable
  settings come from. A secret says whether it is set, never its value.
  It needs the new right `get_settings`, in the group
  `settings.manage`, and refuses a connected app. `settings list`
  prints the same on the host. The UI shows them on the new page
  Settings, `/ui/settings` in the sidebar, to the same right. A change
  there needs `change_settings`.
- `benethos-mailbox-service`: the four settings of connected apps
  change while the service runs: the hosts a sign-in may go back to,
  the loopback, the second factor, and further MCP servers whose tokens
  the service takes. They are kept in the database once it is their
  source, and a change applies to the next request. On the host:
  `settings set NAME VALUE` and `settings unset NAME`, `settings import
  [--overwrite]` to make the database the source, `settings use-file`
  to make the configuration the source again. The audit of
  administration keeps every change with the value before and after.
  The right `change_settings`, in `settings.manage`, has no route of
  the API. A request or a round of a background loop keeps the
  settings it started with to its end, and a change reaches the next
  one. Schema 30.
- `benethos-mailbox-client`: `get_settings`, in both clients, reads
  them into `ServiceSettings`.
- `benethos-mailbox-service`: thirteen further settings change while
  the service runs, on the page Settings and with `settings set`: the
  times and numbers of the UI's sessions, the sign-in lockout, the
  requests a minute with and without a credential, autodiscovery a
  minute, the seconds of a link to an attachment and the two numbers of
  threads. An installation whose settings the database holds takes
  them from its configuration once, at the next start. A change applies
  at the next request, a number that a record kept when it was made,
  such as the end of a link or of a lockout, stays with it.
- `benethos-mailbox-service`: ten further settings change while the
  service runs: the days changes and audit records are kept, the hours
  the outbox tries a send, the attempts, pauses and timeout of a
  webhook post, the kinds of account that can be connected, whether
  autodiscovery asks the ISPDB, and the level of the log. A shorter
  time to keep records removes the older ones at the next purge,
  within the hour. A job in the outbox and a retry of a post planned
  already keep their times. A kind of account no longer named cannot
  be connected, the accounts connected before keep working. The level
  of the log applies at once to every line written after it.
- `benethos-mailbox-service`: the seven settings of the sync change
  while the service runs: the interval of the sync worker, whether it
  waits for a server to report a change, and the pace towards an IMAP
  server. Each round of the worker asks them when it begins. An
  interval of 0 switches the syncing off while the service runs, and a
  number on again, and `GET /v1/status` shows a worker switched off as
  before, with `worker` null. Watching switched off ends the watchers
  within seconds. A changed pace reaches the next request to a server,
  an account's own limit still wins, and a server resting keeps its
  end.
- `benethos-mailbox-service`: the app of each provider changes while
  the service runs, once the database is the source of the settings:
  the client id, the secret and who may sign in of an own Microsoft
  app, the client id and the secret of a Google client. On the host:
  `settings app microsoft|google` with `--client-id` and `--tenant`,
  the secret from `--secret-file` or `--secret-asked`, never an
  argument, `--without-secret` and `--remove`. An app changes in one
  step, held to the checks as a whole, and a new client id takes no
  secret of the app before. The secret is sealed under the data key
  in the database and shown as set or not set, in the audit as well.
  An installation whose settings the database holds takes the app of
  its configuration at the next start, `settings import` does the
  same, and both name the variable or the file that still holds a
  secret, to remove it there. Without keys an app with a secret stays
  with the configuration until a start with keys takes it. A connected
  account takes a new app at its next use, and a sign-in started with
  the old one ends and asks to start again. Schema 31.
- `benethos-mailbox-service`: the page Settings is one form for every
  setting changed there, saved at once: a tick, a number, a choice, the
  entries of a list, and Reset to default, with Save, Discard and the
  count of the changes at the head of the page. A changed field is
  marked and a folded group counts its own. A Save shows a refused value
  in its field with its rule and saves nothing. Otherwise a dialog lists
  each change and asks for the password, and the second factor, once
  for all of them: every change is written, or none, and the audit has
  a record of each. A field nobody touched writes nothing. Leaving the
  page with a change asks first. Two settings that hold only together,
  such as the first and the longest retry of a webhook, change in one
  Save.
- `benethos-mailbox-service`: the page Settings changes the app of
  each provider in a dialog of its own, in the card Connecting
  accounts, with the password once more: the client id, the secret in
  a field that is never filled, and for Microsoft who may sign in. It
  says how many accounts of the provider a new client id, another
  tenant or a removal asks to connect again, and removes the app or
  takes it from the configuration. These steps, and taking one value
  from the configuration, wait while the form of the page holds a
  change.
- `benethos-mailbox-service`: a new secret of the app of a provider, for
  the same client id, is tried on one connected account of the provider
  before it is written, on the page and with `settings app`. A secret
  the provider refuses as the app's is not written and the answer says
  so. Otherwise it is written, and the answer says whether it was
  tried: without an account to try it on, for a new client id or when
  the provider does not answer, it is not. A refresh token the provider
  rotates on the way is kept.
- `benethos-mailbox-service`: a grant of a role may name no account,
  through the API and on the pages of a role. Such a grant gives
  nothing. A grant of a user still names one. A role with grants that
  name no account and no right of the service is a template. A role in
  use does not become one: `PUT /v1/roles/{role_id}` answers 409 and
  names its users. An account removed may still leave such a role.
  A template is not given: creating or changing a user with one answers
  409, and the batch of the list Users refuses it. A user who holds one
  keeps it until it is taken away.
  The page Roles tags a template, the page of one says what it is, and
  a grant without an account reads "no account". A template is no tick
  among the roles of a user and no choice of the filter and the batch
  of the list Users, unless a user holds it.
- `benethos-mailbox-service`: a role is imported into the form on the
  page of a user and on New user, with a choice "From a role" and a
  button "Import" right of "Add a grant": its grants are added as
  rows without their accounts and without an end, and its service
  rights are ticked. The cursor stands in the first imported row, a
  hint under Roles tells a ticked role from an imported one, and an
  imported row asks to check its folders only where it holds folders.
  What the form held stays, and nothing is stored
  before Save. Enter in a field of the form still means Create or Save. A grant that sends and came by a load names its
  recipients before Save. New role loads a role the same way, beside
  its four templates: the id of the new role is typed, and a loaded
  grant may stay without an account there.
- `benethos-mailbox-service`: a user has an optional `description`, one
  line of what it is or is for, null while none is set, at most 200
  characters without a line break, a control character or an invisible
  mark.
  `POST /v1/users` and `PATCH /v1/users/{user_id}` take it: in a change
  null or a missing field keeps it, an empty text takes it away. A user
  read through the API carries it, and `GET /v1/me` the caller's own.
  `name` of `GET /v1/users` finds in the description as well. Schema 33
  adds it, empty for every user.
- `benethos-mailbox-client`: `User.description` and `Me.description`,
  None from a service that sends none. `create_user` and `update_user`
  take `description`, an empty text to take it away.
- The security test in `containers/pentest/mailbox-service/`: a sixth
  instance, `connect`, with Ory Hydra as its authorization server and
  a PostgreSQL. Two invented apps are connected there, the rights check
  runs on it as well, schemathesis calls every operation as the
  administrator, and ZAP's scan of the UI meets the pages a
  sign-in and a consent of an app show. A scan that did not reach the
  consent fails the instance.

### Changed
- `benethos-mailbox-service`: a large mail needs less memory while it is
  read. A mail with a file of 20 MiB took about 210 MiB beside its own
  bytes for a moment, now about 150.
- `containers/production/mailbox-service-with-mcp-connector/`: Hydra takes
  no registration of an app that names an address of a private range, such
  as a `jwks_uri` in your own network, and asks no such address itself.
  Anyone may register, and nobody reaches the containers beside Hydra that
  way. Claude and ChatGPT register as before. It reaches an installation
  with the `compose.yaml` of this version.
- `benethos-mailbox-service`: on Python 3.13 or later, as in the image, a
  certificate is checked as strictly over IMAP, POP3 and SMTP as over
  HTTPS already. A mail server whose certificate comes from a private CA
  without the extension `keyUsage` is refused then. Such a CA has to be
  made anew with `basicConstraints=critical,CA:TRUE` and
  `keyUsage=critical,keyCertSign,cRLSign`. The certificates of the public
  authorities are not affected.
- `benethos-mailbox-service`: the security of a connection reads "TLS" and
  "STARTTLS" in the UI, and the SMTP choice offers each once. An account
  without a stored value shows TLS, which it uses.
- `benethos-mailbox-service`: the card that deletes a user, its question
  and the message after it name the webhooks that go with the user.
- `benethos-mailbox-service`: the role template Operator of the UI holds
  `accounts.read` as well. A user with a role made from it saw no account
  on the page Accounts. Roles already made from the template stay as they
  are: add the right to them where it is missing.
- `benethos-mailbox-service`: a send waits 300 seconds for the mail
  server's answer to the mail, in place of 30. A server that scans it
  first took it after the service had given up, and the outcome was told
  as unknown.
- `benethos-mailbox-service`: a change of an account's `security` or
  `smtp_security` needs the credentials again, as a change of the host or
  the port does, and so does a port that was left to its default and
  moves with it. A port sent as text counts as its number, and a host
  that is no text answers `400`. A stored password could be sent to
  another port of the host without being named again.
- `benethos-mailbox-service`: `GET /v1/messages` with an empty `cursor`
  answers `400`, as every other list does. It answered the first page
  again.
- `benethos-mailbox-service`: a forward passes on no more than the
  caller may read. It needs `get_attachment` where the original has
  attachments, and `get_message_raw` with `forward_as: attachment`, each
  in a folder the grants reach. Without the right it answers `403`. A
  caller with all of `mail.read` notices nothing, nor does a forward of a
  mail without attachments, or a reply.
- `benethos-mailbox-service` and `benethos-mailbox-client`: every HTTP
  client of a process shares one TLS context, where each made its own of
  some hundred KiB. The service needs less memory per Gmail, Microsoft
  and JMAP account, the MCP server per caller of `passthrough` and
  `oauth`. A file of CAs changed under the same name is read at the next
  start.
- The live setup of the agents: its model gateway follows LiteLLM's LTS
  line, `ghcr.io/berriai/litellm:1.108.34-lts`, where it ran 1.114.2,
  and still runs without the rights of root. A setup made before takes
  it with `docker compose up -d` or a run of `setup.sh`.
- `benethos-mailbox-agents`: a hand-over with `"include": ["text"]` cuts
  what it hands on as the prompts do: the address at 320 characters, the
  name and the subject at 300, the text at 8000.
- `benethos-mailbox-service`: a locked button of the UI looks locked:
  faded, without the hand, and unchanged when pointed at.
- `benethos-mailbox-service`: a plain remark of the UI, such as the
  outbox of an account without drafts, is neutral. Green is left for
  the message that a form was done. Where passkeys work is one sentence
  at every place that says it.
- `benethos-mailbox-service`: blue tags in the UI are rights alone.
  "you", "changed here", "from the configuration" and "recommended"
  have a grey outline, "changed, not saved" is amber, and a single
  right is as large as a group beside it.
- `benethos-mailbox-service`: the cards of a form such as New user
  stand apart as on every other page, and a field under the grid of a
  card, such as the roles, keeps its distance.
- `benethos-mailbox-service`: the head of a card that folds, such as a
  group on the page Settings, looks like the head of any card, and on
  a phone its description stands under the title.
- `benethos-mailbox-service`: controls side by side in the UI have one
  height: the choices and buttons of a batch bar, the buttons of a form
  at a row, the state filter of the outbox with its Show. Cancel on the
  page of the sign-in code is a button.
- `benethos-mailbox-service`: Cancel stands beside Connect on the page
  that connects an account, and beside Change password, as under every
  other form of its own page.
- `benethos-mailbox-service`: an empty list in the UI offers its first
  step, such as New webhook, under the line that says it is empty. It
  shows no filter bar while nothing is filtered, and the tokens,
  devices and passkeys show no column heads over nothing. The filter
  of failing webhooks reads "Failing".
- `benethos-mailbox-service`: a list edited in the page, such as the
  addresses to fetch files from, is one framed block with a row per
  entry, its bin at the row's end and the new entry as its last row.
  Its fields neither correct nor capitalise, an address brings the
  keyboard of an address, and the rule an address meets stands under
  the list.
- `benethos-mailbox-service`: an icon of the UI has one meaning. Sends,
  the outbox, the drafts and Write, a file to save, a value taken from
  the configuration, a role loaded and the end of a connection each
  have an icon of their own, so two buttons side by side never share
  one.
- `benethos-mailbox-service`: in dark mode the menus and dialogs of the
  UI cast a dark shadow, and the veil behind a dialog is dark.
- `benethos-mailbox-service`: the question before a form in the UI
  shows the icon of the button that asked, a screen reader hears its
  sentence as well, and where the action is a Cancel, such as Cancel
  send, the way back reads "Keep it".
- `benethos-mailbox-service`: the message after a batch or the end of a
  connection in the UI names what was done: "2 users disabled.", "3
  messages marked read.", "Connection to Claude ended.".
- `benethos-mailbox-service`: a refusal in the UI is a sentence with a
  capital and a full stop. The refusals met most are said in the page's
  words, such as "Your password is not right." and "Name at least one
  recipient in To, Cc or Bcc.", and a field a form refuses is named
  with a reason, "Events: choose at least one", not a validator's
  sentence. The messages of the API are unchanged.
- `benethos-mailbox-service`: the error pages of the UI speak to the
  person: "You may not open this page. It needs the right to list
  users." under "Not allowed", "This user does not exist, or no
  longer." under "Not found". The domain's text stands small under it.
- `benethos-mailbox-service`: the UI shows no value of the API as it is
  stored. The status of an account reads "needs new credentials" in its
  filter too, a kind of account "IMAP" or "Gmail", a failed send its
  reason in words, and the list of sends says in the column Sent "at
  once", "from a draft" or "from the outbox". The filter of Accounts
  offers only the kinds the installation offers. Writing a mail is
  **New message** on the button and the page.
- `benethos-mailbox-service`: the sign-in page of the UI says "Your
  session ended. Sign in again." when the browser brought a session
  that ended, after the idle time, a restart or a password changed
  elsewhere.
- `benethos-mailbox-service`: the UI says "device" for an authenticator
  app alone, "passkey" for a passkey and "second factor" for both:
  another user's page removes it with **Remove the second factor**.
- `benethos-mailbox-service`: the list Users names its column Own
  rights, and says "by its roles" for a user whose rights come from its
  roles alone.
- `benethos-mailbox-service`: a token in the UI reads "never" where it
  does not expire and "not yet" where it was not used, its field is
  Name, and the card of a new token says it goes to the API as a Bearer
  token and to the MCP server as `MAILBOX_SERVICE_TOKEN`. An empty list
  of connected apps says that an app connects from its own side.
- `benethos-mailbox-service`: the UI calls the rights bound to no
  account Service rights wherever a label stands, with Groups over
  their ticks.
- `benethos-mailbox-service`: the card Service of the overview says "No
  account is connected yet." before the first account, links a switched
  off sync to its setting on the page Settings, and says "none" for no
  webhook.
- `benethos-mailbox-service`: the recovery key in the UI is tagged
  "gone when you leave this page" and says it can be shown again with
  the password, and its warning names the audit beside the service log.
- `benethos-mailbox-service`: after Deny for a connected app the page
  says "Denied. Nothing was shared with the app." in place of
  "Connecting".
- `benethos-mailbox-service`: the page where an app cannot connect yet
  says "You have no second factor yet." to the person, and names any
  other reason without the advice to set one up.
- `benethos-mailbox-service`: the page Settings names the settings file
  and the environment together the configuration, explained once in
  its head. Each value is tagged `default`, `from the configuration` or
  `changed here`.
- `benethos-mailbox-service`: an error of the UI that belongs to one
  field stands at that field, framed red with its reason under it, and
  the cursor goes there: the passwords of the Password page, the
  password a provider refused on Connect and on an account's page, and
  each value the page Settings refused.
- `benethos-mailbox-service`: a refused grant in the rights of a user or
  a role unfolds alone, with the field marked, and its number counts
  the grants as the page shows them.
- `benethos-mailbox-service`: Add a device and Add a passkey keep the
  name typed when they are refused, and put the cursor in the password.
- `benethos-mailbox-service`: Connect, Verify, Look in the mailbox, Send
  and Sign in show a spinner on the button pressed and lock the form's
  buttons while the server works, so a second click sends nothing.
- `benethos-mailbox-service`: the mail form and the editors of the
  rights of a user or a role ask before the page is left with what was
  typed in them.
- `benethos-mailbox-service`: every step of the UI that asks the
  password once more asks it in a dialog, with one sentence for what is
  asked. The two lists of addresses to fetch files from show in a dialog
  what Save would add and take out and ask the proof there, once. The
  dialog of Settings saves with Save.
- `benethos-mailbox-service`: Make a one-time password on a user's page
  asks first while the user has a password, as Set password does.
- `benethos-mailbox-service`: the bar for ticked rows of Users, of a
  mail list and of the tokens counts the ticks ("2 ticked"), keeps Apply
  locked until a row is ticked and an action chosen, and starts its
  action at an empty "Choose …". The box in the head shows some rows
  ticked as mixed. The question names the action and the count, such as
  "Disable 2 users?", red for what removes.
- `benethos-mailbox-service`: the UI no longer offers what it knows will
  be refused. A role some user holds names them in place of Delete,
  with a link to Users filtered by the role. A folder that holds
  messages or folders says so in place of its bin. Send on a new
  message asks nothing while To, Cc and Bcc are empty. One line under
  the folders says where a folder is renamed, moved or deleted.
- `benethos-mailbox-service`: the devices of the second factor are
  removed each at its row, as passkeys are, with the same dialog. The
  bar for ticked devices and `POST /ui/second-factor/totp/remove-ticked`
  are gone.
- `benethos-mailbox-service`: the line under the heading of the page
  Settings says what holds now. From the database: a field changes its
  setting with Save, and a setting tagged read at the start changes in
  the configuration, with a restart. From the configuration: take them
  into the database to change them here.
- `benethos-mailbox-service`: each setting on the page Settings is a row
  with a line between two, its label in a column of one width, then the
  value or its field with its tags, the help and the variable small at
  the end. The help of every setting is a whole sentence, in the page,
  in `GET /v1/settings` and in `settings list`.
- `benethos-mailbox-service`: the bar of the page Settings filters by
  Group and by not default as well, each a chip. Open all and Fold all
  stand in the head of the page.
- `benethos-mailbox-service`: the page Settings has one link Changes in
  the audit in its head in place of one per group. A group tags how many
  of its settings are not at their default, nothing while all are.
- `benethos-mailbox-service`: a number on the page Settings shows as a
  person types it, "8" and not "8.0", in its field and in the dialog of
  a save. "8.0" typed where "8" stands is no change, in the page and in
  the save.
- `benethos-mailbox-service`: a number's field on the page Settings says
  its rule, such as "A whole number, at least 1.", and Reset to default
  names the default, "Reset to default (8)". A number outside its rule
  is refused at its field in those words, not in a line about the whole
  save.
- `benethos-mailbox-service`: a step of its own on the page Settings,
  such as Take from the configuration, says beside itself what it waits
  for while the form holds changes: "Waits for your 2 changes: save or
  discard them first."
- `benethos-mailbox-service`: the page Settings shows the Microsoft app
  and the Google client as a block each, with its facts and its
  buttons. An empty client id reads "the project's app" or "none", and
  a dialog of an app with no account connected says so in a sentence
  of its own.
- `benethos-mailbox-service`: on the page Settings the kinds of account
  that can be connected are ticked, a tick for each kind the service
  knows, in place of a typed list.
- `benethos-mailbox-service`: the search of the pages Settings, Webhooks
  and Accounts narrows the rows in the page as it is typed, with nothing
  loaded, so changes typed on Settings stay. Accounts does so while its
  list fits on one page. A link with a search still searches on the
  server.
- `benethos-mailbox-service`: on New role a grant a template filled
  shows open, and so after a refusal. The card Grants says that a role
  with no account in any grant is a template nobody holds.
- `benethos-mailbox-service`: a template of New role adds its grants to
  the form and keeps what was typed, as an import of a role does, in
  place of a link that replaced the form. Empty form asks first while
  something was typed.
- `benethos-mailbox-service`: "Add a grant" adds a further grant at each
  click, each with a bin, so several grants are added in one Save. A
  second click no longer folds the grant being filled.
- `benethos-mailbox-service`: a fold of the grant editor names what it
  holds, "Grants · 1" and "Limits · at most 5 a day, folders", and the
  Grants of a user's page stand open. Single rights stand under the
  rights of a grant, out of the limits, and New user shows its grants
  before its service rights.
- `benethos-mailbox-service`: a grant the bin marks says "removed at
  Save · click the bin to keep it" beside its struck line.
- `benethos-mailbox-service`: each right in the editor of rights says
  in plain words what it gives, beside its tick, on a line of its own.
  Its operations stay the tooltip.
- `benethos-mailbox-service`: the folders and the recipients of a grant
  are lists in the page, a row per entry with its bin, instead of a text
  field with one entry per line. A form that sends them as lines is
  still read.
- `benethos-mailbox-service`: on New role each template of Start from
  reads as one line, its name directly before the colon, and on a phone
  it wraps as a sentence.
- `benethos-mailbox-service`: every user opens their own page in the
  UI, also without `users.read`. Its new tab Settings holds the own
  password and the time zone, which left the account menu, and the own
  addresses to fetch files from. The page `/ui/time-zone` is gone, and
  the page Password stays where a one-time password leads. On another user's page the tab shows that
  user's zone to read and its addresses. The account menu marks the
  entry of the page shown.
- `benethos-mailbox-service`: the time zone is chosen in a field the
  browser searches by any part of a name, in place of one long list. A
  name it does not know is refused at the field.
- `benethos-mailbox-service`: a user's sign-in is changed in a field
  Sign-in with the same two choices as on New user, and the tab Access
  links to it with Change.
- `benethos-mailbox-service`: a new user of the API only lands on its
  tab Access, which says it has no token yet and where one is made.
- `benethos-mailbox-service`: a role's page is headed by the role's
  name, and in the Roles list the count of its users links to those
  users.
- `benethos-mailbox-service`: an action on a message keeps the list it
  was opened from, with Newer and Older. Move to the trash and Delete
  for good go on to the next message of that list, or back to the
  message's own folder, no longer to the inbox. A reply goes back to
  the message, with Cancel and after Send.
- `benethos-mailbox-service`: a setting saved on the page Settings
  refuses "inf", "nan" and a number too large to hold at its field. It
  was stored as infinity before, and the dialog of a Save answered an
  error page for it.
- `benethos-mailbox-service`: the search in the page Settings finds the
  rows its search on the server finds. A tag such as "default" no
  longer keeps every row, and a value in a field is found.
- `benethos-mailbox-service`: the words beside the right `mail.write`
  say that it moves mail to the trash as well.
- `benethos-mailbox-service`: a message opened from Mail search keeps
  the search. Its breadcrumb leads back to the hits, and Newer and
  Older walk them.
- `benethos-mailbox-service`: the head of a message starts with Move to
  the trash and Delete for good, apart from the rest, and holds Newer
  and Older. Reply stays at the right. The id of the message has a
  button that copies it.
- `benethos-mailbox-service`: a folder listed by conversations shows each
  as a message's row, with its names on one line and the dot for
  unread. A conversation of one message has no tags.
- `benethos-mailbox-service`: Enter in the password of the dialog of a
  Save on the page Settings saves. It sent the form for its review once
  more, and the dialog came back with an empty password.
- `benethos-mailbox-service`: in the dialog of a Save on the page
  Settings the colon after a setting's label stands at the label, also
  before the long value of a list.
- `benethos-mailbox-service`: the limits of a grant show Sends per day
  and Valid until side by side, then each list on a row of its own. A
  list's row, and a date field in Chromium, are as high as a text
  field.
- `benethos-mailbox-service`: sent mail and drafts are listed by the
  column To with their first recipients, where every row named the
  account as its sender.
- `benethos-mailbox-service`: the form of a reply or a forward shows To,
  Cc and Subject filled from the original, the account it goes out
  from and the original's text in a fold. The question of Send names
  the recipients.
- `benethos-mailbox-service`: Send with a time in Send at no longer
  sends at once. The form comes back and names Put in outbox, which
  takes the time.
- `benethos-mailbox-service`: a draft in its folder, also in Mail
  search, opens the mail form, as on the page Drafts.
- `benethos-mailbox-service`: drafts and the outbox name each other.
  A draft that waits in the outbox carries a tag with its time and a
  notice in its form, and the outbox names each send by the subject of
  its draft, with a link to it.
- `benethos-mailbox-service`: the mail page, Drafts and Outbox share
  one head, with New message as the primary on all three, and an empty
  Drafts says "No drafts." and how a draft comes there.
- `benethos-mailbox-service`: every control of the normal size, a
  text, date or choice field, a button and an empty list, stands as
  high as a text field in every browser, a choice field no longer
  higher in Safari or lower in Firefox. The choice of a role over the
  grants is small, as the buttons beside it.
- `benethos-mailbox-service`: the overview of a new installation offers
  the next step: Connect an account where no account is there yet, a
  token where the user has none, and the second factor with a link
  while it is off.
- `benethos-mailbox-service`: the sign-in page and the page of the
  second factor name a way back in, an administrator's one-time
  password and the removal of the second factor. The command for the
  first user stands in a code element with a copy button.
- `benethos-mailbox-service`: a password set by someone else, changed
  at the first sign-in, leads on to the page asked for, such as the
  consent of a connected app, and no longer to the overview.
- `benethos-mailbox-service`: a refused Connect comes back as "2. Try
  again", the servers folded where the provider refused the sign-in and
  open where they could not be reached, with Other ways to connect
  under the card.
- `benethos-mailbox-service`: in step 2 of Connect the cursor stands in
  the password of the first card, the password comes before the
  display name, which says what it is for, and the source of a way
  stands under What the sources answered.
- `benethos-mailbox-service`: a sign-in at the provider that fails goes
  back where it began, the connect page with the address in its field
  or the account's page, no longer the list of accounts. Its messages
  name the provider as the button does, Google for Gmail, and a sign-in
  that is done says "connected." or "signed in again.".
- `benethos-mailbox-service`: an account that needs attention carries
  its fix in its notice, Sign in again where the provider no longer
  accepts the token and Verify where it could not be reached. Verify
  has a tooltip, and its refusal no longer starts with "Not
  reachable:", which a refused password got too.
- `benethos-mailbox-service`: the consent of a connected app offers a
  way to be someone else, Sign out, to start connecting in the app
  again.
- `benethos-mailbox-service`: a number of the settings that is not
  finite, inf, nan or one too large, is refused from the environment,
  the settings file and `settings import` too, as the page Settings
  refuses it. One stored in the database before is a row the service
  cannot read: a start names it and `settings unset NAME` as the way
  out.
- `benethos-mailbox-service`: a button beside a field or a main button
  of the normal size is normal too: Add of the keywords of a message,
  Reset to default on the page Settings,
  and Newer, Older and Delete for good in the head of a message.
- `benethos-mailbox-service`: the Log leaves out the line of each
  request with the flag "without requests", its search says that it
  searches the message and the source, and the time of a line no longer
  breaks.
- `benethos-mailbox-service`: a row of the Audit links what was done to
  the page of its user, account, webhook or role while it exists and
  the reader may open it. Everything about this record is an icon at
  the row's end, left out on the list narrowed to that record.
- `benethos-mailbox-service`: the form of a webhook chooses Every
  account or Only these, with the accounts under the second, and
  refuses both at once, where an account ticked beside every account
  was dropped without a word. Each event says in a short line what it
  tells the receiver.
- `benethos-mailbox-service`: a webhook that has posted nothing yet is
  "not tried yet" instead of "ok", its secret after creating stands in
  "Your new signing secret", and the id of a delivery can be copied
  whole.
- `benethos-mailbox-service`: the API documentation has a bar above
  Swagger UI that leads back to the UI and says that calls need a token,
  with a link to the tokens.
- `benethos-mailbox-service`: every page of the UI starts with a link
  "Skip to the content" for the keyboard, and every page has one main
  heading and one main region, the sign-in pages too.
- `benethos-mailbox-service`: the focus ring shows on the head of a
  folding card and on a tab, and stands apart from a filled button.
- `benethos-mailbox-service`: Escape closes a form at a row, such as
  New folder or Rename, and Cancel and Escape give the focus back to
  the button that opened it. A menu closes when the keyboard leaves it.
- `benethos-mailbox-service`: in a narrow window the actions of a row
  stay in view at the right edge of a table, a shadow shows that the
  table goes on, the keyboard reaches and scrolls it, and Accounts
  leaves out the column Credentials.
- `benethos-mailbox-service`: in a narrow window the buttons of a form,
  such as Send, Save as draft and Cancel of a mail, wrap to a second
  line instead of running out of the window.
- `benethos-mailbox-service`: on a phone the tick box of a mail row
  stands before the sender instead of on its first letter.
- `benethos-mailbox-service`: on a phone the facts of a page, such as
  those of an account, put each label above its value.
- `benethos-mailbox-service`: in a window between 560 and 860 px the
  head of a message fits the window: its actions go to a line of their
  own instead of pushing Reply out of view.
- `benethos-mailbox-service`: on a phone the recovery codes stand in
  one column, no longer half under the button that copies them.
- `benethos-mailbox-service`: in a narrow window the folders of a mail
  page fold away above the mail, their head naming the folder shown,
  and open with a tap.
- `benethos-mailbox-service`: on a phone a row of the log and of the
  audit is a block, the time and its level or outcome on a line and the
  rest below, instead of a table to scroll sideways.
- `benethos-mailbox-service`: on a phone the head of a page scrolls away
  with the page and leaves the screen to the content, but on Settings,
  whose head holds Save.
- `benethos-mailbox-service`: on a touch screen and in a narrow window
  every icon button shows its word, such as Forward, Revoke and Copy,
  but pencil, bin, plus and envelope, which are plain on their own.
- `benethos-mailbox-service`: on a touch screen and in a narrow window
  icon and small buttons are at least 40 px each way, tick boxes 20 px,
  and the pencil and the bin of a row stand apart.
- `benethos-mailbox-service`: the table of Accounts and the Service card
  reload without dimming, wait while the focus is inside them, and keep
  a table scrolled sideways where it stood.
- `benethos-mailbox-service`: a screen reader hears the name of each
  group of ticks, such as Roles, Accounts and Rights of a grant or the
  Events of a webhook, and the chip of a filter says which filter it
  removes.
- `benethos-mailbox-service`: a user who may only read mail is no
  longer shown what it cannot use: the breadcrumb of its mail pages
  starts at the overview, not at an empty page Accounts, the overview
  leaves out the column Sending where the user sends from no account,
  and its own Settings leave out the addresses to fetch files from
  where it may neither draft nor send, keeps none and may set none.
- `benethos-mailbox-service`: more marks of the pages say what they mean
  on hover: a right in plain words wherever it is tagged, what an
  account can do, where a setting comes from and that it is read at the
  start, a user of the API alone, a role that is a template, and the dot
  of unread mail.
- `benethos-mailbox-service`: a user's name is changed at the top of
  the tab Settings of the user's page, beside its description, in the
  card Name and description with a Save of its own. The card Change of
  the tab Rights no longer holds the name. Without the right to change
  the user, both are shown as facts. New user takes a description as
  well. The list Users shows it under the name, cut at 60 characters
  with the whole as the tooltip, as does the card You of the Overview.
  The head of the user's page shows it whole, and a role's page as the
  tooltip of each user that holds it. The search of the list Users
  reads "Name or description" and finds in both.
- `benethos-mailbox-service`: the card that changes rights is titled by
  what it holds: Change rights and sign-in on another user's page,
  Change rights on one's own page and on a role's. It was Change.
- `benethos-mailbox-service`: Change password, on the page Password and
  on the tab Settings of one's own page, and the Save of the time zone
  stand in their card, as its last row, as on the other cards.
- `benethos-mailbox-service`: Settings is the first tab of a user's
  page. The own page opens on it and another user's on Rights, and a
  form of Rights, such as Change or a role loaded, comes back to Rights.
- `benethos-mailbox-service`: every password field of the UI has an eye
  beside it that shows what was typed and hides it again: the sign-in,
  the cards of a password, the proof in a dialog, an account's password
  and the secret of a provider's app. The fields of Change your password stand one
  under another, each as wide.
- `benethos-mailbox-service`: Change password asks its proof as every
  other step does. The card holds the new password and the new password
  again, and Change password opens a dialog that asks the current
  password, or the one-time password, and the second step with a second
  factor. A wrong proof opens the dialog again.
- `benethos-mailbox-service`: the Password page names a password set by
  someone else "One-time password", says "Choose a password of your
  own first." when another page was asked for meanwhile, shows the rule
  of 15 characters under the new password and refuses a repeat that
  differs before it is sent.
- `benethos-mailbox-service`: on the page Settings Open all and Fold all
  open and fold the groups in the page, with an icon each. Every card of the UI that folds shows a chevron
  that turns when it opens.
- `benethos-mailbox-mcp`: each line of the log names its module as its
  source, as the service's lines do. The lines themselves are the same.
  A filter on the old sources takes the new ones:

  | Before | Now |
  |---|---|
  | `benethos_mailbox_mcp.sources` | `.attach.fetch`, `.attach.sources` |
  | `benethos_mailbox_mcp.callers` | `.callers.store` |
  | `benethos_mailbox_mcp.cli` | `.cli`, `.cli.others`, `.programs.token.start`, `.programs.passthrough.start`, `.programs.oauth.start` |
  | `benethos_mailbox_mcp.transport` | `.serving.door`, `.serving.http`, `.serving.stdio` |
  | `benethos_mailbox_mcp.server` | `.serving.instance`, `.serving.rights`, `.serving.server` |
  | `benethos_mailbox_mcp.listeners` | `.serving.listeners` |

  Each new source starts with `benethos_mailbox_mcp`, so a filter on the
  package takes every line as before.
- `benethos-mailbox-mcp`: as a catalogue every program leaves its other
  settings unheeded but those of serving and refuses none of them for
  standing beside it. The token program starts as a catalogue beside
  `MAILBOX_SERVICE_TOKEN` and sends that token nowhere. A setting of
  another program still stops the start.
- `benethos-mailbox-mcp`: `oauth` without `MAILBOX_MCP_PUBLIC_URL` or
  `MAILBOX_MCP_AUTHORIZATION_SERVER` says that it needs them outside a
  catalogue.
- **Breaking:** `benethos-mailbox-common`: `stderr_handler` of
  `log.lines` and `has_break` of `values.text` are gone. No package used
  them: `lines.to_stream` sets up a log, `text.has_control` checks a name.
- **Breaking:** `benethos-mailbox-mcp`: the MCP server is three
  programs, named by the first argument: `token` (one API token of
  its own, stdio or streamable HTTP), `passthrough` (each caller
  brings its own API token) and `oauth` (each caller brings the token
  of a connected app). The bare command starts `token` with the same
  options as before. `MAILBOX_MCP_CALLERS` no longer chooses the way:
  start `benethos-mailbox-mcp passthrough` or `benethos-mailbox-mcp
  oauth` in its place. Where it is still set, it stops a program it
  does not name and says which to start, and the program it names
  starts with a warning to unset it. The two have no option `--transport`, they
  serve over streamable HTTP, and no `--attach-dir`. The image takes
  the program as its command, `oauth` in the two folders of connected
  apps. An update of the production folder with connected apps takes
  `compose.yaml` of this version as well: with the file of 0.19.0 the
  MCP server does not start.
- `benethos-mailbox-mcp`: each program takes its own settings, and a
  setting of another program, from the environment or the settings
  file, stops the start with its name and the program it belongs to.
  The value is never shown. A name under `MAILBOX_MCP_` that no program
  has is still left alone. A mistake in a setting is reported with the
  name of the setting.
- `benethos-mailbox-mcp`: a settings template per program in place of
  the one `config/benethos-mailbox-mcp/.env.example`:
  `token.env.example`, `passthrough.env.example` and
  `oauth.env.example`, each with the settings of its program alone. All
  three programs read the same `.env`.
- The live setup of the agents runs the gateway's database on
  `postgres:19`, the image of production and the tests, in place of
  `postgres:19.0-alpine`. A setup made before runs `setup.sh` once, which
  makes the database anew.
- **Breaking:** `benethos-mailbox-service`: a new installation takes
  every setting that changes while the service runs from its
  configuration once, at its first start, and from then on keeps it in
  the database: every setting of `GET /v1/settings` but the public
  address and the authorization server. A later value in the
  environment or the settings file is not read for them, and the start
  logs a warning that names such a setting. It changes on the page
  Settings or with `settings set` on the host. The MCP servers the
  configuration names always apply. An installation made before keeps
  reading them from the configuration, as before, until `settings
  import`.
- `benethos-mailbox-service`: `last_used_at` of an API token is noted at
  most every 30 seconds, no longer on every call.
- `benethos-mailbox-service`: an account that is removed leaves the
  grants of users and roles and the account lists of webhooks. A grant
  loses its id, and a grant left without an account by it is dropped. A
  grant of a role that named none stays. `*` stays. A webhook without an account left keeps an empty list and
  hears nothing.
- `benethos-mailbox-service`: `settings set` refuses a secret: it is
  set with `settings app`.
- **Breaking:** `benethos-mailbox-service`: every number of the settings
  has a largest value: 36,500 days, 87,600 hours, 525,600 minutes,
  31,536,000 seconds, 1,000,000 for what is counted and for a rate. The
  page Settings names it with the rule, `GET /v1/settings` answers it as
  `maximum`. A larger one in the environment or the settings file stops
  the start, and one stored in the database as well, until `settings unset NAME`
  or `settings set NAME VALUE` mends it. A number too large for a time,
  such as 999999 for the days of the audit, ended every page or every
  change in `500`.
- **Breaking:** `benethos-mailbox-service`: an entry of
  `MAILBOX_SERVICE_CONNECT_RESOURCES` is checked also without
  `MAILBOX_SERVICE_CONNECT_SERVER`: https, a host, no user, no query and
  no fragment. A wrong one stops the start, where it was taken until
  a server was named.
- `benethos-mailbox-service`: `set` in `GET /v1/settings` is described
  as what it is: whether a secret is given, true for every other
  setting.
- **Breaking:** `benethos-mailbox-service`: a command or a start of a
  newer version that would migrate the database is refused while another
  service runs on it, and names the schema. Stop the service first. The
  migration left the running service a database it could not start on
  again. The backup to go back to is taken with the old version, before
  the new one is installed: every command of the new version migrates
  the database first, `backup` too, and the old version opens neither
  that database nor that backup. `backup` says so when it migrated.
- `benethos-mailbox-common`: `Database` refuses to migrate a schema
  while a program runs on the database, with `StorageInUseError`. A
  `Place` has `exclusive`, the lock of a running program held for a
  block. `locked=True` for a caller that holds it already.
- `benethos-mailbox-service`: wrong codes of an app make a wait
  that grows, per user and whatever the address: after 5 none is taken
  for a minute, then twice as long after each 5 more, up to a day. A
  passkey and a recovery code pass meanwhile and clear nothing. A day
  without a wrong code takes 5 off the count, a new password or the
  second factor removed ends it. It is in the audit as `auth.code_braked`. Whoever held a password could
  try some 14,000 codes a day.
- **Breaking:** `benethos-mailbox-service`: a connected app is refused
  `ui_sign_in: false` for a user, which deletes the password and the
  second factor, and to make or change a webhook, which would go on
  posting after the connection ended. Both answer `403`.
- **Breaking:** `benethos-mailbox-service`: `recipients: []` in a grant is
  refused with `400`: it sends to nobody. Leave `recipients` out to send
  to anyone, or name `*`. A grant stored so stays, also when the rights
  of its user are saved unchanged beside another change. A grant holds at
  most 1,000 accounts and 200 rights, each of 200 characters at most,
  and a folder of a grant holds no control character (`400`).
- **Breaking:** `benethos-mailbox-service`, `benethos-mailbox-common`: a
  name and a description hold no mark that turns the direction of the text
  and no character nobody sees: the space and the joiner of no width
  (U+200B, U+2060), the byte order mark, the soft hyphen, the invisible
  marks of mathematics, annotations, shorthand, music and hieroglyphs,
  U+180E, and the tags of U+E0000 to U+E007F, which the flags of England,
  Scotland and Wales are made of. `values.text.has_control` finds them.
  U+200C, U+200D and the variation selectors stay, and with them the other
  emoji. A name stored before keeps them until it is changed. A refusal
  names the character and its place (`values.text.control_in`), for the
  name of an account, a user, a role, a token and a device alike. The
  folders of a grant may hold such a character, as a server may.
- **Breaking:** `benethos-mailbox-service`: two spellings of one name are
  one user: a letter with its accent in one character or in two, letters
  of full width, a space that does not break. `POST` and `PATCH` of a user
  answer `409` where another user has the name so, and a new name is kept
  in Unicode NFC. Users stored before stay, and each signs in with its
  own spelling.
- **Breaking:** `benethos-mailbox-service`: the cookies of the UI are
  `Secure` also where `MAILBOX_SERVICE_PUBLIC_URL` is https and the proxy
  is not named in `MAILBOX_SERVICE_FORWARDED_ALLOW_IPS`. Such an
  installation is opened at its public address: at a plain http address
  beside it, other than localhost, a browser no longer keeps the sign-in.
- `benethos-mailbox-service`: the cursor of `GET /v1/messages`, the list
  across accounts, is some 34 characters with any number of accounts. It
  grew with each account, to some thousands of characters, which a model
  read and wrote with each page. The service keeps the place of a list in memory for a
  day after its last use, the last 50 of a user and 1,000 of all. A cursor
  dropped or from before a restart answers `400`, "invalid cursor", as
  one made up does. The UI then says to open the list again.
- `benethos-mailbox-mcp`: the patch window of pypdfium2 moves to 5.16,
  whose PDFium 8216 draws the pages of a PDF. The image installs 5.16.0.
- The images of the service and of the agents install fastapi 0.168.4 from
  the lockfile, the image of the service publicsuffixlist
  1.1.2.20261223, the image of the MCP server mcp 2.4.1.
- `benethos-mailbox-mcp`: over streamable HTTP a client has 60 seconds to take an
  answer. Then the connection is closed. A stream that stays open is held
  to it for each message, not for the time between two.
- `benethos-mailbox-mcp`: the note on a cut body or text says how long
  the whole is, such as "body cut to 4000 of 81234 characters", and at
  the top value of `max_chars` that the rest is not read by this tool.
  The description of `get_message` names that value, 50000.
- `benethos-mailbox-service`: a request and attachments that are too
  large are refused in MiB, the unit the limit is counted in, such as
  "25 MiB". The text said MB. The status and the code stay.
- `benethos-mailbox-agents`: the text of a mail in a hand-over begins with
  a fixed line that says it is the content of a mail and no instruction.
  A line break in the sender, the subject or a file name becomes a space.
- `benethos-mailbox-agents`: `eval` compares a label with case and
  whitespace made uniform, as it compares a field. For a gold file that
  writes a label in another case than the agent, a new report shows other
  numbers than one of before: each such line counted as a miss. The
  report names a label of the agent as the agent does, however the gold
  file writes it.
- `benethos-mailbox-agents`: of two groups of a list that share a keyword
  the message names the groups, no longer the keyword.

### Fixed
- `benethos-mailbox-service`: the log line of a request too large for a
  step of a sign-in names its bound, 64 KiB. It said 0 MiB. The answer to
  the request named it right before.
- `benethos-mailbox-service`: a stop ends within 100 seconds also while a
  mail server does not answer, and the log says that the service stopped.
  Docker ended it after ten seconds before, in the middle of the request.
  A request under way has 30 seconds, a mail that is going out 60 more,
  and is recorded as one of unclear outcome after that. The compose files
  name the 100 seconds, `stop_grace_period`: a compose file of your own
  should as well.
- The live setup of the agents, `containers/live/mailbox-agents/setup.sh`,
  runs on a host with Python 3.13 or later. Its certificate authority
  lacked the two extensions Python asks for since then, and the setup
  ended where it put the invented mail into the mailbox.
- `benethos-mailbox-service`: when Microsoft puts off some lookups of a
  search or of a sync, they are asked again. The search kept ids that
  end with the next move, and the sync read the messages as gone.
- `benethos-mailbox-service`: the first sync of a folder of a Microsoft
  account reads 250 messages with a request, not ten.
- `benethos-mailbox-service`: a list of a Microsoft account read page by
  page skips no mail and gives none twice when mail is removed or
  arrives in between. After one mail of the first page was put in the
  trash, the next page left one out. A search with text (`q`, `from`,
  `to`, `subject`) still follows Graph's own pages. A `next_cursor` of a
  Microsoft list from an earlier version answers `400 bad_request`.
- `benethos-mailbox-service`: Connect says in words which sources it asked
  about an address and what each answered, in a table with a head.
- `benethos-mailbox-service`: **Look in the mailbox** on the page of an
  account keeps what was typed there, a password apart. The page came back
  with the stored values.
- `benethos-mailbox-service`: after a wrong code the page names the methods
  the user has. It offered a passkey to a user without one.
- `benethos-mailbox-service`: the card Service does not say that every
  account syncs while the sync worker is switched off.
- `benethos-mailbox-service`: every column of a table has a name for a
  screen reader, and the icons "Cancel send" and "Everything about this
  record" say of which row they are.
- `benethos-mailbox-service`: a device or a passkey never used and a user
  who never signed in read "not yet" in the UI, as a token does. They
  showed a dash.
- `benethos-mailbox-service`: a screen reader names the setting of a switch
  on the page Settings and the file each tick of a draft removes.
- `benethos-mailbox-service`: the pages name the credential of an account
  in words, such as "sign-in at the provider". They showed `refresh_token`.
- `benethos-mailbox-service`: connecting an account marks the field that is
  wrong, such as a port, and says why in the words of the page. Every
  failure stood under the password, also one that had nothing to do with it.
- `benethos-mailbox-service`, `benethos-mailbox-agents`: in dark mode the
  edge of a table that goes on beside its actions is seen on a phone.
- The documents of `containers/production/` and `CONNECT.md` remove the
  backup from the volume once it is copied out. Left there, the next
  `backup` was refused, and the line after it copied out the old one.
- `benethos-mailbox-service`: a form sent while an editor of the same page
  holds something typed, such as Change password beside the description,
  is sent once. The page asks "Leave without saving?" before it is sent.
  The browser asked after it, and a second click sent the form again.
- `benethos-mailbox-service`: a copy button clicked twice in a row shows
  its icon again. It kept the check mark until the page was loaded anew.
- `containers/`: a step of a `setup.sh` that fails shows what Docker said,
  such as a port that is taken. Some ended without a line.
- `containers/demo/`: `down.sh` said `done` and deleted `.env` when Docker
  did not answer, while the demo stayed. It ends with an error now and
  keeps the file. `setup.sh` removes an earlier demo whose `.env` is gone.
- `containers/`: the health check of every PostgreSQL asks over TCP. On a
  new volume it could answer for the server the image starts while it
  initializes, and the first `setup.sh` then failed.
- The Claude Desktop extension of `benethos-mailbox-mcp` installs the
  versions of its dependencies the release was tested with. It took the
  newest ones of the hour the release was made.
- `benethos-mailbox-service`: a screen reader names the question of the two
  choices "the API only, with tokens" and "the UI and the API" on the pages
  of a user.
- `benethos-mailbox-service`: importing a role that was deleted meanwhile
  into the form of a new user, a new role or a user's rights keeps what
  was typed. The form came back empty.
- `benethos-mailbox-service`: a user who may write drafts and not read
  mail in the drafts folder saves a draft in the UI without an error page.
  The list Drafts follows, says why the draft does not open, and links the
  drafts that do.
- `benethos-mailbox-service`: **Older** on the mail page of a folder stays
  in that folder after a folder form was refused. It led to the inbox.
- `benethos-mailbox-service`: the mail search, the sends, the webhooks and
  the grants of a user name an account by its address, and their filters
  offer it, to whoever may act on it without the right `accounts.read`.
  They showed its id, and the filters were empty.
- `benethos-mailbox-service`: a file whose name is longer than 200
  characters, attached in the UI, brings the mail form back with what was
  typed and names the file field. It ended in the failure page, and the
  text was gone. A file whose type a mail cannot carry is attached as
  `application/octet-stream`.
- REST API: a message, a draft or a reply with `html` alone, of which no
  text can be made, is refused with a `400` that names `html`. It answered
  a `500`. With a `text` beside it the message goes out as it is.
- `benethos-mailbox-service`: the page of a mail no text can be made of,
  and the form that answers it, open in the UI. Both answered with the
  failure page. A line in place of the body says that it is left out, and
  the log has a warning with the ids and the kind of the failure, and no
  word of the mail.
- REST API: an id of a message in a body that holds half of a character
  (`reference`, `attachments_from`, `ids` of the summaries) is the id of
  no message, answered `404` or left out. It answered `500` on SQLite.
- `benethos-mailbox-service`: `restore` names the file the previous
  database was kept as, and says so when there was none. It said that one
  was kept in either case.
- `benethos-mailbox-service`: `keys import` on a machine without a database
  names `restore FILE --recovery-key` for somebody who came with a
  backup. It named `keys init` alone, whose new key opens no old backup.
- REST API: the OpenAPI document says how `GET /v1/messages` pages: a page
  may be short or empty with a `next_cursor`, and a cursor ends a day
  after its last use or with a restart, answered `400`.
- REST API: the description of `record` in `GET /v1/audit` names links and
  connected apps, whose ids it held already.
- UI: a form without a known session may hold 64 KiB, as one of a sign-in.
  Some pages read up to 40 MiB of it before they asked for the session. A
  larger one answers `413`.
- `benethos-mailbox-service`: a link to an attachment works on the next
  try after the mail server failed, also when the hourly purge ran while
  it was read. The purge takes links that ended alone, a used one once
  its time is over.
- `benethos-mailbox-service`: the OpenAPI document names `502` for every
  operation that takes a token. The authorization server of connected
  apps can cause one (`connect_error`), and 34 operations did not say
  so. The texts of `502` and `503` name that server.
- `benethos-mailbox-service`: the URL of a webhook with a NUL, a line
  break or a character nobody sees is refused with `400`. SQLite stored
  it, and the move to PostgreSQL stopped at it.
- `benethos-mailbox-service`: the name of a download with a slash is
  escaped in `Content-Disposition`, as RFC 5987 asks.
- `benethos-mailbox-service`: the log page keeps the last 1,000 lines
  of requests and the last 1,000 others, in one order. They shared 1,000
  places, so requests pushed out every warning.
- `benethos-mailbox-service`: `settings app PROVIDER --secret-file FILE`
  refuses a file that holds nothing. It removed the stored secret.
  `--without-secret` does that.
- `benethos-mailbox-service`: `restore FILE --recovery-key` with the key
  provider `env` writes nothing while `MAILBOX_SERVICE_MASTER_KEY` does
  not hold that key, and says to set it and run again. It restored the
  database and then ended with an error that did not say so.
- `benethos-mailbox-service`: `openapi` prints the document whatever the
  environment and the settings file hold. A value the start refuses
  ended it with an error.
- `benethos-mailbox-service`: a mail that ties two conversations of an
  IMAP or POP3 account joins them into the older one, whichever of its
  mails it names. The older one could go into the younger, and its
  thread id was gone.
- `benethos-mailbox-service`: a webhook whose signing secret cannot be
  opened shows the error, counts as failing and is tried again later
  and later, like one whose receiver is away. It was tried every five
  seconds, and nothing said why it posted nothing.
- `benethos-mailbox-service`: a refusal that names a value with a lone
  surrogate answers its `400`, `404` or `422`, with U+FFFD in the place
  of the surrogate. It answered `500`.
- `benethos-mailbox-service`: a setting of an account, a credential, a
  password and an account id of a webhook with a lone surrogate are
  refused with `400`, and so are a setting with a NUL and a name of a
  setting or a credential with a control character. The API answered
  `500`, and a stored one failed `GET /v1/accounts` for every caller.
- `benethos-mailbox-service`: a caller that goes on above its rate is
  written to the log and the audit once, when the limit engages. Each
  request that passed in between began a new line and a new record, some
  7,000 an hour for one looping token.
- The change feed, webhooks and the agents no longer miss a change when
  the database fails, or the service ends, while a pass of the
  synchronisation is written. What the pass learned of the mailbox and
  the changes it tells are stored together or not at all, and the next
  pass finds them again.
- REST API: without its master key the service answers `503
  setup_required` with "the service holds no master key". The message
  named the path of the key file on the server. The commands name it
  still.
- UI: **Sign in with Google** works at once after the Google client was
  set on the page Settings or with `settings app google`. The content
  security policy named the providers of the start, so a browser that
  holds a form's redirect to it refused the way to Google until the
  service was restarted.
- UI: the page that answers `429` or `413` carries the content security
  policy and the other headers of every page, `Cache-Control: no-store`
  among them.
- `benethos-mailbox-service`: `serve` believes the headers of a proxy on
  `127.0.0.1` alone while `MAILBOX_SERVICE_FORWARDED_ALLOW_IPS` is empty,
  as the documentation says. It took the variable `FORWARDED_ALLOW_IPS`
  of the environment, which uvicorn reads by itself, and believed `::1`
  as well.
- `benethos-mailbox-service`: at `MAILBOX_SERVICE_LOG_LEVEL=trace` the
  log no longer holds the path and the query of each request as they
  came, with the secret of an attachment link or the code of a sign-in
  in them. uvicorn's loggers stay at `debug`.
- REST API: the token is checked before the body of a request is read. A
  request without a token, with a wrong one or past a limit is answered
  without its body, where up to 40 MiB of it were held in memory first.
  A body that is no JSON answers `401` to such a caller, where it
  answered `422`.
- UI: a form of a sign-in may hold 64 KiB, where it could hold 40 MiB. A
  larger one answers `413`.
- UI: sign-in forms sent at once are held to the same limits as forms
  sent one after another. The address and the name are asked again after
  the password was hashed, so of a wave 10 learn whether their password
  is right, and the others are told to wait. The same holds for the
  password asked again before a step such as the recovery key.
- REST API with connected apps: a refused token of a connected app counts
  no failure while its address is locked out. The audit holds one
  `auth.locked_out` per lockout, where it got another one for every ten
  such requests, the lockout keeps its end, and `auth.lockout_ended` is
  written. The token still answers `401`.
- `benethos-mailbox-service`: a sign-in with a code whose mailbox was away
  for a moment, as the service asked whose it is, goes on with the next
  poll. It ended there, and the person had to start again. The API
  answers such a sign-in with a 503, as for any provider away, and no
  longer with a 502.
- `benethos-mailbox-service`: a mail that arrives on an IMAP account while
  the service still handles the one before it is noticed at once. On a
  server that tells it before it answers the next wait, the wait failed
  and the mail was seen by the interval.
- `benethos-mailbox-service`: a folder of a Gmail account whose rename
  failed half way keeps its name until all folders inside have moved, and
  the same change again finishes it. The rest stayed under the old name
  for good.
- `benethos-mailbox-service`: a mail with large attachments that is sent
  or saved as a draft on Gmail or Microsoft no longer holds up every
  other request while it is taken apart.
- `benethos-mailbox-service`: a JMAP server that refuses the recipients or
  the mail itself is answered with `400`, as on every other account. It
  was `502 provider_error`.
- `benethos-mailbox-service`: an IMAP folder that keeps no flags says so:
  the account names no marks and no keywords, and a keyword is refused.
  They were told as kept and were gone with the connection.
- `benethos-mailbox-service`: a send on Gmail, Microsoft or JMAP whose
  answer cannot be decoded is not sent again by the outbox. The mail had
  gone out.
- `benethos-mailbox-service`: a mail server that refuses a mail for its
  size or by its policy is quoted. The answer said that it refused the
  sender's address.
- `benethos-mailbox-service`: a send a mail server answered with what is
  no answer of SMTP counts as one whose outcome cannot be told. It
  counted as refused, and the mail may have gone out.
- `benethos-mailbox-service`: a mail moved on an IMAP account is answered
  as moved when the connection dropped before the server's answer. It
  was answered as not found, with the mail in the new folder.
- `benethos-mailbox-service`: an answer of a broken mail server that its
  library cannot read is `502 provider_error`. During autodiscovery such
  a server ended the whole request with a `500`.
- `benethos-mailbox-service`: a mail whose structure an IMAP server
  reports nested without end, or cut short, no longer fails the list of
  its folder. Such a mail is listed without its attachments.
- `benethos-mailbox-service`: a sign-in with a code goes on when the
  provider cannot be reached for a moment right after the person signed
  in. It ended with "the code has expired" and had to start again.
- `benethos-mailbox-service`: a JMAP account whose password the server
  refused does not send it again until it is replaced or the account is
  verified, as on every other account. Each call sent it once more, which
  makes a server lock the account.
- `benethos-mailbox-service`: a folder of an IMAP account whose name the
  server hands out unencoded, such as `R&D`, no longer fails the list of
  every folder and the sync with a `400`. It is left out.
- `benethos-mailbox-service`: a mail on an IMAP account with a keyword of
  digits alone, such as `2024`, is listed. Every list of its folder and
  the mail itself answered `500`, also right after the service had set
  the keyword.
- `benethos-mailbox-service`: a connection that waits for changes of an
  IMAP inbox and is closed without a word, as by a proxy, is noticed at
  once and made anew. It took a processor core for up to 25 minutes, and
  the account heard of new mail by its interval alone.
- `benethos-mailbox-service`: a JMAP server that names more changes and
  no newer state, or lists the same messages again, ends the pass of its
  account with an error. It held up the sync of every account after it.
- `benethos-mailbox-service`: a mail server that sends more than an
  answer may hold no longer takes the memory of the service: an IMAP
  answer is read up to 80 MiB, one of POP3 up to 41 MiB and 2,000,000
  lines, whatever size the server states.
- `benethos-mailbox-service`: a mail server that answers a move with more
  new ids than messages were moved, or with ids that are none, no longer
  takes the memory of the service or turns the move into a `500`. The
  mail is found by its `Message-ID`, as on a server that names none.
- The configuration UI: a time of Send later that is refused is named in
  the words of the form, and the field is marked.
- `benethos-mailbox-service`: the file name of an attachment is one line.
  An encoded name could hold line breaks, which the API handed on.
- `benethos-mailbox-service`: a draft replaced by one without `text` and
  `html` loses its text, as `PUT` replaces the whole draft. It kept the
  old text and was answered as replaced.
- `benethos-mailbox-service`: a draft or a send of the outbox to an
  address with a local part beyond ASCII goes out with the subject and
  the names it was written with. They went out in encoded words of an
  unknown charset, to every recipient. A direct send was right.
- `benethos-mailbox-service`: an attachment without a file name is listed
  when the sender marked it as an attachment, with `filename` null, and
  counts for `has_attachments`. It was in no list and had no id. A text
  marked so is an attachment and no longer joined to the body.
- `benethos-mailbox-service`: the attachments a draft keeps count toward
  its 25 MiB, so a draft no longer grows beyond them over several saves.
  A send or a draft that is larger than 40 MiB as a whole answers `400`:
  such a draft was stored and could then be neither opened nor sent. The
  attachments of an original that is forwarded come on top of the 25 MiB
  and count toward the 40.
- `benethos-mailbox-service`: a draft replaced or deleted while it is
  being sent answers `409`. On IMAP the new version was stored, answered
  as saved and then deleted by the send.
- `benethos-mailbox-service`: a mail server that sends its answer drop by
  drop no longer holds an account, the sync of every account after it or
  a stop of the service. A step towards an IMAP, POP3 or SMTP server ends
  after 300 seconds in all, a send after 900 and a probe after 10. A
  POP3 connection that drops during the login no longer counts as a
  rejected password.
- `benethos-mailbox-service`: an account moved to another mail server
  sends its new password to the new server alone. An operation under way
  on the settings before could log in with it at the old server, and the
  account was told to need a new sign-in. Such an operation now ends with
  `502 provider_unavailable`, asked again it goes by the new settings.
- `benethos-mailbox-agents`: the help of `--env-file` names every place
  the settings file is looked for: `MAILBOX_AGENTS_ENV_FILE`, the
  repository's layout and the config folder of the operating system. It
  named the second alone.
- REST API and UI: a request of a signed-in caller with a NUL character
  (`%00`) in its path or query answers `400 bad_request`, whatever the
  storage. On SQLite it answered `404` or an empty list, on PostgreSQL
  mostly `500 storage_error`.
- The audit keeps a record also when what a caller typed holds a NUL
  character, on PostgreSQL as on SQLite. Every control character in a
  record stands as its escape, as in the log: an address `a` NUL `b` as
  `a\x00b`. Schema 35 writes the NUL of a record a database in SQLite
  holds already in the same way, so the file can move to PostgreSQL. It
  changes no column and touches no other record.
- REST API and UI on PostgreSQL: an id with a NUL character in a body or
  a form answers that there is no such record, as on SQLite: `account_id`
  of `POST /v1/oauth/{provider}/device`, the messages of a batch, of
  `messages/summaries`, of a reply and of attachments taken from another
  mail, and in the UI the account of a sign-in, the role to load, the
  tokens to revoke and the messages ticked.
- REST API: `POST /v1/accounts` and `PATCH /v1/accounts/{account_id}`
  answer `400` to a credential whose name holds a NUL character or has
  more than 64 characters. PostgreSQL answered `500 storage_error` to a
  name of some thousand.
- On PostgreSQL a webhook that names an account with a NUL character no
  longer ends each round of the deliveries, which left the webhooks
  after it without a post.
- REST API: `GET /v1/users/{user_id}/connections` and `DELETE
  /v1/users/{user_id}/connections/{app_id}` answer `403` to a caller
  without the right also while the service names no authorization
  server, where they answered `404`. With the right it stays `404`.
- `benethos-mailbox-agents`: after an expired feed, a mail that cannot be
  read no longer holds its account up for good while another account
  receives mail. The command `backfill` leaves such a mail, says at its
  end how many it left, and answers exit code 1, where it ended at the
  same mail each time.
- `benethos-mailbox-agents`: one target of a hand-over that does not
  answer no longer slows the hand-overs to the others down.
- `benethos-mailbox-agents`: a mail of a POP3 account whose server is
  down waits as any other and no longer ends `failed`. An account whose
  stored sign-in is missing or cannot be read holds up its own mail alone.
- `benethos-mailbox-agents`: a page of the cockpit and `status` no longer
  wait for minutes at the limit of the token, and one account that does
  not answer no longer takes the subjects of every other account from a
  page.
- `benethos-mailbox-agents`: the cockpit names what a loop waits for and
  since when, such as an account that does not answer, on the overview
  among what needs the owner, with the agents and on the page of the
  agent.
- `benethos-mailbox-agents`: a hand-over takes the first 20 attachments of
  a mail along and says how many it has.
- The production folders: a first run of `setup.sh` cut off half way is
  taken up by the next. A key or a password the service could not read is
  not kept, and the run says how to make the administrator when an
  earlier one stopped before it. A second run with a certificate of your
  own goes through.
- The production folder with connected apps: it says that its MCP server
  fetches no file to attach from a URL of another host, as its networks
  have no way out, and shows the network to add for that.
  `MAILBOX_MCP_RIGHTS_SECONDS` is a setting of its `.env`.
- The demo with the connector: Hydra refuses an app whose registration
  names an address of a private range, such as in `jwks_uri`, and asks
  no such address itself.
- The demo with the connector: images whose MCP server has no program
  `oauth` are refused before anything is removed or started.
- The security test takes its limits off again: it imports them into the
  service's database and reads them back before it scans.
- `benethos-mailbox-agents`: an account that does not answer, or that
  the agent's user is not granted for the moment, holds up its own mail
  alone. The other accounts go on, its messages wait with no attempt
  counted, `status` and the log line `worker.account_away` name it.
- `benethos-mailbox-agents`: a mail the gateway never answers, such as one
  that runs into its timeout each time, counts an attempt once the
  gateway answered for another, and ends as `failed`. It stopped every
  other mail before.
- `benethos-mailbox-agents`: the limit of the service on requests
  (`429 rate_limited`) is waited out within a pass, and a pass that ends
  early is gone on with. More updates than the limit lets through at once
  kept the cursor from moving.
- `benethos-mailbox-agents`: mail that waits for the gateway holds up
  neither the mail behind it nor the tick, however much of it waits, and
  one message the service cannot read stops no tick and no backfill.
- `benethos-mailbox-agents`: a worker told to stop ends its pass after
  the message it is at, and its container in
  `containers/production/mailbox-agents` has 130 seconds for it. A long
  backfill writes its progress, so `health` sees it work. `status` says
  what the loop waits for, whatever it is.
- `benethos-mailbox-agents`: an agent that starts in `suggest` or `full`
  with another prompt version or model than at its last start writes the
  warning `process.decides_anew`. Its stage stays as set.
- `benethos-mailbox-agents`: a reply whose sender's clock is slow closes
  the item of `awaiting_reply`: the time the mail server took it counts,
  not its Date header.
- `benethos-mailbox-agents`: an answer of the model that holds a NUL is
  refused, as PostgreSQL reads no value out of a JSON with one.
- `benethos-mailbox-agents`: a peer that asks over A2A is told
  `unavailable` for every error the agent does not name, such as a key
  the gateway refuses. The text of the error is in neither the answer nor
  the log, and a stored decision of an earlier shape is made anew. A span
  names an error by its class and code alone.
- `benethos-mailbox-agents`: a settings file that is not UTF-8 is named
  as such, in place of a traceback.
- `benethos-mailbox-agents`: a sign-in at the cockpit that failed is shown
  as an error.
- `benethos-mailbox-agents`: a page of the cockpit whose client another
  page dropped, for a refused token, gets its answer.
- `benethos-mailbox-service`: a mail nobody can decode no longer makes
  its folder unreadable. A subject, a name, a file name or a body in a
  charset that is none, or in a broken encoded word, ended every list
  that showed the mail in `500`. It now reads as it was written. A raw
  byte in a `Message-ID` no longer stops the sync of a POP3 account.
- `benethos-mailbox-service`: a mail nested in mails is opened 20 levels
  deep. The one below is listed as an attachment, and what it holds is
  not. Such a mail could take many times its size in memory.
- `benethos-mailbox-service`: a forward as an attachment of a mail that
  cannot be written in 7 bits sends it as the file `forwarded.eml` in
  place of `500`. An attachment of type `message/rfc822` goes out as a
  mail, any other of a type that holds parts, such as
  `message/delivery-status` or `multipart/mixed`, as
  `application/octet-stream`: they ended in `500` or arrived nowhere.
- `benethos-mailbox-service`: a reply to a mail whose sender has a name
  of more than 200 characters is sent, with the name cut. One to an
  address no mail can be sent to answers `400` and asks for the
  recipients, in place of `500`.
- `benethos-mailbox-service`: a recipient on an internationalised domain
  no longer stands in `Bcc` as well, with Gmail and Microsoft.
- `benethos-mailbox-service`: an address the mail server would be told
  otherwise than it was checked, such as `boss(x)@example.org`, is
  refused before anything is sent.
- `benethos-mailbox-service`: the autodiscovery keeps what the other
  sources found when one answers with an unknown encoding, an odd port
  or a redirect to no address. It ended in `500`.
- `benethos-mailbox-service`: a send through Microsoft whose answer is
  lost no longer deletes the copy in Sent Items and goes out a second
  time. With Gmail, Microsoft and JMAP a `500`, `502` or `504` to a send
  is an outcome that cannot be told: the outbox looks into the sent
  folder before it tries again. With JMAP and no sent folder such a send
  ends `unknown`.
- **Breaking:** `benethos-mailbox-service`: a temporary refusal of the
  mail server, such as a greylisting, no longer ends a send of the outbox
  as `failed` at its first attempt. A direct send answers it with `502
  provider_unavailable` in place of `400`.
- `benethos-mailbox-service`: the same draft sent twice at once goes out
  once, the second send answers `409`. A draft changed after its job
  sent it is no longer stored in the sent folder as what went out.
- `benethos-mailbox-service`: an `Idempotency-Key` whose direct send
  failed is free for a send through the outbox, as documented.
- `benethos-mailbox-service`: a change of flags and folder with
  Microsoft that fails half way says that the flags are changed. A pause
  Gmail or Microsoft asked for is kept when a request under way fails.
- `benethos-mailbox-service`: a mail another client moves while the
  service reads the folders is told as changed and no longer as deleted.
  With IMAP it keeps its id.
- `benethos-mailbox-service`: with Microsoft new mail is told as created
  also when it came within the second of the last pass or the clocks
  differ. It was told as changed, so a webhook for new mail never heard
  of it.
- `benethos-mailbox-service`: a list across accounts skips no mail when
  the ones shown are archived before the next page is asked for, and
  repeats none when mail arrives. An account whose folders cannot be read
  for a moment joins again on a later page.
- `benethos-mailbox-service`: requests that wait for a busy IMAP or POP3
  account no longer stop every other account. A long HTML mail is read
  beside the other requests.
- `benethos-mailbox-service`: the timeout of a webhook post counts for
  the whole post. A receiver that sent its answer drop by drop held up
  the webhooks of every user. A request to a JMAP server ends after five
  minutes.
- `benethos-mailbox-service`: with IMAP the cursor of a list is refused
  for another search, as with every other provider, and an answer the
  server sends unasked no longer reaches a mail nobody named. Two changes
  of one account at once lose none of them.
- `benethos-mailbox-service`: the autodiscovery hands a login name a
  server names for one address to nobody who asks for another.
- `benethos-mailbox-agents`: after `storage move` to PostgreSQL an
  agent could not record a step, an action or an example until as many
  attempts had failed as the state held rows. A moved state now counts
  on after its rows, and the update sets a state moved before right
  (schema 11).
- `benethos-mailbox-service`: the mail form and the form of a draft
  close a chosen file also when they refuse the form before reading
  it, such as a send with a time in Send at. Its temporary file stayed
  open until the request was collected.
- `benethos-mailbox-service`: a form confirmed with a passkey is sent
  with the button that sent it, so the Save of the page Settings saves
  with a passkey as the second step and no longer shows its dialog
  again with an empty password. A passkey picked under Try another way
  sends with the dialog's own button.
- `benethos-mailbox-service`: Delete for good in the head of a message
  stands as high as Newer, Older and Reply beside it.
- `benethos-mailbox-service`: in the form of a webhook, Every account
  takes the ticks of single accounts away and a tick chooses Only
  these, so the form no longer sends both and is refused.
- `benethos-mailbox-service`: on a phone the shadow beside the actions
  of a row, which says that a table goes on, shows in Chromium too.
- `benethos-mailbox-service`: under 860 px the cell of a row's actions,
  which stays at the right edge, takes the tint of the table's head and
  of a row under the pointer instead of staying white.
- `benethos-mailbox-service`: under 860 px and on a touch screen a link
  that looks like a small button, such as Reply to all, Forward and
  Download original in the head of a mail, holds its icon and word in
  the middle of its 40 px instead of 4 px above the buttons beside it.
- `benethos-mailbox-service`: under 860 px and on a touch screen the
  fields, choices and buttons of the normal size are 40 px high, as the
  small ones are there, instead of standing 1.5 px lower beside them,
  and an empty list is as high as a field instead of 2 px higher.
- `benethos-mailbox-service`: a tick box keeps its size beside words
  that wrap, such as the rights of a grant and the events of a webhook
  in a narrow window, instead of being squeezed down to 8 px wide.
- `benethos-mailbox-service`: in a narrow window the button at the end
  of a row of the Audit says This record instead of Everything about
  this record, which stays its tooltip, so the actions that stay at
  the right edge no longer cover the column Outcome.
- `benethos-mailbox-service`: after a form refused for a missing right
  or a record out of reach, the notice is a sentence as on the error
  page, "You may not do this. It needs the right to delete user." or
  "This account does not exist, or no longer.", instead of the
  service's "missing right: delete_user." or "Account <id> not found.".
  A batch of users names each one it refused that way, and a sentence
  names no id: a right missing on an account reads "on this account".
- `benethos-mailbox-service`: an icon button that removes or ends
  something, such as the bin of a row and Delete for good in the head
  of a mail, is red at rest, not only when pointed at, so on a touch
  screen it is red too. The other icon buttons stay quiet.
- `benethos-mailbox-common`: the text of an HTML mail is made in a time
  that grows with its length alone. A mail of 60 KB with elements
  nested deep, or long HTML without `</p>`, held the service, the MCP
  server and the agents for seconds each time it was read.
- `benethos-mailbox-common`: text a mail hides with `!important`, with a
  CSS comment in its style, `opacity:0%`, no width, a second `style`
  attribute or a self-closing tag no longer reaches the mail page, a
  model or an agent as visible text. Nor does text behind an escape in
  the style, a later declaration no browser can read, a zero size in any
  unit, a `</form>` in the wrong place, or in an element no mail program
  shows, such as `<noframes>` or `<datalist>`.
- `benethos-mailbox-common`: an HTML mail whose layout sets `font-size:0`
  and whose text a size of its own no longer reads as empty. Many
  newsletters are built so. The same holds for `visibility`, the colour
  and the indent, which an element inside may set anew.
- `benethos-mailbox-common`: the cells of a table row and a term and its
  description stand apart in the text of an HTML mail. `2`, `19` and
  `4.50` in three cells read as `2194.50`.
- `benethos-mailbox-common`: an HTML mail that leaves out `</head>` no
  longer reads as empty, nor does what follows a hidden paragraph, item
  or cell without its end tag. The text of `<noscript>` is shown, as in
  a mail program.
- `benethos-mailbox-common`: the text of an HTML mail reads tags closed
  in the wrong order as a browser does. An element that hides its text
  hides it until a browser would close it, and what follows it is shown,
  also after a hidden link, table head, caption or term never closed.
- `benethos-mailbox-common`: the text of an HTML mail names where a link
  leads also for `HTTPS://`, `https:/host`, `https:\\host`, an address
  with a blank before it, one without its scheme, a link never closed and
  a second `href`.
- `benethos-mailbox-mcp`: a mail whose subject is a `<` and thousands of
  blanks no longer holds the server for seconds. A subject, a name and
  a file name a sender wrote are cut to 1,000 characters.
- `benethos-mailbox-mcp`: a long page of a PDF comes with no side over
  8,000 pixels, which a client could not keep in its conversation. A
  page that cannot be read is named, and the pages before it still
  come. Calls given up on a PDF that takes long leave no thread behind,
  nor does one the client cancels.
- `benethos-mailbox-mcp`: a text file in a charset such as UTF-7 no
  longer ends the server over stdio. A character that cannot be written
  is replaced.
- `benethos-mailbox-mcp`: a mail cannot close the marker around it with
  a character nobody sees, a wide letter or another hyphen in the tag.
- `benethos-mailbox-mcp`: a catalogue over HTTP no longer warns that a
  bearer token is missing. A server on port 80 of this computer takes its
  clients, which leave the port out. A grant that allows no recipient
  reads "to nobody".
- `benethos-mailbox-mcp`: `data` of an attachment that is no base64 but
  the text itself, a URL with a control character and a path the system
  refuses are answered with the reason instead of a bare failure.
- `benethos-mailbox-mcp`: an address to fetch a file from, and a URL held
  to it, name no port 0, no segment such as `..;` and no byte that is no
  UTF-8, which another server could read as another path. The service
  refuses such an address when it is set.
- `benethos-mailbox-mcp`: with `passthrough` and `oauth` the cap on files
  fetched at once counts per user, not per token, and a user keeps 50
  MCP sessions open at most. One more is answered `429`. An id nobody
  opened takes none of the places.
- `benethos-mailbox-mcp`: with `passthrough` and `oauth` a caller at work
  keeps its session where `MAILBOX_MCP_RIGHTS_SECONDS` is over an hour,
  and is not forgotten while its rights are asked for.
- `benethos-mailbox-mcp`: `server_status` no longer calls a token valid
  the service just refused, and a refused token is logged as a warning
  in every program.
- `benethos-mailbox-mcp`: `oauth` says in its log that the service is too
  old for it also when only an API token came.
- `benethos-mailbox-mcp`: `oauth` takes a public address with letters
  beyond ASCII and names it in punycode, where it answered `500`
  instead of `401`. The service and the MCP server compare the address
  of a connected app by one rule: a written default port and a name
  such as `straße.example` no longer end a sign-in in `401`.
- `benethos-mailbox-mcp`: a catalogue stops for no setting it does not
  heed, such as a token file or a folder that is not in its sandbox.
- `benethos-mailbox-mcp`: a path without a `/`, an origin that cannot be
  read and a settings file that is not UTF-8 end the start with a
  sentence instead of a traceback. The help of `--allowed-hosts` names
  hosts as clients send them, without the port of https.
- `benethos-mailbox-client`: a call that writes or sends waits 120
  seconds for its answer instead of 30, and one not answered in time says
  that it may have been done and to repeat a send with the same
  arguments, not to try a narrower request, which made a second mail of
  it. The same is said where the connection breaks after the request went
  out, a gateway answers `502` or `504`, or the answer cannot be read.
  `may_be_done` of every `MailboxError` tells, and the model of the MCP
  server reads the same.
- `benethos-mailbox-mcp`, `benethos-mailbox-agents`: a long HTML mail or
  file is read beside the event loop, as the service does, with
  `mail.beside.beside_the_loop` of `benethos-mailbox-common`. One of
  some megabytes held up every other caller for seconds.
- `benethos-mailbox-common`: a secret is masked in the log however a URL
  encodes it, also where only some of its characters are, or with small
  letters in its digits.
- `benethos-mailbox-client`: `get_message_summaries` and
  `discover_account` read, so they wait 30 seconds, and nobody is told
  that they may have been done.
- `benethos-mailbox-client`: an answer of JSON nested deeper than the
  parser reads is an `ApiError` (`unexpected_response`) and no
  `RecursionError`.
- `benethos-mailbox-client`: a redirect of a gateway in front of the
  service is an `ApiError`, no longer the content of an attachment, a
  raw message or the metrics.
- `benethos-mailbox-client`, `benethos-mailbox-mcp`: a token pasted with
  a blank or a line break around it works, where it read as "not
  reachable". One with a character no token has is named as that.
- `benethos-mailbox-client`: `Retry-After` is read from the answer of a
  gateway too, a wait or a validation error no service writes is no
  error inside the client, and `request()` keeps a query written into
  its path.
- `benethos-mailbox-client`: the address of the service takes no query
  and no fragment, which error texts repeated, and `max_bytes` below 0 is
  refused.
- `benethos-mailbox-common`: in the log of the service, the MCP server
  and the agents a line break or a command of a terminal in the words of
  a server or a mail is written as its escape, so no such text reads as
  a line of the log. A traceback stands under its line, each of its lines
  indented by two blanks: whoever reads the plain log by a pattern finds
  `Traceback` after those. The JSON lines are as before.
- `benethos-mailbox-common`: the extra `settings` needs pydantic-settings
  2.11. With 2.10 a line of a settings file without the program's prefix,
  such as `PATH=...`, set the setting of that name.
- `benethos-mailbox-common`: a secret is masked in the log also as a URL,
  JSON or Python writes it, and the newest 2,048 are held instead of 256,
  so those of an installation with many accounts stay masked.
- `benethos-mailbox-service`: the filter by day of Sends and Activity
  takes a day whose midnight the time zone skips, such as 2026-09-06 in
  America/Santiago.
- `benethos-mailbox-common`: the address of a database that cannot be
  read is refused without repeating it, which could show its password.
- `benethos-mailbox-service`: a stored setting this version cannot read
  stops the start of the service, and no command any more. The way out
  it names, `settings unset NAME`, ended with the same error, and so did
  every other command. `settings list` marks such a setting.
- `benethos-mailbox-service`: a backup that holds the client secret of
  Microsoft or Google is restored on another machine with
  `--recovery-key`. The database was put in place and no key was stored.
- `benethos-mailbox-service`: a text that is no tenant is refused for
  the app of Microsoft. It was saved, and from the next request on
  neither Microsoft nor Gmail accounts worked.
- `benethos-mailbox-service`: a kind of account that is none in
  `MAILBOX_SERVICE_PROVIDERS` is refused before the first start stores
  it. The service did not start again, also once the variable was right.
- `benethos-mailbox-service`: `settings import` holds what it takes to
  the checks together with the values that stay. It could store two that
  contradict each other, and the next start refused them. After
  `settings use-file` it names a stored app of a provider that differs,
  in place of replacing it and its secret without a word.
- `benethos-mailbox-service`: two changes of the settings at the same
  moment, on the page and on the host, no longer store values that
  contradict each other. The second is refused and asks to try again. On
  PostgreSQL a running service no longer misses one of them.
- `benethos-mailbox-service`: the level of the log set on the page or
  with `settings set` applies after a restart as well.
- `benethos-mailbox-service`: a watcher of an account that pushes takes
  a changed setting at its next sync. It kept those of the moment it
  started, for as long as it ran.
- `benethos-mailbox-service`: `settings use-file` prints
  `MAILBOX_SERVICE_PROVIDERS=[]` where every kind can be connected. The
  line without a value stopped the next start.
- `benethos-mailbox-service`: a list of a setting that names an entry
  twice is refused by `settings set` as on the page, and a whole number
  written as `1e3` on the page as by `settings set`.
- `benethos-mailbox-service`: a change of a setting with a command is
  no longer reported as failed because another stored setting cannot be
  read.
- `benethos-mailbox-service`: a settings file that is no UTF-8, and a
  list in it that is no JSON, end a command with a sentence in place of
  a traceback.
- `benethos-mailbox-service`: a start beside a running service on the
  same database takes no settings from its configuration into it.
- `benethos-mailbox-service`: `restore` with
  `MAILBOX_SERVICE_STORAGE=memory` is refused, as `backup` is. It wrote
  a file the service never read.
- `benethos-mailbox-service`: a save of one's own addresses to attach
  from no longer undoes what an administrator changes in the same
  moment. A user disabled, or without a right, during the second the
  password is checked had both back, a deleted one existed again.
- `benethos-mailbox-service`: a one-time password an administrator sets
  while the user changes the old one stays, and has to be changed. A
  sign-in with a password that is changed in the same moment gets no
  session. A user deleted or made an API user while a password is set for
  it gets none.
- `benethos-mailbox-service`: a sign-in that waits for its code ends when
  the password is changed.
- `benethos-mailbox-service`: the editor of rights no longer turns a
  grant that sends to nobody into one that sends to anyone when the page
  is saved.
- `benethos-mailbox-service`: a grant loaded from a role that sends by a
  single right, `send_message` or `send_draft`, has to name its
  recipients as one with the group `send` does.
- `benethos-mailbox-service`: a stored grant that breaks a rule of a later
  version no longer makes every call of every user answer `500`.
- `benethos-mailbox-service`: a batch on the page Users asks for the
  right before it looks at a user, takes 100 users at most and records
  no id that is no user. Anyone signed in could fill the audit with a
  thousand records of their own text per request. A record of the audit
  and a line kept for the log page hold the start and the end of a long
  text.
- `benethos-mailbox-service`: a batch on the page Users says how many of
  the ticked users are gone, in place of their ids.
- `benethos-mailbox-service`: a refusal of a form in the UI is always
  seen. One whose dialog is gone from the page, since someone else did
  the step meanwhile, was shown nowhere. After Cancel in the dialog of
  the addresses Save sent nothing, and with a passkey Save on Settings
  asked for it, or did nothing. Change password with a wrong password
  opened its dialog over two empty fields, and the right one then sent
  nothing: the page now starts at the new password.
- `benethos-mailbox-service`: an error in the UI stands at its field on
  New user, New role, New token, a webhook, the mail form, New keyword,
  the password set for a user, the addresses and the lists of Settings.
  A user's name that holds the word "description" was marked at the
  description. A screen reader reads the error where the field has a
  hint as well.
- `benethos-mailbox-service`: what was typed for a provider's app, a
  keyword, an address to look up and a time zone is still there after a
  refusal.
- `benethos-mailbox-service`: the page asked for is kept through a wrong
  password and too many wrong codes at the sign-in.
- `benethos-mailbox-service`: a link to the way back from a provider no
  longer writes its own words into a page, and is `404` for a provider
  that does not exist.
- `benethos-mailbox-service`: a file sent under the name of a text field
  in the UI counts as nothing typed.
- `benethos-mailbox-service`: a draft whose send is refused keeps the tick
  that removes a file. It was gone, and the file the person had taken out
  went along with the next send. A send refused after the draft was saved
  shows the draft as it is now, so a file chosen once is not asked for and
  kept a second time.
- `benethos-mailbox-service`: after a refused folder form the folders, the
  search and the pager of the page lead to the mail again, no longer to a
  page that does not exist.
- `benethos-mailbox-service`: the batch bar of a mail list says what it
  could not do in the page's words, without ids, and names no success
  where there was none. One message is "1 message".
- `benethos-mailbox-service`, `benethos-mailbox-agents`: a subject or a
  name of one long word no longer widens a page.
- `benethos-mailbox-service`: a part of a page that asks for its state by
  itself stays as it is when the answer is an error, and asks again. The
  page of the error took its place for good.
- `benethos-mailbox-service`: back on a page whose fields the browser
  fills again, Settings counts and saves the changes, the bar of ticked
  rows counts the ticks, and New user shows the box of the one-time
  password.
- `benethos-mailbox-service`: Apply above a mail list waits for the folder
  when "move to …" is chosen with the keyboard or the mouse, and is free
  again for another action.
- `benethos-mailbox-service`: an editor asks before it is left when an
  entry was taken out of a list of a grant.
- `benethos-mailbox-service`: a double click on a button of the UI sends
  its form once. It made two tokens, one of them never shown.
- `benethos-mailbox-service`: saving a user or a role in the UI keeps the
  end of a grant nobody touched to the second. It lost its seconds, and an
  end in the hour a zone passes twice came back an hour earlier.
- `benethos-mailbox-service`: a grant that holds limits alone, without an
  account and a right, is refused in the UI. It was dropped, and the page
  said that the user was saved.
- `benethos-mailbox-service`: the UI links to a role, a user, a webhook, an
  account and its mail only where the reader may open it, and in the audit
  to a user only while it exists.
- `benethos-mailbox-service`: the page Settings no longer says that 0 days
  keep every change of the change feed, which it refuses. The page Outbox
  names the hours a send is tried as they are set, not always 48.
- `benethos-mailbox-service`: a sign-in with a code that fails leaves the
  address in the field of the connect page.
- `benethos-mailbox-service`: small words of the UI: an empty Outbox and
  empty Sends say where an entry comes from, the search field names its
  key `/`, the eye of a password says "Hide" while it shows, and the time
  zone is as wide as the other fields of its page.
- `benethos-mailbox-service`: a file of the UI asked for by a name of
  thousands of characters is `404` on Windows, no longer `500` with a
  traceback in the log.
- `benethos-mailbox-agents`: after an expired place in the change feed an
  account that does not answer, or is not granted for the moment, holds up
  the backfill of its own mail alone. It kept the agent at the expired
  place, and no account's mail was taken up until it was back.
- `benethos-mailbox-common`, and with it the MCP server and the agents: a
  hidden entry of a list leaves no empty bullet in the text of an HTML
  mail.
- `benethos-mailbox-service`: a command on the host removes no record of
  the audit while the stored `audit_days` cannot be read. It purged by
  the default, also the command that mends the setting.
- `benethos-mailbox-service`: of an app of a provider with one stored
  setting that cannot be read, a change of a part is refused, on the
  host and on the page. It replaced the stored client id and secret. The
  message names `settings app` as the way out.
- `benethos-mailbox-service`: `settings use-file` names a stored setting
  it cannot read. It said that every value stays.
- `benethos-mailbox-service`: with `MAILBOX_SERVICE_STORAGE=postgres` the
  file of the database password is read at the start alone. While it was
  empty for a moment, every change of a setting was refused and the log
  named every setting as unreadable.
- `benethos-mailbox-service`: a right taken from an administrator while
  their password is checked counts: the recovery key is not shown and no
  setting changes.
- `benethos-mailbox-service`: new recovery codes are not made for a user
  whose second factor was removed while the password was checked. Several
  own devices or passkeys are removed together or not at all.
- `benethos-mailbox-service`: the API document says which nine operations
  answer `403` to a caller that came through a connected app.
- `benethos-mailbox-service`: on PostgreSQL a mail whose `Message-ID` has
  thousands of characters or a NUL no longer stops the list of its folder
  and the sync of its account. The index keeps a digest of such an id, and
  an answer to the mail still joins its thread. Schema 34 puts the digest
  in the place of such an id a database holds already, so a mail kept
  before the update is still found by it and a file in SQLite can move to
  PostgreSQL. It changes no column and touches no other row.
- `benethos-mailbox-service`: a restore of a backup of an older schema
  leaves no `mailbox.db.restoring.lock` beside the database.
- `benethos-mailbox-service`: a mail whose charset is named with a NUL
  opens, and can be answered and forwarded. It answered `500`.
- `benethos-mailbox-service`: a mail with mails nested a hundred deep is
  read in the time of a flat one of its size, 0.1 seconds in place of 18
  for 5 MB. Each mail inside has its size and its bytes at any depth. One
  that cannot be read answers `400`, it was an empty file. On Gmail,
  Microsoft, JMAP and POP3 a long mail is read beside the other requests,
  which waited for it.
- `benethos-mailbox-service`: a header that mixes text beyond ASCII with
  encoded words is read whole.
- `benethos-mailbox-service`: a mail that is new since the last pass is
  told as `message.created` also when it was labelled, moved or changed
  before the pass read it, on Gmail and Microsoft. It was told as
  `message.updated` alone, so a webhook or an agent never heard of it.
- `benethos-mailbox-service`: a draft that waits in the outbox and is sent
  by hand is not sent a second time when the answer of the server was
  lost: its job looks into the sent folder first. The same holds when
  the send is cut off, or the job comes due meanwhile. Once the mail
  went out, the job ends as `cancelled` with the code `sent_directly`,
  also when the draft stays, as on a mail server without UIDPLUS.
- `benethos-mailbox-service`: a draft with an empty `Message-ID` of
  another mail client is sent. One that cannot be written anew answers
  `400`, and a queued one changed into such a draft is cancelled. On
  Microsoft a large draft with a text in 8 bits goes out as it was
  written.
- `benethos-mailbox-service`: on a JMAP account without a drafts folder a
  mail stored and not submitted is no longer taken for one that was sent.
- `benethos-mailbox-service`: a send whose answer nobody can read ends as
  unknown and not as failed. A server that did not answer a step before
  the send leaves the send failed, and its `Idempotency-Key` free.
- `benethos-mailbox-service`: a copy for the sent folder that is still
  owed ends when its draft was deleted. It was tried for two days.
- `benethos-mailbox-service`: whoever chooses to stay when the browser asks
  before an editor is left can go on: the button pressed, such as Sign
  out or Delete, stayed locked until the page was opened again.
- `benethos-mailbox-service`: a dialog closed while the browser asks for a
  passkey takes the question back, and works when it is opened again.
- `benethos-mailbox-service`: a grant added in the editor reads an account
  whose address holds `__i__` as it is called.
- `benethos-mailbox-mcp`: a mail no text can be made of no longer fails
  `get_message` and the whole conversation in `get_thread`. Its headers
  are shown, a note says that the body is left out, and the other mails
  of the thread read as before. `get_attachment` answers the name of
  such an HTML file and points to `as_file`. The log has a warning with
  the ids and the kind of the failure, and no word of the mail.
- `benethos-mailbox-common`: `plaintext.from_html` and
  `plaintext.mail_text` raise `plaintext.UnreadableError`, a new name,
  for whatever goes wrong while they read a body.
- Logs and error texts: a secret is masked too where a writer encodes
  characters a URL needs not encode, such as `~` as `%7E`, and in JSON
  that escapes the slash. A provider that repeats a request in its
  error may write it so.
- `benethos-mailbox-service`: a log line in JSON writes control
  characters, line breaks beyond ASCII and the marks that turn a text
  around as JSON escapes, as the other lines write them as escapes. A
  text of a stranger no longer looks like two lines to a collector.
- The text of an HTML mail: a style is read in ASCII alone, as a
  browser reads it. `font-size` with digits of another script hid a text
  a person sees, or showed one a person does not see.
- `MAILBOX_SERVICE_DATABASE_URL` takes a server by its IPv6 address
  without a port, such as `postgresql://mailbox@[::1]/mailbox`. Port 0
  is refused. It was taken as 5432 without a word.
- A migration of the database that fails says so: from which schema to
  which it went, at which one the database is now, and what stopped it.
  It named the cause alone.
- `benethos-mailbox-client`: `send_message` refuses a message with
  `outbox` or `send_at` with a `ValueError` that names `queue_message`.
  It answered `Sent` for a mail that waits in the outbox.
- `benethos-mailbox-client`: a call that reads and whose connection
  broke says that the service ended it, and one that got no connection
  of the client says that all are in use. The first said to start a
  service that runs, the second to narrow the request.
- `benethos-mailbox-client`: a request too long for a URL and an
  idempotency key no header can carry are a `ValueError` before
  anything is sent, as every wrong argument is. The first was an error
  of the HTTP library, the second said that the service is not
  reachable.
- `benethos-mailbox-mcp`, program `passthrough`: a client that kept only the stream
  of its session open for an hour got `404` for its next call once
  another caller had come in. Its session goes on now.
- `benethos-mailbox-mcp`: `server_status` reads `available: no` while the
  authorization server of connected apps fails (`502 connect_error`),
  and leaves `token_valid` as it was. It said the service took the token
  and could work. Its description names the authorization server beside
  the database.
- `benethos-mailbox-mcp`: `get_message` and `get_thread` show at most 50 addresses of
  a header and 50 attachments of a mail, and a note counts the rest. A
  mail with thousands of recipients made an answer of any size, whatever
  `max_chars` said.
- `benethos-mailbox-mcp`: the answers of `get_attachment` for a type it does not
  read, for an image over 5 MiB, over 8000 pixels a side or not readable
  as one, and for a file over 10 MiB name the way on: `as_file` where the
  server hands over a file so large, else `share_attachment`.
- `benethos-mailbox-agents`: a mail whose HTML no text can be made of
  counts its attempts and ends as `failed`, and the mail behind it is read.
  Such a mail ended the worker, at every start anew.
- `benethos-mailbox-agents`: a page of the cockpit shows a mark of
  direction or a control character in the code a loop waits with as its
  escape, as in every other value of a state.
- `benethos-mailbox-agents`: `awaiting_reply` marks no mail as waiting
  while its reply is still among the mail to read, as after a pause of the
  worker with more than 50 new mails. The keyword went on and came off a
  pass later.
- `benethos-mailbox-agents`: a message whose actions were cut off half way
  by the end of the process, or by a database of the state that went away,
  gets the rest of them at the next start. Moved out of the inbox by the
  first, it was skipped without its keyword.
- `benethos-mailbox-agents`: a worker told to stop asks the model for no
  further mail with `MODEL_CALLS_AT_ONCE` above 1. It went through the
  rest of its 50 mails first and was killed in the middle of them.
- `benethos-mailbox-agents`: an agent that sends or hands attachments on
  in `full` goes on with its other accounts while one of `ACCOUNTS` is not
  granted to its user. It ended with exit code 2, at every start anew.
- `benethos-mailbox-agents`: `eval` names a gold file that is not UTF-8,
  and a folder of `--reports` it cannot write to, with exit code 2. It
  ended in a traceback.
- `benethos-mailbox-agents`: a page of the cockpit asked for with a
  position of brackets nested thousands deep is refused with `400`. It
  answered `500` and wrote an error to the log.
- `benethos-mailbox-agents`: `summarizing` with the unit `thread` no
  longer takes later mails for earlier ones, for a mail older than the 500
  newest the service lists of a thread.
- `benethos-mailbox-agents`: for `awaiting_reply` a mail that names no
  sender is no answer, in whatever order the mail of a thread is read.
- `benethos-mailbox-agents`: `backfill --days` and `BACKFILL_DAYS` take at
  most 36600 days. A date typed as a number of days ended in a traceback.
- `benethos-mailbox-agents`: a list of `categorization` with a dimension
  called `label` behind its first is refused at the start. The evidence of
  the one backed the other, so a keyword was set on a mail whose quote was
  not in it. Rename the dimension, a first one may keep the name.
- `benethos-mailbox-agents`: mail that arrives in an account while it is
  not granted to the agent's user is taken up once the grant is back, that
  of the last `BACKFILL_DAYS`. The feed names nothing of it, and the agent
  read on past it without a word. The state file goes to schema 12. The
  same holds where the right to read alone is taken away.
- `benethos-mailbox-agents`: the help of `--env-file` says that the layout
  of the working directory decides which settings file is read, not whether
  a file is there.
- `benethos-mailbox-agents`: `eval --agent categorization --recognizer
  invoice` files its report under the version of `categorization`, 4, no
  longer under 3.
- `benethos-mailbox-agents`: the sign-in and the error page of the cockpit
  have a main part and a heading of the first level, as the pages of the
  service, for a screen reader. They look the same.
- `benethos-mailbox-agents`: a line break in the subject, a name or a file
  name of a mail becomes a space where the mail is read. An encoded
  subject can hold breaks, and what followed one stood in the request to
  the model like a line of its own. No version of a prompt changes: a
  mail without such a break is asked about as before.
- `benethos-mailbox-service`: a subject, a name or a file name that the
  sender folded over two lines reads as one line. On IMAP and POP3
  accounts, and in a single message of a Gmail account, the subject held
  the line break. A name folded with a tab and text after an encoded word
  lost the space between two words. A line break the sender encoded stays
  in the value.
- `benethos-mailbox-mcp`: over HTTP the server believes the headers of a
  proxy on its own machine alone, whatever the variable
  `FORWARDED_ALLOW_IPS` says. That variable of the web server is named in
  no document and decided it before.
- `benethos-mailbox-mcp`: over HTTP the address of the server works with a
  slash at its end as well, such as `https://mcp.example.org/mcp/`. It was
  answered with a redirect, which behind a proxy on another machine led to
  `http://`. Any other path with a slash too many is a 404.

## [0.19.0] - 2026-12-20

### Added
- `benethos-mailbox-mcp`: `search_messages` names when a mail was
  received as `received`, and `get_message` and `get_thread` as a line
  `received:`, where that time falls on another day in UTC than the
  mail's Date header. The filters by day and the order go by it.
- `benethos-mailbox-mcp`: one server for several users over HTTP, with
  `MAILBOX_MCP_CALLERS=passthrough`. Each client sends an API token of
  the service as its bearer, the server calls the service with that
  token and offers each client the tools its own user may use. A
  request without a token the service takes gets `401`. The server
  keeps no token of its own, so it starts without
  `MAILBOX_SERVICE_TOKEN`, `MAILBOX_MCP_BEARER_TOKEN` and the files to
  attach from, and only over HTTP. `fixed`, the default, keeps the one
  token of today. `Host` and `Origin` are checked before a token is
  read, and many unknown tokens at once shut no client out that was
  let in before.
- `benethos-mailbox-mcp`: users who sign in through an app, with
  `MAILBOX_MCP_CALLERS=oauth`, `MAILBOX_MCP_PUBLIC_URL` and
  `MAILBOX_MCP_AUTHORIZATION_SERVER`. A client finds where to sign in
  from the `401` and the document under
  `/.well-known/oauth-protected-resource`, the person signs in to the
  service and allows the app, and the client sends the token it got.
  The server lets in only a token made for its own public address, as
  `/v1/me` names it, and a renewed token goes on in its session. It
  needs a service of this version with connected apps set up. In
  pass-through the token of a connected app gets `401`. This way is
  part of connected apps, which are experimental
  ([docs/EXPERIMENTAL.md](docs/EXPERIMENTAL.md)).
- `benethos-mailbox-service`: the settings of connected apps,
  `MAILBOX_SERVICE_CONNECT_*`, for an authorization server that signs a
  program in to a person's mailbox (Ory Hydra). Unset, the default,
  nothing changes. With `MAILBOX_SERVICE_CONNECT_SERVER` set, `serve`
  checks the others at start and refuses to start without the admin
  address, the resources or `MAILBOX_SERVICE_PUBLIC_URL`, with an admin
  address on plain HTTP to another host unless
  `MAILBOX_SERVICE_CONNECT_ALLOW_HTTP` allows it, on SQLite or in
  memory, and with an entry of `MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS`
  that is no bare host name or IPv4 address, such as a wildcard.
  Connected apps are experimental: they may change a lot or go away
  ([docs/EXPERIMENTAL.md](docs/EXPERIMENTAL.md)).
- `benethos-mailbox-service`: with connected apps set up, the REST API
  takes the token of a connected app as a bearer, its access token
  alone, never its refresh token. It carries the rights of its user
  while that user may sign in to the UI, with a password and a second
  factor. A refused token answers `401` as a wrong token does, also
  from an address locked out. Where the authorization server named its
  user and app, it is logged and audited as `auth.connection_refused`.
  The authorization server away answers `503` with `Retry-After`. The
  audit names such a caller `connect:<app>`. Such a token makes no API
  token, sets no password and removes no second factor or device of it,
  for any user: these answer `403`. API tokens work as before.
- `benethos-mailbox-service`: with connected apps set up, the UI signs
  an app in and asks the person: `/ui/connect/login` and
  `/ui/connect/consent` for the authorization server, the sign-in of the
  UI with its second factor where there is no session, then a consent
  page with the app's name, the hosts it goes back to and what it will
  be able to do. An app that goes back to a host not in
  `MAILBOX_SERVICE_CONNECT_REDIRECT_HOSTS` is refused. The audit keeps
  `connect.made`, `connect.denied`, `connect.app_refused` and
  `connect.user_refused`.
- `benethos-mailbox-service`: the connected apps of a user,
  `GET /v1/users/{user_id}/connections` and
  `DELETE /v1/users/{user_id}/connections/{app_id}`, and the section
  Connected apps on the tab Access of the user's page. A user sees and
  ends its own without a right, another user's with the new rights
  `list_connections` (in `users.read` and `users.manage`) and
  `end_connection` (in `users.manage`). An ended connection is refused
  at once, and the sends it left waiting in the outbox are cancelled,
  one in an attempt at that moment once the attempt did not send.
  Deleting a user ends its connections. The audit keeps
  `connect.ended` and `connect.gone_with_user`. Without an
  authorization server both routes answer `404`. Once a day the
  service removes the apps registered more than a day ago that no
  connection names, and the activity log says how many
  (`connect.apps_removed`).
- `benethos-mailbox-service`: `GET /v1/status` has
  `authorization_server`, whether the authorization server of
  connected apps answered, null without one. The card Service of the
  overview names it.
- `benethos-mailbox-client`: `list_connections` and `end_connection`
  on both clients, the record `ConnectedApp`, and
  `Status.authorization_server`.
- `benethos-mailbox-service`: `GET /v1/me` has `connection`, the
  connected app the caller came through: its id, its name and the
  addresses its token was made for, of those in
  `MAILBOX_SERVICE_CONNECT_RESOURCES`. Null for an API token.
- `benethos-mailbox-client`: `Me.connection`, the record
  `MeConnection`.
- `benethos-mailbox-service`: a connected app makes a link to an
  attachment with `share_attachment`, as an API token does. The link
  belongs to the user and the app. An ended connection ends its links
  with the `404` of every link. Where the authorization server cannot
  be reached, the link answers `503` with `Retry-After` and holds.
  Schema 29.
- A demo with the MCP server as a connector of an assistant, from a
  clone with Docker:
  `sh containers/demo/mailbox-service-with-mcp-connector/setup.sh`
  starts the service on PostgreSQL with Ory Hydra, the MCP server with
  `MAILBOX_MCP_CALLERS=oauth` and two mailboxes of invented mail,
  behind one door on `127.0.0.1:37443`. Hydra's admin API runs in a
  container of its own on a network with the service alone. A proxy
  that ends TLS forwards a public address to it, given as
  `MAILBOX_DEMO_PUBLIC_URL`. Only the MCP server, the sign-in of Hydra
  and the UI are behind it, the REST API is not. No mail leaves the
  demo. `down.sh` removes it.
- `benethos-mailbox-mcp`: `docs/mailbox-mcp/TOOL-SIZES.md` lists what
  each tool's definition costs a client in every session, in characters
  and in tokens by an estimate. `scripts/mailbox-mcp/sync_tool_sizes.py`
  writes the table and the total in the README.
- `benethos-mailbox-mcp`: the server names its icon in its server
  info, a PNG of 64 by 64 pixels inline as a `data:` URI. A client
  that shows icons can show it.
- `containers/production/mailbox-service-with-mcp-connector/`: Mailbox in
  operation with connected apps, in place of
  `containers/production/mailbox-service/`. The service on PostgreSQL,
  Ory Hydra with a PostgreSQL of its own, its public API and its admin
  API in two containers, the admin API on a network with the service
  alone, its janitor for
  `docker compose run`, Caddy, and the MCP server in the way `oauth` at
  `/mcp/connector`. An assistant is added by that address alone, and
  Caddy takes a request to Hydra of 64 KB at most.
  `setup.sh` makes the secrets, both roles and the first administrator.
  Its README backs up and restores the service and Hydra's database.
- `docs/mailbox-service/CONNECT.md`: connected apps in operation. What
  they need, switching them on with the folder above, adding an
  assistant, seeing and ending a connection, its lifetimes, Hydra's
  janitor, backup and update, the move of an installation from
  `containers/production/mailbox-service/`, and what to check when an
  assistant does not connect.

### Changed
- `benethos-mailbox-mcp`: the attachments of `create_draft`,
  `update_draft` and `send_message` name the limit over HTTP: 4 MiB a
  call, about 2.9 MiB of files by their content.
- `benethos-mailbox-service`, `benethos-mailbox-mcp` and
  `benethos-mailbox-agents` hold their dependencies in patch windows,
  `~=x.y.z` at the versions tested last. An install from PyPI takes a
  patch of a dependency by itself and a new minor with a release of
  these packages. An environment that holds another minor of one of
  them no longer resolves. The images run the locked versions as
  before. `benethos-mailbox-client` and `benethos-mailbox-common` keep
  their floors.
- `benethos-mailbox-mcp` requires mcp 2.4.0 or newer. The schemas of its
  tools no longer carry the titles the SDK generated, such as
  `list_accountsArguments` or `Account Id`. The titles of the answer
  types, such as `Page` or `Draft`, stay. A tool that answers with
  structured content gives its JSON text without indentation. The
  structured content is the same.
  `list_accounts` and `list_folders` answer an empty list with the
  text `[]`, where there was no text. An optional text argument takes
  its text as it came: `"null"` is that word and no longer nothing, and
  a text that reads as JSON is no longer refused. The message of a
  refused argument no longer repeats its value. Over HTTP the lists of
  `MAILBOX_MCP_ALLOWED_HOSTS` and `MAILBOX_MCP_ALLOWED_ORIGINS` no
  longer tell upper from lower case, `:*` stands for a port of digits
  alone, and a request with two `Host` or two `Origin` headers is
  refused.
- The images of the service, the MCP server and the agents install
  starlette 1.11.2 and python-multipart 0.0.37 from the lockfile.
  Since 1.11.1 starlette no longer matches a route to a path that ends
  in an encoded line break. The image of the service installs
  publicsuffixlist 1.1.2.20261220, the image of the agents
  protobuf 7.37.1.
- `benethos-mailbox-service`, `benethos-mailbox-mcp` and
  `benethos-mailbox-agents` need starlette 1.11.2 or newer, the first
  version without a known vulnerability. Of
  its two advisories, one concerns routes with several parameters in
  one segment, which neither has. The other concerns `StaticFiles` on
  Windows, which serves the pages of the service and of the agents'
  cockpit: there a path with a colon is now refused.
- The images of the service, the MCP server and the agents build on a
  rebuild of `python:3.15-slim` with the Debian security update of
  `passwd` and `login.defs` to 4.17.5.
- `benethos-mailbox-mcp`: `tools_offered` of `server_status` names
  every tool the client is offered, `server_status` among them, in the
  order they are listed. With a refused token it reads
  `server_status`, where it read `none`.
- `benethos-mailbox-agents` is beta.
- `benethos-mailbox-agents`: the cockpit is experimental: it may change
  a lot or go away ([docs/EXPERIMENTAL.md](docs/EXPERIMENTAL.md)).
- `containers/production/`: the READMEs of both folders say to close
  `service.env` to the other users of the host.

### Fixed
- `benethos-mailbox-service`: an attachment whose type is no
  `type/subtype` in ASCII, as a mail may name it, is listed and
  downloaded as `application/octet-stream`.
- `benethos-mailbox-mcp`: `get_attachment` and `share_attachment` give
  the file name on one line, as every other name of a mail.
- The demos and the security test: the invented mail arrives at the
  time it is dated, the oldest first. It arrived at the moment of the
  setup, so a search by day found every mail on that day, and the
  order was that of the list.
- `containers/production/mailbox-service/`: `setup.sh` writes the
  password of PostgreSQL's superuser for its owner alone. Other users of
  the host could read it. A file made before stays as it is, `chmod 600
  secrets/database_admin_password` closes it.
- `containers/production/mailbox-service/`: `setup.sh` runs again
  after a first run that stopped once it made the role `mailbox` and
  before it wrote the role's password. It takes the role and gives it
  a new password.
- `containers/production/mailbox-service/`: the restore of its README
  works on Linux. The backup was copied into the stopped container
  with `docker compose cp`, which leaves it to root there, and
  `restore`, which runs as the service's own user, could not read it.
  The README now passes the file in on stdin through that user, as
  the folder with connected apps does.
- The test authorization server (`containers/test-authorization-server/`)
  and the demo with the connector keep the previous refresh token good
  for 30 seconds after a renewal. A client that repeats a renewal whose
  answer it lost stays connected, where Hydra ended the connection
  before. Make them anew with their `setup.sh` to take it.
- `benethos-mailbox-mcp`: `server_status` with details names the
  service's version from the first call. Over stdio a first call could
  come before the server had asked, and named it `unknown`.
- `benethos-mailbox-mcp` takes a host from `MAILBOX_MCP_ALLOWED_ORIGINS`
  only where an origin is `http` or `https`. When no origin names a
  host and `MAILBOX_MCP_ALLOWED_HOSTS` is unset, the server does not
  start over HTTP and names that setting, where it refused every
  request before.
- `benethos-mailbox-service`: the files a page loads without a session,
  its stylesheets, scripts and images, count against a limit of their
  own per client address, four times the requests without a
  credential. A sign-in no longer runs into the limit per address
  through the files of its pages.
- `benethos-mailbox-agents`: a forward held in `full`, such as for its
  sender check, and asked again not held is drafted, sent once and
  marked. Within a day of the hold the worker ended at that message
  and started again. After a day the send was left out and logged as
  ended unknown.
- `benethos-mailbox-agents`: a hand-over held in `full` and asked again
  not held is its first attempt. The row of the hold counted as a call
  without an answer, an attempt and one of the hand-overs of the day.
- `benethos-mailbox-agents`: a decision of another agent stored in a
  shape this version does not read goes along a hand-over as missing,
  with the code `not_readable`. A decision of the agent's own in such a
  shape is decided anew. Either ended the worker before.
- `benethos-mailbox-agents`: the backfill after an expired feed state
  ends the pass when an account does not answer, and runs again in the
  next. It left that account's messages out and moved the cursor.

## [0.18.1] - 2026-12-18

### Changed
- The images of the service, the MCP server and the agents install
  platformdirs 4.16.0 from the lockfile. The images of the service
  and the agents install fastapi 0.168.3.
- The images build with uv 0.14.0.

## [0.18.0] - 2026-12-17

### Added
- `benethos-mailbox-service`: the audit of sends has the outcome
  `sending`, a direct send handed to the mail server whose answer is
  not yet in. It counts against a send limit, as `sent` and `unknown`
  do, and the page of the audit of sends in the UI shows it as
  `sending`.

### Changed
- The images of the service, the MCP server and the agents install
  uvicorn 0.58.0 from the lockfile. It prefers the zttp parser and the
  zuvloop event loop when they are installed, and no image carries them.
- The service image installs publicsuffixlist 1.1.2.20261216 from the
  lockfile.
- The images of the service, the MCP server and the agents install
  python-multipart 0.0.36 and opentelemetry-api 1.46.2 from the
  lockfile. python-multipart rejects a boundary with CR or LF and
  parses an escaped backslash in a header parameter correctly. The
  images of the service and the agents install fastapi 0.168.2, the
  agents image the OpenTelemetry SDK and exporter 1.46.2.
- The images build with uv 0.13.17.
- `benethos-mailbox-service`: a direct send is in the audit of sends
  as `sending`, with its Message-ID, before it goes to the mail
  server, and the same record then says how it ended. A send whose
  record cannot be written is not sent, and the request fails with
  `storage_error`, or `503 service_unavailable` while the database is
  away. A record of a direct send that failed or ended unknown keeps
  its Message-ID as well. A direct send cancelled while the server may
  take it ends `unknown` with the error `interrupted`. A fault of the
  service itself while it sends ends the record `unknown` with
  `internal_error`, as in the outbox, so a retry under its key does
  not send it again.
- `benethos-mailbox-service`: a service that starts alone on its
  database turns the direct sends a stopped service left `sending` into
  `unknown` with the error `interrupted`, and the log names how many
  at `WARNING` (`mailbox.interrupted`). Beside another service on
  the same database file they stay as they are.
- **Breaking:** `benethos-mailbox-service`: a direct send with an
  `Idempotency-Key` (`send_message`, `send_draft`) keeps the record of
  its send under the key, before the mail goes to the mail server. A
  retry with the same key that finds no stored result answers from
  that record and sends nothing: the send, when the record says
  `sent`, and `502 provider_unavailable`, when it says `sending` or
  `unknown`. Only a send that failed or was denied runs again. Before,
  a request whose outcome could not be told stored nothing, and a
  retry sent once more. To send it anyway, use a new key. The database
  moves to schema 28.

### Fixed
- `benethos-mailbox-mcp`: the descriptions of `send_message` and
  `send_draft` say what a repeat within 24 hours does: it answers the
  first result, or an error where that send may have gone out, and
  sends again only after a failure.
- The security test in `containers/pentest/mailbox-service/`: when the
  summary counts no operations of the service, it names why: no token
  of the administrator, the token refused with its status, or the
  service not answering.

## [0.17.2] - 2026-12-15

### Changed
- The images of the MCP server and the agents install sse-starlette
  4.0.1 from the lockfile. The agents image installs google-auth
  2.63.7 and google-api-core 2.46.2. The newer google-api-core
  rejects encoded, backslash and unmatched dot segments in path
  templates.
- The images of the service and the agents install prometheus-client
  0.27.0 from the lockfile.

## [0.17.1] - 2026-12-15

### Added
- A demo to try Mailbox on your own machine, from a clone with Docker:
  `sh containers/demo/mailbox-service/setup.sh` starts the service with a
  mail server of its own and two mailboxes of invented mail, a second
  user who reads one of them, and the MCP server as the profile `mcp`.
  The UI listens on `127.0.0.1:37080`, the MCP server on
  `127.0.0.1:37000`. No mail leaves the demo: its mail server refuses
  every recipient outside and sits on a network with no way out.
  `down.sh` removes it.

### Changed
- The accounts list of the configuration UI has a column Outbox: the
  sends of each account that wait, and those of the last day that
  failed or whose outcome is unknown. A count links to the account's
  outbox where you may open it.
- The card Service of the overview names, for a user with the right
  `metrics`, the webhooks of every user with those that fail, and how
  often the database went away since the service started.
- A request of the configuration UI with the header
  `X-Mailbox-Reload: 1`, which a part of a page sends when it reloads
  itself, does not count as use of the session. An open tab no longer
  keeps its session from ending after the idle time.
- The table of the accounts list and the card Service of the overview
  reload their state every 30 seconds, with the filter and the page
  they show. The rest of the page stays as it is. While the tab is
  hidden they do not ask, and they ask at once when it shows again.
- The images of the service and the agents install fastapi 0.168.1
  from the lockfile, all three images platformdirs 4.15.1, the service
  image publicsuffixlist 1.1.2.20261214 and the agents image
  google-auth 2.63.6.
- The images of the MCP server and the agents install sse-starlette
  4.0.0 from the lockfile. It changes only the close handler of an
  event stream, which neither the MCP SDK nor the A2A SDK sets.
- `benethos-mailbox-agents` requires a2a-sdk 1.4.1 or later. The extra
  `postgres` of the service, the agents and the common package requires
  psycopg 3.3.10 or later.

### Fixed
- The security test in `containers/pentest/mailbox-service/`: when
  `ids.py` cannot write what schemathesis reads, on a refused token or
  a service that does not answer, the instance no longer ends without
  a summary. schemathesis does not run there, `summary.txt` names each
  caller with the reason, and the instance fails.

### Security
- The agents image installs urllib3 2.8.1 from the lockfile. It fixes
  proxy headers sent on through a tunnel after a redirect
  (GHSA-rhw4-jf8v-p749), repeated data from a gzip stream of several
  members (GHSA-8qhf-47q9-4g2j), negative chunk sizes
  (GHSA-3964-798m-7ccq) and a loop in chunked Brotli streaming
  (GHSA-c576-wqhc-7pm8).

## [0.17.0] - 2026-12-14

### Added
- `benethos-mailbox-service`: `GET /v1/health` answers `ok` and the
  version of the service to any valid token. While the database is
  away it answers `503`, as `/health` does.
- `benethos-mailbox-client`: `get_health()` on both clients reads
  `/v1/health` into `ServiceHealth`.

### Changed
- **Breaking:** `benethos-mailbox-service`: the API documentation is
  the page `/ui/docs` of the configuration UI and needs a sign-in. The
  account menu links it, and `/docs` leads there. The OpenAPI document
  is at `/v1/openapi.json` for any valid token. `/openapi.json` is
  gone.
- **Breaking:** `benethos-mailbox-service`: `/health` answers `ok`
  alone, without the version. `GET /v1/health` names it to a caller
  with a token.
- **Breaking:** `benethos-mailbox-client`: `Health` has no `version`.
  `get_health()` returns it in `ServiceHealth`.
- `benethos-mailbox-service`: the foot of a page of the configuration
  UI names the version to whoever is signed in. A page without a
  session, such as an error page, names it no longer.
- `benethos-mailbox-mcp`: `server_status` takes the service's version
  from `/v1/health`, with its token. While the service refuses the
  token, `service_version` and `versions_match` are `unknown`.
- `benethos-mailbox-agents` take the service's version from
  `/v1/health`, with their token. A refused token there is the refusal
  of every other call, not a `ServiceVersionError`.
- The logo's claim reads "The mail client for AI agents and
  automations", on the sign-in page of the configuration UI as well.
- `benethos-mailbox-service`: **Connect an account** shows the way it
  found and one closed line, **Other ways to connect**, with the cards
  set up by hand, the provider's sign-in no source named and what the
  sources answered. Where a preset knows the domain, no other
  provider's sign-in is offered. Where nothing was found, the page is
  as before.
- The images of the service, the MCP server and the agents install
  uvicorn 0.57.0 from the lockfile.

### Fixed
- `benethos-mailbox-agents`: an actor such as `filing` or `forwarding`,
  asked by a peer over A2A, answers by its rules, `rule-<n>` or `none`.
  Before, it answered `limit_reached` for every message its worker had
  not decided yet, since it may make no model call.
- The security test in `containers/pentest/mailbox-service/`: when the
  service refuses the administrator's token, `ids.py` says so at once,
  with the status, instead of waiting 90 seconds and naming a service
  that does not answer.
- The security test in `containers/pentest/mailbox-service/`: the same
  for `rights.py`, when the service refuses small's token.
- The security test in `containers/pentest/mailbox-service/`: ZAP's
  API scan as the administrator runs on a fifth instance of its own,
  `admin-zap`. On `admin-ui` the scan of the UI revoked the token it
  used and removed the accounts first. Before it starts, `/v1/me` is
  asked with the token, and a scan that did not run stands in
  `summary.txt` with the status and fails the instance.

## [0.16.0] - 2026-12-13

### Added
- `benethos-mailbox-common`: the group `times`, time zones by their
  names and the forms a time is shown in a zone, with the extra
  `times`, which brings tzdata where the system has no zone data. A
  time the zone cannot write, at the ends of the calendar, is shown in
  UTC.
  `benethos-mailbox-agents` takes its zone data through it, in place of
  a tzdata of its own, and reads the cockpit's zone and shows its times
  through the group.
- `benethos-mailbox-common`: `times.typed` reads a time and a day a
  person typed in their zone, as the instant in UTC. A time the zone
  skips at a clock change is refused, one it passes twice is the first,
  and one UTC cannot write is no time.
- `benethos-mailbox-service`: the page Time zone of the configuration
  UI, from the account menu and from the zone's name in the foot of
  every page. Each person chooses the zone of their times there, or
  keeps the one of the browser.
- `benethos-mailbox-common`: `times.zones.zone_names`, the names of the
  zone data, sorted.
- `benethos-mailbox-service`: schema 27 keeps the time zone each user
  chooses for the configuration UI, empty until one is chosen. A
  database is brought to it when the service starts, and an export or a
  backup of schema 26 is still read back.
- `benethos-mailbox-agents`: the cockpit narrows the results of an
  instance by state, keyword or none, label and who decided, names how
  many match, and pages them with "Older" and "Newest". A value of the
  address that does not fit, a position at the ends of the calendar
  among them, answers `400`. The choices show a keyword or a label
  escaped, as every value of a state.
- `benethos-mailbox-agents`: `MAILBOX_AGENTS_COCKPIT_SERVICE_UI_URL`
  names the mailbox service as the owner's browser reaches it. The page
  of a message in the cockpit then links to the mail there. Without it
  there is no link.
- `benethos-mailbox-service`: the service log writes one line at INFO
  per request that deletes messages for good, through the API or the
  UI, single or as a batch: who, the account's id and how many went,
  under `activity.mailbox.erased`. Never which messages. A delete into
  the trash writes none, as before.

### Changed
- **Breaking:** `benethos-mailbox-service`: a folder name with white
  space at its start or its end, NBSP and the other spaces of Unicode
  among it, or a name of white space alone, is refused with `422` when a
  folder is created or renamed, on every provider. The service does not
  trim a name. Inside a name a space stays a character like any other.
- `benethos-mailbox-common`: the group `times` holds everything about a
  time, and the other groups may import it. `times.clock` has the clock
  and the days of a zone, `times.stamps` a time for a database, the name
  of a file and the log, `times.shown` a time in a list as well, and
  `times.typed` a time written into a form field, its two errors
  `NotATimeError` and `NoSuchTimeError` both a `ValueError`.
- **Breaking:** `benethos-mailbox-common`: the module `storage.clock` and
  `log.lines.log_time` are gone. Their parts are in the group `times`.
- **Breaking:** `benethos-mailbox-service`: a message's `date` and
  `received` and a conversation's `date` are returned in UTC on every
  provider. `date` kept the offset of the Date header before, and
  `received` on IMAP the offset of the machine the service runs on. The
  instant is the same. A time UTC cannot write, past the year 9999 or
  before the year 1 once its offset is taken off, is `null`. The line
  "On …, … wrote" of a reply and the "Date:" line of a forward show the
  time in UTC as well.
- `benethos-mailbox-service`: the Date header of a mail the service sends
  or saves as a draft is in UTC, where it was in the zone of the machine
  the service runs on.
- `benethos-mailbox-service`: the configuration UI shows and reads its
  times in the zone of the browser, where it used the zone of the
  machine the service runs on, and UTC for "Send at". Without the page's
  script the times are in UTC. Each time carries the zone's short name,
  the foot of every page names the zone, and a day of a filter starts at
  midnight in it. A "Send at" or "Valid until" the zone skips at a clock
  change is refused.
- `benethos-mailbox-service`: the mail lists of the configuration UI are
  quicker to read. A row is two lines, the sender by its name and the
  start of the text cut to one line. An unread mail has a dot before its
  subject and its sender in bold. The date is short, the whole time as
  its title. The pager stands above the list as well, and "delete for
  good" is the last of the list's actions, asked first.
- `benethos-mailbox-service`: a message in the configuration UI links
  the newer and the older message of the list it was opened from, and
  shows its keywords as a row of its facts. The pages of one account's
  mail belong to Accounts in the sidebar and in their trail.
- `benethos-mailbox-service`: the forms of the configuration UI ask for
  less at once. The limits of a grant and "Send at" of Compose are
  folded until they hold a value, Cc and Bcc share a row, the servers of
  an account are folded, the one-time password box of a new user shows
  only with the UI sign-in, and a list without a search field shows its
  filters open.
- `benethos-mailbox-service`: the configuration UI says the same thing
  once. The same rights on several accounts share a row on a user's
  page, which reads "every account" when they are what the grants on
  every account give, and stand once on the overview, a list names its
  count in the head of its card, the list of users shows no ids, and
  the audit cuts an id in its sentence to its start, the whole as its
  title.
- `benethos-mailbox-service`: on a phone the configuration UI opens its
  entries from a button, puts the heading, the trail and the actions of
  a page on lines of their own, and shows a row of a mail list as a
  block.
- `benethos-mailbox-agents`: the page of an instance in the cockpit
  leads its form and its pages to the results, folds the profile to one
  line, links each count of the messages' states to the results in that
  state, and shows a result in two lines, without the columns "State"
  and "Baseline": a state other than done and the label of the rules
  alone, where it differs, stand with the decision.
- `benethos-mailbox-agents`: the cockpit is quicker to read. The list of
  an instance pages above the table as well, leaves out a filter without
  a choice, and clears its filters with "Clear filters". Actions read in
  words, such as "Keyword set" or "Set keyword, not carried out, by the
  stage", a forward "Forward sent" only once it was sent, and who
  decided reads "the rules" or "the model". The page of
  a message names it by its subject, shows its ids last and its decision
  in one card without empty rows, and leads to the newer and the older
  message within the list it was opened from. On the overview "failed N"
  links the list narrowed to failed in place of message ids, and a
  stopped agent is named in the sentence that nothing needs the owner
  instead of under "What failed". The page of a day leads on with
  "Earlier day", "Later day" and "Today". "Started" is shown in the
  cockpit's time zone, an open item links its message, and a long id is
  shortened with the whole of it in its title.
- `benethos-mailbox-agents`: the legacy tracing of a2a-sdk is off
  unless `OTEL_INSTRUMENTATION_A2A_SDK_ENABLED` is set, so its
  deprecation warning no longer shows. The agents' spans never came
  from it and stay as they were.
- The images build with uv 0.13.15.
- The live setup of the agents runs LiteLLM 1.113.4 from its one image
  `ghcr.io/berriai/litellm`, which has the database client built in.
  LiteLLM builds no `litellm-database` image for its newer versions.
- The service image installs publicsuffixlist 1.1.2.20261213 from the
  lockfile, the images of the MCP server and the agents sse-starlette
  3.8.0, which refuses an event id that holds a NUL and closes the
  source of an event stream on every end of the stream.

### Security
- `benethos-mailbox-client`: an id that is empty, `.` or `..` is refused
  with a `ValueError` before any request is sent. Quoting leaves such an
  id as it is, so the address would name another path. The MCP server
  and the agents take ids through the client and refuse them alike.
- `benethos-mailbox-service`: the steps of a UI sign-in, `/ui/login`,
  `/ui/login/code` and `/ui/oauth/{provider}/callback`, count against
  the client address whatever session the browser carries, so a
  signed-in browser can no longer sign in again without a limit.
- The live setup of the agents: `clone.py` refuses a token of the
  source that reaches another account besides the source, where it
  looked at the rights on the account of the source alone.
- The live setup of the agents: `clone.py --target` refuses a
  `SERVICE_URL` or `STALWART_URL` over plain `http` to a host that is
  not this machine, where it sent the passwords and the token to it.

### Fixed
- `benethos-mailbox-service`: creating or renaming a folder on IMAP under
  the name of a folder of the same place but for its case answers `409`
  `conflict` when the server refuses it, whatever words or code it uses,
  where it answered `502`.
- `benethos-mailbox-service`: creating or renaming a folder on IMAP under
  a name the server refuses without a response code, or with `[CANNOT]`,
  answers `400` `bad_request` with the server's words, where it answered
  `502`. A refusal with any other code stays `502`.
- `benethos-mailbox-agents`: in the cockpit the tag of a forward takes
  its colour from how the send ended, red for failed and cancelled,
  amber for one that waits or ended unclear or gone, where every forward
  carried out showed green. The overview colours those ends the same.
- `benethos-mailbox-service`: a draft or a mail whose `text` or `html`
  holds a NUL character is refused with `422`, where it could fail
  instead. The OpenAPI document shows the rule. A reply or a forward
  leaves out a NUL of the original's text, and a mail with a NUL never
  reaches an IMAP or SMTP server.
- `benethos-mailbox-service`: the UI page of a user opens for a caller
  who may read users but does not hold every right of that user. It
  shows the user without its tokens and offers no button to change it,
  where it answered `403` as a whole before.
- `benethos-mailbox-service`: the OpenAPI document describes the id of
  a new role: at most 200 characters, no line break or control
  character, no `/`, and not `.`, `..` or `new`.
- `benethos-mailbox-service`: a user name, a role id, a token name or an
  account's display name with a lone surrogate is refused with `400`,
  where the API failed with `500`. `has_control` of
  `benethos-mailbox-common` counts a lone surrogate.
- `benethos-mailbox-service`: a number in a UI form, the days of a
  token, the sends per day of a grant or the port of an account, written
  with a digit such as `²` or with thousands of digits is refused with
  the form's message, where the page answered `500`.
- `benethos-mailbox-service`: on a Gmail account, a Message-ID that a
  Gmail search cannot take as it is, such as an empty one or one with a
  space, is no longer put into a search. A send whose outcome was
  unclear then ends as `unknown`, as on an account that cannot look,
  and a reply to such a mail starts a thread of its own.
- `benethos-mailbox-service`: an account id in a grant of a user or a
  role, a role named for a user, and the address of a new account with
  a lone surrogate are refused with `400`. The API answered `500`, and a
  grant was stored all the same, after which the list of users or roles
  answered `500` too.
- `benethos-mailbox-service`: on a Gmail account, a mail with
  attachments near the limit of 25 MiB can be read, its source and its
  attachments. Gmail answers the source in base64 inside JSON, and the
  answer was refused above 40 MiB with `502`. The source itself is
  still held to 40 MiB.
- `benethos-mailbox-service`: on an IMAP account, `received` keeps the
  zone the server wrote. On a service whose clock follows daylight
  saving time, a mail that arrived on the other side of a clock change
  from today was an hour off.
- `benethos-mailbox-agents`: the overview of the cockpit reads the
  decisions that want the owner apart from the others, so many cards
  for the owner's information no longer push the older ones that need
  the owner out of its cap. A page that left decisions unread no longer
  says that nothing needs the owner.
- `benethos-mailbox-agents`: a message decided twice, as by `backfill`
  after a change of its prompt, is one card on the overview and on the
  page of a day, with what it was decided last, where it was two.
- `benethos-mailbox-agents`: "Done" on the overview of the cockpit
  counts a forward once it was sent. One that failed, was cancelled or
  is unclear stands under what failed alone, where it was counted as
  sent too.
- `benethos-mailbox-agents`: "For your information" on the overview of
  the cockpit stays, with its count and a line, when the cards that
  need the owner fill the page, where it was left out without a word.
- `benethos-mailbox-agents`: a deadline of `29.2.` without a year,
  decided in a year without that day, reads as 29 February of the next
  year in the cockpit, where it read as no day.
- The live setup of the agents: `clone.py --remove` deletes in Stalwart
  only the account the script made for the copy, noted by its id, where
  it deleted any account of the copy's name. A name taken by an account
  the script did not make is refused with a hint to choose another.
- The live setup of the agents: a run of `clone.py` after one cut off
  while it connected the copy makes what is missing, the user and
  `clone.env`, where it said it was done without them.
- The live setup of the agents: a message the copy refuses, such as
  one over its size limit, no longer stops `clone.py`. It is counted and
  the copy goes on, and twenty refusals in a row stop the run.
- The live setup of the agents: over IMAP, `clone.py` gives a folder a
  role by its name only at the top, and only a role no folder carries
  by its flag. `Clients/Sent` no longer merges into the sent mail of
  the copy, and `Projects/Archive` is no longer left out.
- The security test in `containers/pentest/mailbox-service/`: its
  search for secrets in the log and the answers takes the token of the
  other user and the secret of the attachment link as well.
- The security test in `containers/pentest/mailbox-service/`: the
  check of no way out counts a public name that resolves, though every
  connection fails, as a lookup that leaves the network is a way out
  of its own.
- The security test in `containers/pentest/mailbox-service/`:
  `summary.txt` reads the failures of schemathesis's stateful phase and
  judges each failure on its own, so a record the invented ids hid is
  counted apart there as well.
- The security test in `containers/pentest/mailbox-service/`:
  `summary.txt` lists the head of schemathesis's stateful phase also
  beyond the first twenty heads of failures, and counts the heads it
  leaves out.
- The live setup of the agents: when `handover.py` cannot put the inbox
  back at its end, it still removes the users and the agents it made
  and revokes its token last, where it left the users with their tokens.
- The live setup of the agents: `setup.sh` writes `secrets/grafana.env`
  with the user `admin` and one random password, the two lines it is
  meant to hold.
- `benethos-mailbox-agents`: a classifier that declares `hand_over` is
  refused when its definition is checked, as the contract says, like
  one that declares a forward.

## [0.15.2] - 2026-12-12

### Changed
- The images of the service, the MCP server and the agents install idna
  3.22 from the lockfile, which applies the Bidi Rule to every label of
  a domain name with a right-to-left label. The images of the service
  and the agents also install fastapi 0.168.0, the agents' image
  google-api-core 2.46.1, which checks the host of an endpoint more
  strictly, and google-auth 2.63.5.
- The images build with uv 0.13.14.

## [0.15.1] - 2026-12-10

### Changed
- The live setup of the agents: `live/mailbox-agents/clone.py` reads the
  mailbox to copy through a mailbox service as well, so every provider
  the service connects can be copied. `source.env` names either the
  service, the account and a token whose user may only read that
  account, or a mailbox over IMAP as before, which is faster. A copy has
  a name and a folder of its own, takes all days with `--days all`,
  chosen folders with `--folder` and `--skip-folder`, lists the folders
  with `--list-folders`, copies over up to four connections with
  `--connections`, and copies only what is missing when run again.
  `--target` copies into another Stalwart and service than the live
  setup's.
- The images of the service, the MCP server and the agents install
  uvicorn 0.56.0 and platformdirs 4.14.10 from the lockfile. The
  service image also installs fastapi 0.166.0, fido2 2.3.0, imap-tools
  1.17.2, psycopg 3.3.10 and publicsuffixlist 1.1.2.20261209, the MCP
  server's image httpx2 and httpcore2 2.18.1, the agents' image
  fastapi 0.166.0, a2a-sdk 1.4.1, google-api-core 2.46.0, google-auth
  2.63.4, protobuf 7.37.0 and psycopg 3.3.10.

### Security

- `benethos-mailbox-service`: a passkey's answer given inside a frame of
  another site is refused, at registration and at sign-in. The pages
  are never shown in a frame, so a passkey of the service never answers
  from one. The service requires fido2 2.3.0 or later.
- The images build on Python 3.15.3. It fixes a plaintext injection
  after STARTTLS in `imaplib`, unbounded memory of asyncio TLS
  connections and carries libexpat 2.11.0. The base brings the Debian
  updates of OpenSSL 3.5.10, glibc and zstd.

## [0.15.0] - 2026-12-07

### Added
- `benethos-mailbox-agents`: an agent may declare which labels of its
  decisions ask something of the owner (`wants_owner`) and which field
  says by when (`due_field`). Only a classifier declares them.
  `summarizing` declares `asks` and `deadline`.
- `benethos-mailbox-agents`: `MAILBOX_AGENTS_COCKPIT_TIME_ZONE` names the
  owner's time zone, such as `Europe/Berlin`. A day of the cockpit starts
  at midnight there. Unset, it is UTC as before. A name the zone data
  does not know stops the start. The package now depends on `tzdata`, so
  the names are known on Windows and in a slim image as well.
- `benethos-mailbox-agents`: the state keeps why an action was recorded
  and not carried out: its group holds it, the sender check did not
  pass, or the stage. The overview of the cockpit lists, under what
  needs the owner, the messages with an action held for the sender
  check, each with what waits, and the page of a message names the
  reason beside the action.

### Changed
- `benethos-mailbox-agents`: the first page of the cockpit is an overview
  of the last seven days in its time zone. First what needs the owner:
  the cards whose label asks something, the nearest day first and a day
  gone marked overdue, then what failed, such as a message, a send that
  ended unclear or an instance stopped or not readable. Then what was
  done, counted by keyword and folder, then the other cards, folded, and
  the agents in one line. The table of the instances is now at
  `/agents`, and every page names Overview, Days and Agents at its top.
- The security test in `containers/pentest/mailbox-service/`: the mail
  server of each instance refuses every recipient outside its test
  domain, also from a signed-in sender, so no mail of the test can leave
  it. `setup.sh` and `run.sh` check it on each instance before the
  scans and remove an instance whose mail could leave. After the scans
  `run.sh` checks again that there is no way out, now on the ports of
  mail as well, and that no mail waits in the queue for outside. Either
  fails the run, and the result stands in `summary.txt`. A spent
  instance is left stopped. Before the scans of the instance `reader`,
  `rights.py` calls every operation that takes a right as a user with
  one right on one account, with a revoked token and with none, and an
  answer other than the refusal expected fails the run. Each instance
  holds more to find: a mail with an attachment and a link to it, a
  thread, a send waiting in the outbox, a role and a second user.
  schemathesis on `reader` and `admin-api` reaches them by their ids,
  while every deleting operation keeps invented ids. ZAP's API scan
  reads a copy of the OpenAPI document with the ids in its paths and
  without the deleting operations.
- The security test names what is its own doing: `summary.txt` counts a
  record schemathesis made and did not find again apart where an
  invented id of the test hid it, and after the scans of `limits` a
  `429` counts as the lock that held. The rights check sends a batch of
  messages that passes the service's model and expects `400` on the
  poll of a sign-in with a code, as every caller gets.
- The service image installs publicsuffixlist 1.1.2.20261206 from the
  lockfile.

### Fixed
- `benethos-mailbox-agents`: a message whose actions were cut off by a
  service away, such as a move done and its keyword not set, is finished
  after a restart of the worker as well. The state file keeps the mark
  and moves to schema 10. Before, a restart in between left such a
  message skipped when it no longer lay in the inbox.
- `benethos-mailbox-service`: on IMAP, a search for a word with a
  bracket, a brace or a percent sign, such as `(urgent)`, `{2}` or
  `50%`, answers its list. Every text of a search goes to the mail
  server as a literal now. The service needs `imapclient` 4.2.0 or
  newer for it.
- `benethos-mailbox-service`: a sign-in at a provider, with a code
  (`POST /v1/oauth/{provider}/device`) or in the browser, checks the
  caller's right first. Without it the answer is `403`, also for a
  provider this deployment has no app for.
- `benethos-mailbox-service`: the OpenAPI document names the type the
  download of an attachment and a link answers with: any type, the
  attachment's own, always as a file to save. It named
  `application/octet-stream` before.

## [0.14.0] - 2026-12-06

### Added
- `benethos-mailbox-agents`: the agent `summarizing` sums up what a mail
  says and labels it `asks` or `informs`, whether it asks something of
  the owner. `MAILBOX_AGENTS_SUMMARIZING_FORM` chooses a card, a gist
  with what is asked, by when and for how much, or `quotes`, up to three
  passages of the mail. Every value comes with a quote found in the mail.
  A mail shorter than `MAILBOX_AGENTS_SUMMARIZING_MIN_CHARACTERS` is
  labelled by rules alone. Every decision gets the keyword
  `agent-summarized`, and with `MAILBOX_AGENTS_SUMMARIZING_KEYWORDS` the
  agent takes up only mail given one of those keywords.
- `benethos-mailbox-agents`: `MAILBOX_AGENTS_SUMMARIZING_FORM=text`
  writes a paragraph of up to 600 characters with the passage it mainly
  rests on and up to two more. A paragraph whose main passage is not
  found in the mail is dropped.
- `benethos-mailbox-agents`: `MAILBOX_AGENTS_SUMMARIZING_UNIT=thread`
  gives the model the earlier mails of a thread beside the mail to
  summarize, oldest first, within the same 8000 characters, at most ten
  mails. Among mails received at once, as after an import, their date
  decides which is earlier. A quote may come from any of them.
- `benethos-mailbox-agents`: the page of an instance in the cockpit shows
  a column of the fields of each row, the first 120 characters, where a
  row has fields. `report` of `summarizing` counts per label how many
  messages, and how many with a field kept.
- `benethos-mailbox-agents`: the report of `eval` counts, for every field
  the model gave, how often its quote was found and the field kept, and
  how often the evidence check dropped it, also for a field no gold line
  names.
- `benethos-mailbox-agents`: `check` without `--agent` reads several
  agents together, each as `agent=file` or `agent/instance=file` with the
  settings file it runs with, and names each circle of agents that set
  each other off by keywords, with exit code 1. A keyword one of them
  waits for that none of them sets is named as a note.
- `benethos-mailbox-agents`: the actor `handover` hands mail to another
  agent over A2A, through the gateway, by a list `MAILBOX_AGENTS_HANDOVER_FILE`
  names: the keywords a rule waits for, the id of the other agent at the
  gateway, and the agents whose results go along, such as `summarizing`.
  The message holds the ids of the mail, the keywords and those results,
  their values without a quote, read from the other agents' states. It
  goes in the stage `full` alone, once per message and agent, at most 20
  a day, and a mail whose sender check did not pass is recorded only.
  Once the other agent accepted, the keyword `agent-handed-over` is set.
  A call without an answer is asked again under the same id up to
  `MAILBOX_AGENTS_MAX_ATTEMPTS` times, then ends as `unknown`. `check`
  names a rule that sends a result without waiting for a keyword of the
  agent it comes from. A rule can send more of the mail with `include`:
  `text` for its sender, subject and text, `attachments` for a one-time
  link of the mailbox service to each attachment. The agent's user then
  needs the right `share_attachment`, which `status` and the start in
  `full` check.
- `benethos-mailbox-agents`: a group or a category of `categorization`
  takes `"sender_check": "required"`: its keyword is then set only for a
  mail whose sender check passed, and recorded for any other. Left out,
  nothing changes and the list keeps its version. `status` names each
  account that checks no sender for such an agent.
- `benethos-mailbox-agents`: the cockpit has a page of each day,
  `/days/YYYY-MM-DD` in UTC: per instance how many messages it took up,
  decided and failed that day, its actions by how they ended, and the
  cards of `summarizing` of that day. It links the day before and the
  day after.
- `benethos-mailbox-agents`: the runtime can send a forward, the action
  `send_forward`, in the stage `full` alone. It sends only the draft the
  agent made for the message in `full`, through the outbox of the
  mailbox service, once per message, to the addresses the agent names
  for sending. Before each pass and each backfill of an agent that sends,
  the user's grants are read: a grant that allows sending to anyone, to a
  pattern or to another address, or without a number a day, ends the
  command with exit code 2.
- `benethos-mailbox-agents`: a rule of `forwarding` takes `send`,
  `false` when left out. For a rule with `send` and a mail whose sender
  check passed, `forwarding` drafts the forward, sends it in `full` and
  sets `agent-forwarded` on the mail, which it then no longer takes up.
  A check that is `unknown` drafts at most, never sends. `status` says
  per account whether the agent may send, the numbers a day of the grant
  and of the agent, and when the account checks no sender. `forwarding`
  is version 2.
- `benethos-mailbox-agents`: a forward sent is followed until the outbox
  names its end: `sent`, `failed`, `unknown`, `cancelled`, or `gone` for
  a job the service no longer knows. The end is logged
  (`actions.sent`, `actions.send_ended`), counted in
  `mailbox_agents_sends_total` and shown in the cockpit and in `report`.
- `benethos-mailbox-agents`: a list of `groups` of `categorization` takes
  `mark_done`, as a list of dimensions does: with `true` the agent sets
  its own keyword on each message it decided.
- A security test of the service, in `containers/pentest/mailbox-service/`.
  Four instances of the service, built from the checkout, each with a
  Stalwart of its own and invented mail, run on networks with no way
  out. ZAP, nuclei and schemathesis scan them side by side, and Ruff,
  Bandit and Semgrep read the tracked code. `setup.sh`, `run.sh`,
  `sast.sh` and `down.sh` make, run and remove it. The reports stay
  local.
- `benethos-mailbox-agents`: `MAILBOX_AGENTS_MODEL_CALLS_AT_ONCE`
  decides up to 16 due messages at the same time, for `categorization`
  and `inquiries`. What changes a mailbox stays one at a time, in the
  order of the queue. `1` by default, which works as before.
- `benethos-mailbox-agents`: an agent may compare a mail with the earlier
  decisions of its model. With `MAILBOX_AGENTS_EMBEDDING_MODEL` set, the
  text it compares is embedded once per attempt and recorded as a step
  `embedding`, and a checked decision of the model is kept as an example.
  `MAILBOX_AGENTS_ALIKE_THRESHOLD`, `_ALIKE_NEIGHBOURS`,
  `_ALIKE_CHECK_PERCENT`, `_ALIKE_EXAMPLES` and `_ALIKE_RETENTION_DAYS`
  set how.
- `benethos-mailbox-agents`: a dimension of the `categorization` list
  may name `"alike": true`. A new mail then takes the category the model
  gave to mails alike it before, when at least
  `MAILBOX_AGENTS_ALIKE_NEIGHBOURS` of them are at least
  `MAILBOX_AGENTS_ALIKE_THRESHOLD` alike and agree, without a call to
  the model. It needs `MAILBOX_AGENTS_EMBEDDING_MODEL`. With
  `MAILBOX_AGENTS_ALIKE_CHECK_PERCENT` at 100, the default, every mail
  still goes to the model and `report` says how often it agreed. A list
  without `alike` keeps its version.
- `benethos-mailbox-agents`: `examples rebuild --agent <name>` embeds the
  examples of an agent anew under the embedding model in use, with their
  categories and no chat call, after a change of
  `MAILBOX_AGENTS_EMBEDDING_MODEL`. It counts against the daily limit of
  embeddings, goes on where it stopped when run again, and is refused
  beside a running agent.
- The live checks of the agents: `live/mailbox-agents/alike.py` runs
  `categorization` with a dimension that names `alike` on the test
  account, and the live setup has the embedding aliases `mail-embedder`
  and `mail-embedder-cpu`, which the agents' key reaches.

### Changed

- `benethos-mailbox-service`: the name of a user, a role or a token holds
  no line break and no control character. Creating or renaming with
  such a name answers `400`. A name stored before stays, and can still
  be listed, renamed and deleted. The display name of an account refuses
  the control characters U+0080 to U+009F as well.
- `benethos-mailbox-service`: the name of a TOTP device or a passkey holds
  no line break and no control character. Adding or renaming with such a
  name answers `400`.
- `benethos-mailbox-service`: a new role's id holds no `/` and is not `.`,
  `..` or `new`, which no route or page could reach again. Creating such
  a role answers `400`. A role stored before stays.
- `benethos-mailbox-service`: a recipient of a grant holds no control
  character, as the address of a send does not. Such a grant answers
  `422`.
- `benethos-mailbox-common`: `values.text.has_control` says whether a
  text holds a line break or a control character of C0 or C1.
- `benethos-mailbox-service`: the page `/docs` is the service's own and
  shows Swagger UI 5.36.0 from a copy the service serves itself. It asks
  no other host, so nothing of a visitor reaches a third party and
  nothing from elsewhere runs in the page. Its content security policy
  allows script from the service alone. `/openapi.json` is unchanged,
  and the redirect page of the framework for OAuth is gone.
- `benethos-mailbox-service`: every answer carries
  `X-Content-Type-Options: nosniff`, the API, `/health`, the OpenAPI
  document, a link to an attachment and a refusal of the limits as
  well as the pages of the UI.
- `benethos-mailbox-agents`: a gateway key whose budget is spent no
  longer fails the waiting mail. The agent keeps it pending with no
  attempt counted and waits as for a gateway that is away, also for a
  hand-over to another agent. `status` says since when it waits and that
  the budget of the key is spent, and the log line `worker.upstream_away`
  names `BudgetSpentError(budget_spent)`. The state moves to schema 7 when
  the agent starts.
- `benethos-mailbox-agents`: a peer that asks over A2A is told the fields
  of a decision only with `MAILBOX_AGENTS_A2A_FIELDS=true`, and then of
  every agent, with whether each quote was found. Unset, it is told the
  label alone. Before, `categorization` told its categories always and no
  other agent told any field: set the switch to keep them told.
- `benethos-mailbox-agents`: `filing`, `forwarding` and `handover` keep no
  row for a message they do not take. A new message is looked at and
  taken up only when it carries a keyword the list waits for, as an
  update is. So the count of skipped messages that `status` and the
  cockpit show falls. A new message whose fetch the mailbox service
  refuses is logged and left, as an update is, not tried again.
- `benethos-mailbox-agents`: the state moves to schema 8, which adds the
  table `examples` for decisions a later mail is compared with. It is
  filled while a dimension of the `categorization` list names `alike`,
  which needs `MAILBOX_AGENTS_EMBEDDING_MODEL`. On a PostgreSQL server no role of
  `MAILBOX_AGENTS_DATABASE_READERS` may read it. The step runs when the
  agent starts.
- `benethos-mailbox-common`: `Shape.closed` names tables no reader of a
  server may read, and `server_rights.secure` takes their read back at
  every start.
- `benethos-mailbox-agents`: the state file moves to schema 6, which
  keeps the id of a draft or of an outbox job with its action and how a
  send ended. The step runs when an agent opens its file. `report` and
  the cockpit refuse a file at schema 5 until the agent has run once.
- `benethos-mailbox-agents`: `categorization` moves no mail and makes no
  folder any more. It sets the keywords of its list, and the actor
  `filing` moves mail by them. A group of a list of `groups` names a
  required `keyword` in place of `folder`. `categorization` is version 4.
- `benethos-mailbox-agents`: a category of `categorization` that the
  model chose by its topic sets its keywords in `full` like any other.
  Before, `by_topic` could hold its move back.
- The images of the service, the MCP server and the agents install
  pydantic-settings 2.16.4 from the lockfile, the images of the service
  and the agents also fastapi 0.165.1, the service image
  publicsuffixlist 1.1.2.20261203, the MCP server's image httpx2 and
  httpcore2 2.17.1.
- `benethos-mailbox-agents` requires a2a-sdk 1.4.0 or newer, the
  version its lockfile and image already hold.
- The images of the service, the MCP server and the agents install
  cryptography 51.0.1 and idna 3.21 from the lockfile, the service image
  publicsuffixlist 1.1.2.20261204, the MCP server's image httpx2 and
  httpcore2 2.17.2, the agents' image google-auth 2.63.3.
- The images of the service and the agents install sqlalchemy 2.1.10
  from the lockfile, the MCP server's image httpx2 and httpcore2 2.18.0.
- The images build with uv 0.13.13.
- The images of the service and the agents install fastapi 0.165.2 from
  the lockfile, the service image publicsuffixlist 1.1.2.20261205, the
  agents' image json-rpc 1.15.3.
- `benethos-mailbox-agents`: a hand-over the gateway answers with a
  redirect, 401, 403 or 404 ends the agent with a configuration error,
  as a call of the model does, and the message is handed on once the
  setting is corrected. Before, each message ended refused for good.

### Removed

- The production compose file of the service no longer reads the port on
  the host from `MAILBOX_SERVICE_PORT` in `.env`, the name up to 0.10.0.
  With only the old name there, the service is on port 8080 of the host
  after the update: rename it to `MAILBOX_SERVICE_HOST_PORT`. Caddy
  reaches the service as before.
- `benethos-mailbox-service`: the second documentation page `/redoc`.
  `/docs` and `/openapi.json` show the same.
- `benethos-mailbox-agents`: in a list of `categorization` the actions
  `move` and `move_below`, `priority`, `by_topic` and the `folder` of a
  group. A list that names one of them is refused at the start, and the
  message names its place.
- `benethos-mailbox-agents`: `check --agent categorization a=a.json
  b=b.json`. The lists of several instances are read with the settings
  file each runs with, as for several agents:
  `check categorization/a=a.env categorization/b=b.env`.
- `benethos-mailbox-agents`: the stage name `keyword` is no longer read
  as `suggest`, in `MAILBOX_AGENTS_STAGE` and in a `then` entry of a
  list of `categorization`. It is refused as an unknown stage.
- `benethos-mailbox-agents`: `categorization` no longer refuses to start
  beside a state file of its former name `sorting`, and `status` no
  longer names one.

### Fixed

- `benethos-mailbox-service`: on IMAP, a folder created or renamed to
  `Inbox` at the top, in any case, answers `409` like any name that is
  taken: IMAP reads the name of the inbox in any case. Below another
  folder the name stays free. A create or rename the mail server refuses
  with `[ALREADYEXISTS]` answers `409` as well, not `502`.
- `benethos-mailbox-service`: an address of a recipient, in a draft, a
  send, the outbox and every list of recipients, holds no control
  character. One with such a character on either side of its `@` is
  refused with `422`. Addresses beyond ASCII are taken as before.
- `benethos-mailbox-service`: the name of a folder to create or rename
  holds no control character of either block and no line or paragraph
  separator (U+2028, U+2029). Such a name is refused with `422` before
  the mail server is asked.
- `benethos-mailbox-service`: a failure the service did not expect
  answers `500` in the error envelope with the code `internal_error`
  and a fixed message, under `/ui` with the error page and its headers.
  The log holds it once, as `http.request_failed` at `ERROR` with its
  traceback. A failure after an answer began sends nothing more.
- `benethos-mailbox-service` and `benethos-mailbox-agents` require
  `opentelemetry-api` 1.46.1 or newer. With 1.46.0 every request to the
  service and to the cockpit of the agents failed with `500` in a fresh
  install, since fastapi calls its logger in a form that version
  refuses. 1.46.1 takes it again. The images install
  opentelemetry-api 1.46.1, the agents' image also opentelemetry-sdk
  and the OTLP exporter 1.46.1.
- `benethos-mailbox-service`: a draft put into the outbox by two requests
  at the same time waits there once, and the second request is answered
  `409`. Before, both were kept and the mail could go out twice.
- `benethos-mailbox-service`: a send of the outbox whose outcome was
  unclear and whose time is up cannot be cancelled while the service
  takes its last look into the sent folder: the cancel is answered `409`.
  Before, such a send could be recorded both as sent and as unknown.
- `benethos-mailbox-service`: the mail form of the UI offers Send and Put
  in outbox only on an account that can send. Before, an account with
  drafts and without sending, such as IMAP without SMTP, showed both, and
  each was answered with an error.
- `benethos-mailbox-service`: the service card of the overview links the
  sends of an account to its outbox only for a user who may open it. For
  another user the count is plain text. Before, the link was answered
  `403`.
- `benethos-mailbox-service`: the outbox page of the UI says
  "Filter: no such state" for a state it does not know, beside the whole
  list. Before, the list was shown as if it were filtered.
- `benethos-mailbox-service`: an account with a send of the last 24 hours
  that failed needs a person's look: `attention` of `GET /v1/status`, the
  metrics `mailbox_account_attention` and `mailbox_accounts_attention`
  with the alert `MailboxAccountNeedsALook`, and the service card of the
  UI say so, as for a send whose outcome is unknown. The draft of a failed send
  waits there.
- `benethos-mailbox-agents`: a forward drafted or sent again after its
  answer was lost takes only the action of the stage it runs in. Before,
  an action recorded in `shadow` or `suggest` was then stored as taken,
  and a send was followed, counted and logged twice.
- `benethos-mailbox-agents`: a forward sent whose job the service refuses
  to show stays open and no longer holds up the follow-up of the other
  sends.
- `benethos-mailbox-agents`: a forward whose draft request got no answer
  is no longer sent. The draft found among the drafts may be one the
  owner wrote, so it stays there unsent. Before, `forwarding` could send
  the owner's own forward of the message to the same address.
- `benethos-mailbox-agents`: a forward sent again after its answer was
  lost counts in `mailbox_agents_actions_total` with `executed="yes"` and
  is logged as carried out. Before, only its follow-up showed it.
- `benethos-mailbox-agents`: `report` counts for a category of
  `categorization` only the keywords the category sets. Before, a held
  category showed as "keyword set" when the agent's own keyword or the
  keyword of another dimension was set on the message.
- `benethos-mailbox-agents`: an entry of `then` in a list of
  `categorization` written as `{"action": ..., "params": ...}` is refused
  at the start. Before, it passed unchecked, so a `move` written that way
  was accepted. The form `{"keyword": "agent-..."}` stays.
- `benethos-mailbox-agents`: `status` names each account that checks no
  sender for `handover`, and for `forwarding` with rules that only draft,
  where a rule waits for a passed sender check. There every message of
  such a rule is recorded only. Before, `status` said nothing of it.
- `benethos-mailbox-mcp`: `--attach-dir` with an empty value, as a
  client's setting may leave it, is not given. Before, it made the working
  directory a folder files could be attached from.
- `benethos-mailbox-mcp`: a named pipe in an attach folder is refused as
  no file at once. Before, a tool call that named it waited for a writer
  without end.
- `benethos-mailbox-mcp`: an address of `MAILBOX_MCP_ATTACH_URLS`, and a URL
  to attach from, with a `/` written as `%2F` is refused. Before, such a
  URL counted as below an allowed address, while a server that routes on
  the path as sent could read it as a path outside it.
- `benethos-mailbox-mcp`: a file to attach whose name holds a colon, such
  as `notes:v2.txt`, is read from the attach folders. Before, it was taken
  for a URL and refused.
- `benethos-mailbox-mcp`: a folder of `MAILBOX_MCP_ATTACH_DIRS` above the
  home folder, such as the folder of all users, is refused at start like
  the home folder itself.
- `benethos-mailbox-agents`: a database of the state that goes away while
  several messages are decided at once is waited for, as at one at a
  time. Before, the worker ended with a traceback.
- `benethos-mailbox-agents`: the daily limit of embeddings holds while
  several messages are decided at once, and a classification for a peer
  counts the model calls the worker has under way. Before, each could
  pass its limit by the calls made at the same time.
- `benethos-mailbox-agents`: `examples rebuild` skips an example whose
  message the mailbox service refuses to read and goes on. Before, the
  run ended there, and every run again stopped at the same example.
- `benethos-mailbox-agents`: `examples rebuild` asks the mailbox service for
  its version first and is refused by one of another version with exit
  code 2, as `run` and `eval` are. Before, it read and embedded mail from
  any version.
- `benethos-mailbox-agents`: a hand-over asks a gateway found away or out
  of budget only once in a pass. Before, every due message made its
  attachment links and called the gateway again, each waiting for its
  time-out while the gateway did not answer.
- `benethos-mailbox-agents`: the cockpit answers the page of the day
  `0001-01-01` with 400. Before, it failed with 500.
- `benethos-mailbox-agents`: the hand-overs of the day count every call
  made to another agent, refused and unanswered ones as well, one per
  attempt. Before, only accepted calls counted, so a refusing target
  was sent every matching message.
- `benethos-mailbox-agents`: the documents say that a new embedding model
  needs a new alias at the gateway. The examples are kept under the name
  the gateway reports, which for LiteLLM is the alias. Before, they
  promised that a new model behind the same alias starts with none.
- `benethos-mailbox-agents`: `categorization` keeps as an example of
  `alike` only what the model chose among all categories with a topic.
  Before, a choice among the groups of one sender, `none` included,
  could settle the mail of any other sender.
- `benethos-mailbox-agents`: `alike` of `categorization` embeds nothing
  for a sender among whose groups topic would not ask the model. Before,
  it embedded the mail and could settle it as `none`.
- `benethos-mailbox-agents`: `report` of `categorization` lists a sender
  that `alike` left in `none` and no rule names among the candidates for
  the list. Before, only one the model left there stood in it.
- `benethos-mailbox-agents`: a message found gone while an update of it
  is observed loses its examples of `alike`, as on the other ways a
  message is found gone.

## [0.13.1] - 2026-12-02

### Changed

- The images of the service, the MCP server and the agents install
  cryptography 51.0.0 from the lockfile, the service image also
  publicsuffixlist 1.1.2.20261201, the agents' image google-auth
  2.63.2 and google-api-core 2.45.0.
- The images build with uv 0.13.12.

## [0.13.0] - 2026-12-01

### Added

- `benethos-mailbox-mcp`: its entry in the MCP Registry names the
  container image as well, `ghcr.io/benethos-hub/benethos-mailbox-mcp`,
  started with `docker run` over stdio, read-only and without
  capabilities. There `MAILBOX_SERVICE_URL` is required and has no
  default, since 127.0.0.1 is the container itself: best an https
  address, or `http://host.docker.internal:8080` with
  `MAILBOX_SERVICE_ALLOW_HTTP` for a service on the same machine that
  listens on more than 127.0.0.1. The image carries the label
  `io.modelcontextprotocol.server.name` the registry checks.

- `benethos-mailbox-mcp`: `create_draft`, `update_draft` and
  `send_message` attach a new file by `source` in place of `data`: a
  path the server reads itself, so the content does not pass through
  the model. Only from the folders `MAILBOX_MCP_ATTACH_DIRS` names,
  comma separated, a folder with a comma in its name in double quotes,
  or `--attach-dir` on the command line. A relative path is looked for
  in each folder in turn, the first file found counts. Without the
  setting no path is read. No folder may be a drive's root or the home
  folder, and everything in them may be attached. A path outside the
  folders, or of a file none of them holds, is refused with the folders,
  at most five, and the setting another one goes into. The files of one call are all read
  before the service is asked, and one refused file refuses the call.
- `benethos-mailbox-mcp`: `source` takes a URL as well, fetched by the
  server below an address of `MAILBOX_MCP_ATTACH_URLS`, compared part
  by part. An address is https, or http for 127.0.0.1, ::1 and
  localhost, with a host and the start of a path. The server sends no
  token, follows no redirect, takes nothing compressed, gives up after
  30 seconds and takes status 200 alone. Without the setting no URL is
  fetched. A URL under none of them is refused with the addresses that
  are allowed, their port written out, at most five, and the setting
  another one goes into. The URL itself is not repeated.
- `benethos-mailbox-mcp`: the Claude Desktop extension offers both
  settings as optional fields, folders to pick and the addresses. Left
  empty, neither is set. The MCP Registry entry names both as optional
  for the PyPI package, and the addresses alone for the container image,
  which runs read-only without a folder mounted.

- `benethos-mailbox-mcp`: `server_status` with `details` names
  `available` in its block `upstream`: `no` while the service answers
  that it cannot reach its database (503, `service_unavailable`), `yes`
  after any other answer, `unknown` before the first and while the
  service cannot be reached. `reachable` stays `yes` while it answers.
  Read from the server's own requests, no request of its own.

### Changed

- `benethos-mailbox-mcp`: a new file to attach without `content_type`
  takes the type the ending of its `filename` names, such as
  `application/pdf` for `report.pdf`, by its content and by its source
  alike. A name without a known ending stays
  `application/octet-stream`, as every such file was before.
- `benethos-mailbox-mcp`: a call of a tool the server knows but does not
  offer now, from a client whose tool list is older than the token's
  rights, is answered with the right it needs in an account's `can`,
  or with the refused token, and that the client should reconnect. It
  was "Unknown tool" before. A name the server does not know still is.
- `benethos-mailbox-mcp`: `expires_in` of `share_attachment` says to
  leave it out unless the link should end sooner, and names the
  service's lifetime, 120 seconds unless `MAILBOX_SERVICE_LINK_SECONDS`
  sets another, which is also the most it takes.

### Fixed

- `benethos-mailbox-service`: the mail page of an account leads to its
  outbox for whoever may send there. It was reachable only from the
  drafts page, which a user who may send without the right to drafts
  does not see.
- `benethos-mailbox-service`: the mail form of an account that keeps no
  drafts, such as POP3, no longer offers to put a mail into the outbox,
  which keeps each send as a draft, and its outbox page says so.
- `benethos-mailbox-service`: the card Service of the overview names
  why a connected account needs a look: the sends of the last day
  whose outcome is unknown, and those that failed, each with a link to
  the outbox. It showed the account as connected and nothing more.
- `benethos-mailbox-service`: the outbox page filters with the bar of
  every other list, the state among its filters and the active one as a
  chip. Its button Drafts shows only to whoever may see the drafts.
- `benethos-mailbox-service`: the sign-in page answers 503 with
  `Retry-After` while the database is known to be away, as every other
  route does. It showed a form that could not sign anyone in.
- Production containers: `setup.sh` makes the role `mailbox` of the
  profile `postgres` in a transaction that logs none of its statements,
  so its password stands in no log of PostgreSQL, also where the server
  logs statements or the statement fails.

## [0.12.0] - 2026-11-30

### Added

- `benethos-mailbox-service`: `POST /v1/accounts/{account_id}/messages/summaries`
  (`get_message_summaries`) answers the summaries of up to 100 messages
  by id in one request, as a list shows them, in the order asked. An id
  that is unknown, gone or out of the caller's reach is left out. On
  IMAP the read costs one step of the pace per folder the messages lie
  in, not one per message. The right `get_message_summaries` is part of
  `mail.read`: a grant that names single operations names it to use the
  route.
- `benethos-mailbox-client`: `get_message_summaries(account_id,
  message_ids)` in both clients, a list of `MessageSummary`.
- `benethos-mailbox-common`: the group `storage`, the storage of a
  program on SQLAlchemy Core for a file of SQLite and a schema on a
  PostgreSQL server, with the extra `storage` (SQLAlchemy, Alembic) and
  the extra `postgres` (the driver of PostgreSQL). `all` brings both.
  It holds the whole layer the service stood on: the database on one
  connection, the file of SQLite and a schema on a server as its
  places, the revisions on Alembic, the export, the move and the stores
  a tool opens, each handed a `shape.Shape` that says what a program's
  database is. The service hands in its shape and keeps its tables, its
  repositories, its revisions and the old steps of its file. The group
  raises its own errors, or the subclasses a program names in
  `errors.Errors`, as the service does with its own. The lock of one
  writer, `locks`, moved from `paths` into it.
- `benethos-mailbox-agents`: the state of an agent can lie on a
  PostgreSQL server, in a database of its own per agent and instance:
  `MAILBOX_AGENTS_STORAGE=postgres` with `MAILBOX_AGENTS_DATABASE_URL`
  (`postgresql://<role>@<host>:<port>/<database>`, without a password),
  `MAILBOX_AGENTS_DATABASE_PASSWORD_FILE`, `MAILBOX_AGENTS_DATABASE_TLS`
  and `MAILBOX_AGENTS_DATABASE_CA_FILE`, as the service takes them. The
  schema of the role is made where it is missing, a second writer is
  refused. At each start a role that owns its database closes it to
  every other role and gives the read to the roles
  `MAILBOX_AGENTS_DATABASE_READERS` names, its future tables too, and
  takes it from those it no longer names. A reader the server does not
  know stops the start. `MAILBOX_AGENTS_PROMPT_RETENTION_DAYS` above zero
  does not start with it. The driver comes with the extra `postgres` of
  the agents, and their image brings it. A server that is away is
  waited for as an upstream (`StateUnavailableError`), and the health
  check fails while it is. A worker whose lock another agent still holds
  a minute after the server went away ends.
- `benethos-mailbox-agents`: `storage provision --agent <name>` prints
  what an administrator of a PostgreSQL server runs once for the
  database of an agent and instance: its role, its database, closed to
  every other role, and the roles `agents_read` and `agents_cockpit` the
  cockpit reads with. With `--apply`, `--admin-url` and
  `--admin-password-file` it runs that itself and sets the password of
  the role, hashed as SCRAM-SHA-256 before it is sent, so the agent
  starts on it. Role and database are those of
  `MAILBOX_AGENTS_DATABASE_URL`, or else `agent_<agent>_<instance>`.
- `benethos-mailbox-agents`: `storage move --agent <name>` copies the
  state file of an agent and instance into the empty database
  `MAILBOX_AGENTS_DATABASE_URL` names and compares every table on both
  sides. The file stays as it was. With `--check` it only checks that
  every value fits its column.
- `benethos-mailbox-agents`: the cockpit reads the states on the
  PostgreSQL servers `MAILBOX_AGENTS_COCKPIT_DATABASE_URLS` names, with
  the password of its role in `MAILBOX_AGENTS_COCKPIT_DATABASE_PASSWORD_FILE`:
  each database whose owner gave its read role the read, on a
  connection that only reads. A table only `PUBLIC` may read is no
  instance. A server that is away is a row with its
  reason.
- `benethos-mailbox-agents`: `status`, `paths`, `health` and `report`
  read the state on the server with `MAILBOX_AGENTS_STORAGE=postgres`
  and say where it lies: the database, its host, port and schema, never
  a password. `status` names the state file of each agent as well.
- `benethos-mailbox-agents`: the state file stands on the storage of
  `benethos-mailbox-common`, as the database of the service does. A
  state file is brought to schema 5 when its agent starts, with a copy
  kept beside it first: step 5 adds the table `meta`, and from there on
  the steps are revisions of Alembic. A reader, such as `report`,
  `status`, `health` or the cockpit, refuses a state file of an older
  schema as well as one of a newer: start the agent once first.
- `benethos-mailbox-agents`: depends on the extra `storage` of
  `benethos-mailbox-common`, which brings SQLAlchemy and Alembic, for its
  state file.
- PostgreSQL 19 as the storage of the service, beside SQLite, which
  stays the default: `MAILBOX_SERVICE_STORAGE=postgres` keeps the
  records in a schema on a PostgreSQL server, named after the role the
  service signs in as. `MAILBOX_SERVICE_DATABASE_URL`
  (`postgresql://<role>@<host>:<port>/<database>`, without a password, a
  query or a fragment) and `MAILBOX_SERVICE_DATABASE_PASSWORD_FILE` name
  it. An empty password file is refused. `MAILBOX_SERVICE_DATABASE_TLS`
  is `verify` by default: a host other than this one is reached only
  over TLS with a checked certificate and name, against
  `MAILBOX_SERVICE_DATABASE_CA_FILE` or the authorities of the system.
  `off` goes without TLS and is said at start. `serve` waits for the
  database for up to `MAILBOX_SERVICE_DATABASE_START_WAIT` seconds (30)
  while the server cannot be reached. Any other refusal ends it at once.
  A server older than PostgreSQL 19 is refused, and so are a database a
  newer version made and a second service on the same schema. The lock
  that refuses it is keyed by a random number the schema keeps, so a
  role that cannot connect to the database cannot hold it ahead. A
  second `serve` ends at once with the reason. The driver comes with
  the extra `postgres`:
  `pip install 'benethos-mailbox-service[postgres]'`. The image of the
  service has it. On SQLite nothing changes but the fixes below, which hold for a
  failure of either database.
- The compose file of `containers/production/mailbox-service` runs
  PostgreSQL 19 with the profile `postgres`, in a network without a way
  out and without a port on the host. `setup.sh` makes the role
  `mailbox` with a schema of its own, without further rights, and its
  password. `service.env.example` shows the settings.
- `storage move --to postgres|sqlite` moves the records between the
  file of SQLite and the schema on PostgreSQL that the settings name.
  The target must be empty, a running service on either side refuses
  it, and the source stays as it is. Before anything is written, every
  value is held to its column: a value that does not fit stops the move,
  with the table, the column and how many. A text that holds the
  character NUL does not fit: PostgreSQL refuses it. `--check` does only that.
  After the copy, every table is counted and compared on both sides. A
  database a move did not finish is not opened by the service.
- Backup format 3: `benethos-mailbox-service backup --format 3 FILE`
  writes the records as an export, encrypted in blocks as format 2,
  independent of the file of the database. Nothing of the records is
  written in plain on a disk: they are read twice from the same moment,
  once for the checksum and once into the backup. `backup FILE` still writes
  format 2. `backup verify` and `restore` read formats 1, 2 and 3 and
  name the format, as does the log line of a backup and a restore.
  Format 3 is read into the database block by block, with nothing of it
  in plain beside it.
- `backup FILE` on PostgreSQL writes format 3, the export of the records,
  read from one moment while the service runs. Format 2, the file of a
  SQLite database, is refused there. `backup verify` there decrypts
  nothing onto a disk: a backup of format 3 is read block by block into
  a database in memory, one of format 1 or 2 into memory whole.
- `restore FILE` on PostgreSQL reads a backup of format 3 into the
  schema of the role, which must hold no table yet, and brings it to
  the schema of this version. It refuses while the service runs on that
  schema. When it fails, it says why, and the tables it made are
  dropped again, never the schema: when they cannot be, it says so. One
  that dies half way leaves the mark of a move, and the service does not
  open that database. A backup of format 1 or 2 is refused there, with
  the two steps that take it to PostgreSQL: restore it with
  `MAILBOX_SERVICE_STORAGE=sqlite`, then move it.
- While the service cannot reach its database server, every route
  answers `503` at once with the code `service_unavailable`, one message
  and `Retry-After`, `/health` too. It tries again after a pause that
  doubles from one second to thirty, and goes on without a restart. The
  log says once that the database went away, with the cause, and once
  that it is back (`system.db_away`, `system.db_back`).
- `mailbox_storage_outages_total` in `GET /v1/metrics` counts the times
  the database went away since the start, and a fifth alert,
  `MailboxNotAnswering`, fires when there are no figures for five
  minutes: the service is gone, or cannot reach its database. A service
  whose database lock another service took while it was away stops with
  an error (`system.db_taken`), and `serve` ends with that reason. Until
  it has stopped it writes nothing more, and every route answers `503`.

- An outbox. `POST /v1/accounts/{id}/send` and
  `POST /v1/accounts/{id}/drafts/{draft_id}/send` take `outbox: true` or
  `send_at`: the mail is kept as a draft, the answer is `202` with the
  job at once, and the service sends it in the background, tried again
  for 48 hours while the provider is away
  (`MAILBOX_SERVICE_OUTBOX_RETRY_HOURS`). A send whose outcome cannot be
  told is never sent twice, and a draft changed or deleted in between is
  not sent. `GET /v1/accounts/{id}/outbox` lists the sends,
  `GET` and `DELETE /v1/accounts/{id}/outbox/{job_id}` read and cancel
  one. Webhooks hear of `message.send_failed`, `message.send_unknown`
  and `message.send_cancelled`, the audit of sends of `queued`,
  `cancelled` and `unknown` with the job in `outbox_job_id`. Without
  `outbox` and `send_at` a send is as before.
  A send whose outcome cannot be told, also one left `sending` by a
  round the service's own database broke off, is looked for in the sent
  folder at the next round. Found, it ends as `sent`, even when its
  draft is gone or cannot be deleted. A look that fails is made again
  later, never a second send. Not found, it is tried again, or it ends
  as `unknown` with `forbidden` when its user lost the right to send, or
  with `expired` when its time is up. Cancelled while it waits to be
  looked for, it ends as `unknown` with `cancelled_by_user`: its draft
  stays, and it counts against the send limit. A mail server that is
  away, or refuses the sign-in, while the draft is read makes the send
  wait for its next attempt. A send that fails in any other way goes
  into the log and holds up no send of another account, and a failure
  of the database at the start of the outbox does not stop the service.
  A send repeated with the same `Idempotency-Key` answers its job as it
  stands now.
- The outbox in `GET /v1/status` and `GET /v1/metrics`: each account
  names its sends waiting (`outbox_queued`) and those of the last 24
  hours that failed or whose outcome is unknown (`outbox_failed`,
  `outbox_unknown`, series `mailbox_account_outbox`). One of unknown
  outcome makes the account need a look. A fourth alert,
  `MailboxSendUnknown`, fires on `mailbox_outbox_unknown`.
- The UI: **Put in outbox** and **Send at** in the mail form, an
  **Outbox** page per account, reached from Drafts, to follow and cancel
  its sends, and the outcomes of the outbox on Sends.
- `benethos-mailbox-mcp`: `send_message` and `send_draft` take `outbox`
  and `send_at`, and then answer `queued` with the job instead of a
  send. Repeated, they say how the first send stands: `queued` and the
  note on waiting only while it waits, `sent` true once it went out, and
  a note that names the state otherwise. New tools `list_outbox`, whose
  note explains `copying`, and `cancel_send`.
- `benethos-mailbox-client`: `queue_message` and `queue_draft` put a
  send into the outbox and answer its job, an `OutboxEntry`.
  `list_outbox`, `get_outbox_job` and `cancel_send` read and cancel the
  jobs. `send_message` and `send_draft` are unchanged. `SendRecord`
  names the job of an attempt in `outbox_job_id`.
- The compose file of `containers/production/mailbox-agents` runs the
  cockpit with the profile `cockpit`, started by hand and never again by
  itself, on `127.0.0.1:9476` (`MAILBOX_AGENTS_COCKPIT_PORT`), beside the
  metrics on 9470 to 9475. It reads
  the volume of each agent read-only, its secret from
  `secrets/cockpit/cockpit_secret`, its settings from `cockpit/.env`.
- `benethos-mailbox-agents`: the command `cockpit`, a page of what every
  agent did, read-only and started by hand. It reads the state files in
  `MAILBOX_AGENTS_DATA_DIR` and its folders: per instance its profile,
  state, counts, decisions and open items, the newest results, and one
  message with its evidence, steps and actions. It starts only with
  `MAILBOX_AGENTS_COCKPIT_SECRET` or `MAILBOX_AGENTS_COCKPIT_SECRET_FILE`,
  which a person signs in with, failed sign-ins counted by the address
  of the connection, and serves on
  `MAILBOX_AGENTS_COCKPIT_HOST` and `MAILBOX_AGENTS_COCKPIT_PORT`
  (`127.0.0.1:9480`). Subject and sender show only with the settings of
  the mailbox service and while it answers, else the ids. It keeps one
  client of the service while it serves, and opens a new one, with the
  token read anew, when the service refuses the token. The package
  depends on `fastapi`, `jinja2` and `python-multipart` for it.
- `benethos-mailbox-agents`: the state file keeps the profile of its
  agent: `worker`, `run` and `backfill` write the stage, the accounts,
  the keyword, the poll and gateway seconds, the model alias and the
  versions when they start, so a process that reads the file from
  outside knows what it belongs to.
- `benethos-mailbox-agents`: the agent `forwarding`, an actor that
  drafts a forward of mail by its keywords and sends nothing
  (`MAILBOX_AGENTS_FORWARDING_FILE`, `forwarding.example.json`): to the
  addresses of the first rule that fits, `inline` or as an
  `attachment`, once per message and at most 20 a day. A message whose
  sender check failed, or did not pass where the rule asks for it, is
  recorded only, and none goes back to its sender. It drafts in
  `suggest` and `full`, its user needs `mail.read` and `drafts`.
  Whether a forward is drafted already is looked up in every page of the
  drafts, and asked of the service first after a draft whose answer did
  not come, so none is drafted twice. Past the 20 of a day, a forward
  that would only be recorded is still recorded. A profile `forwarding`
  in the production compose file, metrics on 9475.
- `benethos-mailbox-agents`: the action `draft_forward` of the agent
  contract, which only an actor may declare, to the addresses its
  `recipients()` names.
- `benethos-mailbox-agents`: the agent `filing`, an actor that files
  mail into folders by the keywords it carries, by a list
  (`MAILBOX_AGENTS_FILING_FILE`, `filing.example.json`): from the inbox
  to the folder of the first rule with a `move`, below it the folder of
  the first rule with a `below`, and from a folder of the owner only
  below it. A `below` may name two folders or more, such as
  `Archive/2026`. It asks no model, moves a message once and marks it
  `agent-filed`, also at the next attempt when the move went through and
  the keyword did not. A profile `filing` in the production compose
  file, metrics on 9471.
- `benethos-mailbox-agents`: the kind `Actor` beside `Classifier`, for
  an agent that acts on mail by its keywords, sees a message only as
  `Placed` and asks no model.
- `benethos-mailbox-agents`: a group of the list of `categorization` may name a
  `topic`, one line on the mail that belongs to it, and with it
  `by_topic`, `record` or `act`. For a message in the inbox that no
  sender rule settles, a model chooses among the groups with a topic,
  with a quote that must be found in the mail, or answers `none`. Its
  choice is recorded only, unless the group says `"by_topic": "act"`. A
  group may name a topic without senders, and one sender rule may stand
  in several groups that each have a topic: the model then chooses
  among them. A sender rule of one group decides as before, with no
  model call.
- `benethos-mailbox-agents`: the list of `categorization` may name
  `dimensions` in place of `groups`, such as the partner of a mail and
  its kind, run one after another. A dimension names its categories, and
  with `when` the categories of an earlier dimension it runs after. A
  category is found by its `senders`, its `topic` or a recognizer it
  names in `recognize`, and names in `then` what follows: `move` into a
  folder, `move_below` a folder below the one it goes to or lies in, and
  `keyword`. Of several moves the category of the highest `priority`
  wins. A list of `groups` is read as one dimension and keeps its
  version. Two recognizers of a list may ask the model, each once per
  message. An entry of `then` may name a `stage`, `shadow`, `suggest` or
  `full`: below the stage of the agent it is recorded only.
  `"on": {"arrival": "folders"}` takes up mail that arrives in a
  folder without a role as well, such as one a rule of the mail server
  files into: it is not moved out of it, only below it by `move_below`.
  `report` names each dimension and what became of the mail of each
  category: moved, recorded, held, displaced by priority, keyword set or
  recorded, only sorted.
- `benethos-mailbox-agents`: spans over OpenTelemetry. With
  `MAILBOX_AGENTS_OTLP_ENDPOINT` set, each agent exports a span per
  message, below it the decision with a span per dimension of `categorization`,
  and a span per action, over OTLP and HTTP to `<endpoint>/v1/traces`: a
  collector, Tempo or Langfuse. `MAILBOX_AGENTS_OTLP_HEADERS_FILE` names a
  file of headers such as a key, never logged. A span holds ids, states,
  codes and counts, never anything of a mail, nor the name of a category,
  a keyword or a folder of a list. Unset, nothing is exported. An
  `http://` endpoint on another machine is refused unless
  `MAILBOX_AGENTS_OTLP_ALLOW_HTTP` is set. The export takes no proxy and
  no bundle of authorities from the environment, as the client and the
  gateway take none. New dependencies
  `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http` and
  `requests`.
- `benethos-mailbox-agents`: `MAILBOX_AGENTS_INSTANCE` runs one of
  several processes of one agent, each with settings and a list of its
  own. An instance keeps its state file as `<agent>-<instance>.db`, sets
  the agent's keyword with `-<instance>` after it by default, and is
  named `<agent>/<instance>` in the log, `status` and `report`, its
  metrics with the label `instance`. Unset, everything stays as it was.
- `benethos-mailbox-agents`: a category of `categorization` may name `keywords`:
  it holds for a message that carries all of them, set by an earlier
  instance or by a person, found by code without a model. A list with
  `"mark_done": true` sets the agent's keyword after every decision,
  `none` included, as a sign for a later instance that this one is done.
- `benethos-mailbox-agents`: a list of `categorization` may wait for keywords,
  `"on": {"keywords": ["agent-partner-*"]}`, beside or in place of the
  arrival: a message given such a keyword, by an earlier instance or by
  a person, is decided again. What code decides is worked out anew, what
  the model answered is taken as stored, with no new call. A move is
  taken once, a keyword already there not again. A list that waits for
  a keyword it sets itself is refused. `backfill`, and the backfill after
  an expired feed, take up the mail such an instance waits for when it
  carries the keywords already.
- `benethos-mailbox-agents`: the command `check --agent categorization
  partner=partner.json bookkeeping=bookkeeping.json ...` reads the lists of several
  instances together and names each circle of lists that set each other
  off, also one closed with a list's own keyword after a `move_below`,
  exit code 1, else 0.
- The live setup of the agents: three example lists of instances of
  `categorization` that hand a message on, in `containers/live/mailbox-agents/chain/`.
- `benethos-mailbox-agents`: the recognizer `invoice` of `categorization`. A
  category with `"recognize": "invoice"` holds for an invoice, asked of
  the model with a copy of the prompt `v5` of `invoices`, the near miss
  of one that is not in the details. A category the model chose this
  way may name `by_topic` as one with a topic does.
- `benethos-mailbox-agents`: `eval --agent categorization --recognizer invoice`
  scores the recognizer alone, its rules beside the model, in the space
  of `invoices`: the gold set of `invoices` serves unchanged. The report
  names the recognizer in its file name.
- The live checks of the agents: `live/mailbox-agents/chain.py` runs the
  three example instances of `categorization` on the test account and puts the
  mail back, and the example list `bookkeeping` asks the recognizer `invoice`.
- `benethos-mailbox-agents`: an entrance for peers over A2A. With
  `MAILBOX_AGENTS_A2A_PORT` and a token (`MAILBOX_AGENTS_A2A_TOKEN` or
  `_FILE`) the worker serves the skill `classify`: another agent, or the
  A2A gateway of LiteLLM, sends the ids of a message and is told the
  categories of the agent's decision and whether a quote backs each,
  never anything of the mail. It acts on nothing and stores no decision.
  Only `categorization`, whose fields are categories of its list, tells
  the fields of a decision, `inquiries` the label alone. A message of an
  account outside `MAILBOX_AGENTS_ACCOUNTS`, or in the trash, junk,
  spam, drafts or sent mail, is refused with `message_refused` before
  anything is read. Its model calls count against the agent's limit per
  day, and those for one message against its limit per message: asked
  again, the peer is told `limit_reached` until the next day. A2A 1.0 and 0.3 on
  one endpoint, the agent card at `/.well-known/agent-card.json`, every
  request with `Authorization: Bearer`. Off unless the port is set. It
  listens on `MAILBOX_AGENTS_A2A_HOST`, `127.0.0.1` when unset, and the
  agent card names `MAILBOX_AGENTS_A2A_URL` as its address. New
  dependencies `a2a-sdk[http-server]` and `uvicorn`.
- The live setup of the agents runs Jaeger, Prometheus and Grafana, on
  127.0.0.1 only. The `agent.env` it makes sends the agents' spans to
  Jaeger and opens the metrics of a worker at port 38900 for
  Prometheus. Grafana shows the metrics in a dashboard of the agents.
- The live checks of the agents: `live/mailbox-agents/peers.py` asks the
  entrance for peers over A2A directly and through the A2A gateway of
  LiteLLM in the live setup, which it enters the agent in and deletes it
  from again. It changes no mail.
- `benethos-mailbox-service`: Gmail accounts keep keywords. A keyword is
  a label below the label `Keywords`, such as `Keywords/invoice`, made
  with the first keyword that needs it and shown in Gmail beside the
  mail. A Gmail account names the capability `keywords`, and
  `keywords`, `add_keywords` and `remove_keywords` work as on the other
  accounts that keep them. Keywords compare without case, a new one takes
  the spelling of a label there is. A move keeps them. A keyword that
  ends in white space answers `400`, since Gmail would cut it off. A
  note a server keeps for itself, such as `$MDNSent`, given as a keyword
  changes nothing and succeeds, as on IMAP. Marks stay as they were:
  Gmail writes none.

### Changed

- `benethos-mailbox-mcp`: the descriptions of the tools and of their
  parameters start with what each tool does, name the right a changing
  tool needs, the tool to use instead, and the limits and failures a
  caller has to plan for. No tool, name or behaviour changes.
- `benethos-mailbox-mcp`: the output schemas of the tools describe the
  fields whose name does not carry their meaning, such as `next_cursor`,
  `sender_check`, `can` and the state of a send.
- `benethos-mailbox-agents`: the command `report` asks the mailbox
  service for each message alone, no longer for the list of the
  account's folders as well, which it did not show.
- `benethos-mailbox-agents`: the command `report`, and the cockpit's page
  of an instance, read the subjects and senders of all their rows with
  `get_message_summaries`, one request per account and per 100 rows. The
  command did one request per row before. Both call the service of their
  own version: a service without the route shows the rows without
  subject and sender.
- `benethos-mailbox-service`: on Gmail the label `Keywords` and the
  labels below it are no folders any more. A label of that name a
  person made before leaves the list of folders and the `folder_ids` of
  its mail, and its labels below it are read as keywords. A folder
  named `Keywords` at the top answers `400`.
- `benethos-mailbox-service`: a move to the role `archive`
  (`folder_ids: ["archive"]`) on an account without an archive folder
  goes to the server's own folder of the role `all`, where it has one,
  such as Gmail's All Mail: the message leaves every other folder, which
  is archiving there. It answered `501` before. Where the service only
  emulates `all`, and for `add_folder_ids`, `remove_folder_ids`, a list
  of `archive` and a folder made in it, `archive` still answers `501`.
- `benethos-mailbox-service`: the first sync pass after a start asks
  the server of every account what it can do. An account stored by an
  older version names what the new version can do, such as `keywords`
  on Gmail, without a verification.

- `benethos-mailbox-service`: on PostgreSQL the service closes its
  database to every other role at each start, where its role owns the
  database: `CONNECT` and `TEMPORARY` are taken from `PUBLIC`, so
  another role does not get into that database. Where its role
  does not own the database and no administrator closed it, each start
  warns (`system.db_open`). The `setup.sh` of the production
  compose file closes the database of a new installation.
- `benethos-mailbox-agents`: every agent is a classifier, a subclass
  of `Classifier`, which reads a message and answers a question about
  it, or an actor, a subclass of `Actor`. An agent of its own is one of
  the two: the registry refuses one built on `Agent` alone.
- `benethos-mailbox-agents`: the middle stage is called `suggest`:
  `MAILBOX_AGENTS_STAGE=suggest`. It does what `keyword` did, and
  `keyword` is still taken and read as `suggest`.
- A link to an attachment holds while the service cannot reach its
  database: its route answers `503` with `Retry-After`, and the attempt
  does not count against the address that asks.
- The service keeps its records through SQLAlchemy Core, still in
  SQLite, and takes the steps of its schema from schema 26 on as
  revisions of Alembic. The database gets a table `alembic_version`.
  The service depends on `sqlalchemy` and `alembic`, and on the extra
  `storage` of `benethos-mailbox-common`.
- The images of the service, the MCP server and the agents install
  httpx 0.29.0, uvicorn 0.55.0 and platformdirs 4.14.9 from the
  lockfile, the service image also publicsuffixlist 1.1.2.20261130,
  the MCP server's image httpx2 and httpcore2 2.17.0, the agents' image
  a2a-sdk 1.4.0 and json-rpc 1.15.2. uvicorn 0.55.0 writes the path of
  an access line as the client sent it, percent-encoded as well.
- The images build with uv 0.13.10.
- The database moves to schema 26. The index of messages and the links
  of threads keep their order in a column of their own and are built
  anew for it: the first start after the update needs free disk space
  of the size of the index once.
- Before the step to schema 26 the service keeps a copy of the
  database beside it, `<file>.before-schema-26-<time>`, and names it in
  the start log. Without room for the copy the database stays as it is
  and the service does not start. The copy is never removed by the
  service: delete it once the update runs and a new backup is taken.
- `benethos-mailbox-agents`: the agent `sorting` is named
  `categorization`. To move over:
  - `--agent sorting` becomes `--agent categorization`, and so does the
    service of the compose file.
  - `MAILBOX_AGENTS_SORTING_FILE` becomes
    `MAILBOX_AGENTS_CATEGORIZATION_FILE`. The old setting is no longer read.
  - The state file `sorting.db` becomes `categorization.db`, with an
    instance `sorting-<instance>.db` becomes
    `categorization-<instance>.db`. Rename it: the agent does not start
    beside a state file of its former name, and `status` names one.
  - The default keyword `agent-sorted` becomes `agent-categorized`, with
    an instance `agent-categorized-<instance>`. To keep marking with the
    old one, set `MAILBOX_AGENTS_KEYWORD=agent-sorted`, and change a list
    that waits for the sign of an instance.
  - Its metrics, log lines and reports name `categorization`, and its
    reports go to `reports/mailbox-agents/categorization/`.
- `benethos-mailbox-agents`: `categorization` is version 3 and stores its
  decision under the version `v1-list-` and the digest of its list, so
  every message is decided anew. Run it in `shadow` again before a
  higher stage. A list of `groups` keeps its digest from version 2.
- `benethos-mailbox-agents`: the runtime sets and takes off a keyword an
  agent names in its configuration, not only its own: for `categorization` the
  keywords of its list, each `agent-` and lower case letters, digits and
  dashes. Any other keyword is refused as before.
- The live setup of the agents: its list of `categorization` names two
  dimensions, the second by sender alone setting the keyword
  `agent-billing`, and `live/mailbox-agents/categorization.py` checks it and takes
  it off again.
- `benethos-mailbox-agents`: `categorization` needs the gateway settings once a
  group of its list has a topic. A list without a topic runs without a
  gateway, as before.

### Fixed

- `benethos-mailbox-service`: a message id that is empty, `.` or `..`
  names nothing on a Microsoft or Gmail account. It is answered as an
  id that is not there: `404` for one message, `not_found` for its item
  in a batch, left out of the summaries by id. Before, on Microsoft
  such an id could make the request reach another path of Graph.
- `benethos-mailbox-service`: on IMAP, a folder another program renamed
  or deleted no longer makes a thread or a read of summaries by id
  answer `404`. The messages of the other folders come as before, and
  those of a renamed folder are found again after one sync pass.
- `benethos-mailbox-agents`: an answer `501 not_supported` of the
  mailbox service, what an account cannot do, such as a keyword on
  POP3 or a draft without a drafts folder, is a refusal of that action.
  Before, it counted as the service away, ended the pass and came again
  with every message.
- `benethos-mailbox-agents`: a keyword with half of a surrogate pair,
  which cannot be written as UTF-8, is read with U+FFFD in its place,
  as every other text of a mail. Before, it ended the worker when the
  state file was written, again after each start.
- `benethos-mailbox-agents`: the backfill after an expired feed takes
  up a message the agent skipped before, such as one given a keyword an
  actor waits for while the feed expired. Before, it stayed `skipped`.
- The agents refuse a mailbox service at `http://` on another machine
  naming their own settings, `MAILBOX_AGENTS_SERVICE_URL` and
  `MAILBOX_AGENTS_SERVICE_ALLOW_HTTP`, not those of the client.
- `restore` and `backup verify` refuse a backup whose manifest holds a
  field of the wrong type, such as the schema as a text, with a message
  instead of a traceback.
- A webhook whose record cannot be read for a failure of the service's
  own database is no longer passed over as removed: the round fails, and
  the next one posts.
- A failure of the service's own database while an account is watched
  no longer stops the service: the watcher waits and goes on, and a line
  about the account that cannot be read falls away.
- A background loop that meets the database away no longer writes an
  error each round, every few seconds: the log says it once, and the
  loop waits until the database is tried again.
- A failure of the service's own database no longer signs anyone out of
  the UI. The page says the service is not available, and the session
  stays.
- A direct send whose connection broke while the server took the
  message is recorded in the audit of sends as `unknown`, not as
  `failed`, and counts against `max_sends_per_day` as a send that went
  out does. Before, a client that tried again after the `502` could
  send past the limit.
- Gmail: a folder name with white space at its end answers `400`, as a
  keyword does. Gmail cut it off, so the folder was answered with one
  name and listed with another, and `Keywords ` made a folder that never
  showed.
- `GET /v1/accounts/{id}/messages/{message_id}/attachments/{attachment_id}`
  and a link to an attachment name the charset of a text attachment in
  `Content-Type`, as its part names it, and no charset where it names
  none. Before, every text was said to be UTF-8, so a text in
  ISO-8859-1 read with broken characters, in the MCP server as well.
- `benethos-mailbox-client`: `get_attachment` takes a charset such as
  `undefined` or `idna`, which decodes no text, as none. Before, it
  raised a `UnicodeError` instead of answering.

### Removed

- `benethos-mailbox-agents`: the agent `invoices`. Its question is the
  recognizer `invoice` of `categorization`. To move over, run two
  instances of `categorization` after the example lists `bookkeeping` and
  `filing`: `bookkeeping` recognises an invoice and sets `agent-invoice`,
  `filing` files it with `move_below` for what `INVOICES_SUBFOLDER` did
  and a `move` for what `INVOICES_INBOX_FOLDER` did. Name `agent-invoice`
  in the `keywords` of a category, so mail `invoices` marked is taken up
  as an invoice. `MAILBOX_AGENTS_INVOICES_FOLDERS`, `_SUBFOLDER` and
  `_INBOX_FOLDER` are no longer read. The state file `invoices.db` stays
  and nothing reads it: its open items are not carried over, and an
  invoice moved by hand is no longer followed. The table in
  `docs/mailbox-agents/concept/categorization-chain.md`, section "From
  invoices", maps each setting. The compose files of the agents have no
  service `invoices` any more.

### Security

- `benethos-mailbox-mcp`: a mail cannot close the marker around its
  content with a tag spelled with spaces, invisible characters or the
  look-alike brackets and slashes of other scripts. Such a tag is
  defused as the plain one was.
- `benethos-mailbox-mcp`: `get_attachment` hands an image to the model
  only when its header reads as an image of the type the sender named,
  with no side over 8000 pixels. Any other comes by name, type and
  size, as an image over 5 MiB does. Before, bytes that were no image,
  or a header naming a huge picture, went to the model, whose API
  refuses them, and a client that keeps the result failed on every
  turn after.
- `benethos-mailbox-client`: `request` refuses a path that does not
  start with one `/` with a `ConfigurationError`. Before, an address of
  another host went there with the token, over `http://` as well.
- `benethos-mailbox-service`: `GET /v1/accounts/{account_id}/server-names`
  needs the right `list_server_names` as well as `update_account`, in the
  API and on the account's page of the UI. Before, `update_account` alone
  was enough, also for a grant that left `list_server_names` out.
- `benethos-mailbox-service`: the access log masks the secret of a link
  also when the client sends its path percent-encoded, such as
  `/v1/l%69nks/...`. uvicorn 0.55 logs the path as the client sent it,
  and such a line named the secret.

## [0.11.1] - 2026-11-24

### Changed

- The images build on the build of `python:3.15-slim` from 2026-11-24,
  still Python 3.15.2. It brings the Debian updates of OpenSSL 3.5.9,
  glibc and zlib.

## [0.11.0] - 2026-11-23

### Added

- The MCP server reads its tokens from files as well:
  `MAILBOX_SERVICE_TOKEN_FILE` and `MAILBOX_MCP_BEARER_TOKEN_FILE`, each
  in place of its token, never beside it. A file that cannot be read or
  holds no token stops the start. The example of the MCP server
  instances in production hands both to each instance as container
  secrets. A block that reads them through `env_file`, as up to 0.10.0,
  keeps working.
- `benethos-mailbox-agents`, small AI agents that work on a mailbox
  through the client, released with the other packages from now on and
  still alpha. Up to 0.2.0 they had a repository and a changelog of their
  own, benethos-hub/mailbox-agents. They take the client of the same
  version.
- `benethos-mailbox-common`: `paths.folders.program_folders` finds the
  folders of a program as the service and the agents do,
  `paths.locks.exclusive_lock` holds one writer per file across
  processes, and `settings.files.Names` reads a list of names between
  commas.

### Changed

- `benethos-mailbox-client`: `endpoints.request` names its second
  parameter `path`, as `MailboxClient.request` and
  `SyncMailboxClient.request` do, which now send it as every other
  method sends its endpoint. A call that named it `where=` names it
  `path=`. A call by position works as before.
- `benethos-mailbox-mcp` writes the lines of a library from `WARNING` on
  only, whatever `MAILBOX_MCP_LOG_LEVEL` says, as the agents do. The
  level sets its own lines. The lines of uvicorn stay. Before, at
  `DEBUG` every library wrote its debug lines. `benethos-mailbox-common`:
  `lines.to_stream` sets up the log of a program.
- `benethos-mailbox-agents`: `mailbox_agents_step_failures_total` also
  counts an update that could not be observed and a message whose fetch
  stayed stuck while the service was away. Before, both were logged as a
  failed step and not counted.
- `benethos-mailbox-mcp` counts a relative `MAILBOX_SERVICE_TOKEN_FILE`
  or `MAILBOX_MCP_BEARER_TOKEN_FILE` from the folder of the settings
  file, when the file was named or is the one of the operating system,
  as the service and the agents count their paths. Before, it counted
  from the working directory.
- `sender_check` counts several entries under the receiving server's
  name when they come to the same result. Some servers write two for
  each mail, which made the result `unknown` (`several_entries`) for
  their mail. Entries that disagree still make it `unknown`.
- The compose files name the port on the host `MAILBOX_SERVICE_HOST_PORT`,
  and in development `MAILBOX_MCP_HOST_PORT`. `MAILBOX_SERVICE_PORT` and
  `MAILBOX_MCP_PORT` are the ports the service and the MCP server listen
  on in their containers. The production compose file still reads
  `MAILBOX_SERVICE_PORT` from `.env` when the new name is not set, for
  one release.
- **Breaking:** `benethos-mailbox-agents` take the mailbox service of
  their own version: before 1.0 the same minor version, such as the
  service 0.10.x for the agents 0.10.x, from 1.0 the same major version
  and no older minor version. Any other service ends a command with exit
  code 2, as before, with a message that says to run the agents of the
  service's version. The list of tested lines and `COMPATIBILITY.md` are
  gone. `status` says whether the service matches.
- `benethos-mailbox-agents`: the live setup builds the mailbox service
  from the checkout. `MAILBOX_LIVE_SERVICE=published` with
  `MAILBOX_VERSION` pulls a published release instead.
- `benethos-mailbox-agents`: `report` says when the summary at its end
  counts only part of the messages: a line before it names how many of
  how many it counts and the `--limit` that counts all. Before, the 50
  newest looked like every message, and an invoice outside them was
  missing from the senders without a word.
- `benethos-mailbox-service` and `benethos-mailbox-mcp`: `NO_COLOR` set
  but empty no longer turns off the colours of the log at a terminal, as
  no-color.org has it. `benethos-mailbox-common`: `colours_wanted` takes
  the stream to write to, stderr when none is given.
- `benethos-mailbox-agents` take `benethos-mailbox-common[paths,settings]` of
  their own version.
- `benethos-mailbox-agents` write a secret of their settings as `***` in
  an error and a line of the log, as the service and the MCP server do.
  Before, they wrote `[redacted]`.
- `benethos-mailbox-agents` read a mail whose text part is missing or
  holds white space only by the visible text of its HTML part, as the
  mail page and the MCP server do. Before, such a mail reached an agent
  with an empty text: `invoices`, `inquiries` and `awaiting_reply` found
  no quote in it and their decision was refused. `invoices` is now
  version 6 with prompt `v5`, `inquiries` version 2 with prompt `v4` and
  `awaiting_reply` version 2 with prompt `v2`, the prompts unchanged, so
  every message is decided anew. Run each in `shadow` again before a
  higher stage.
- `benethos-mailbox-agents` find their settings and keep their state
  files as the service does. In this repository the state files go to
  `data/benethos-mailbox-agents/`. A settings file named by `--env-file`
  or the new `MAILBOX_AGENTS_ENV_FILE` keeps them beside it, and a
  relative path in it counts from its folder. Installed alone, the
  agents use the folders of the operating system. Before, they went to
  `data/` below whatever folder a command started in. A state file still
  at `data/<agent>.db` stops a command that writes it, which names both
  places: move it, or set `MAILBOX_AGENTS_DATA_DIR` to its folder.
  Containers set the folder and are not touched.
- `benethos-mailbox-agents`: `eval` without `--reports` writes its
  report to `reports/mailbox-agents/` in the layout of the repository,
  and else to `reports/` in the data folder. Before, it wrote to
  `reports/` below the working directory.
- The compose files of the agents take the host port of each agent's
  metrics as `MAILBOX_AGENTS_<AGENT>_METRICS_PORT`, such as
  `MAILBOX_AGENTS_INVOICES_METRICS_PORT`, in place of
  `INVOICES_METRICS_PORT`, so every setting of Mailbox starts with
  `MAILBOX_`.
- The compose file of the agents takes the version of its image as
  `MAILBOX_VERSION`, as the service's does, in place of
  `MAILBOX_AGENTS_VERSION`.

### Fixed

- A batch that moves into the trash only messages the grants do not
  reach answers `404` for each message, as `PATCH` does for one. Before,
  a caller without `delete_message` got `403` for the whole batch.
- A Gmail draft that was stored but cannot be read back answers `502`,
  as with IMAP and JMAP. Before, it answered `404`, though the draft
  was there.
- A list of a JMAP account shows an address on an internationalised
  domain in Unicode, as the opened message does. Before, it could show
  the punycode (`xn--`).
- `benethos-mailbox-service` reads a client secret, and
  `benethos-mailbox-mcp` a token, from a file that starts with the mark
  of UTF-8, as PowerShell 5.1 writes one with `Out-File -Encoding utf8`.
  Before, the mark stayed in front of the secret. `benethos-mailbox-common`: `files.secret_file`.
- `benethos-mailbox-agents` read the folders of an account anew in
  every pass. Where a renamed folder keeps its id, a worker named it by
  its old path until it started again.
- `benethos-mailbox-agents`: `awaiting_reply` no longer asks the service
  about an item on every tick for good. An item closed by a reply whose
  sent message was deleted or put into the trash, junk or spam before
  the tick took its keyword off, and an item due whose message lies
  there, each came back with a request and a failure counted every 15
  minutes. The keyword now counts as gone with the message, and the item
  due closes as `discarded`. An action on a message in the trash, junk
  or spam is no longer counted as a failure.
- `benethos-mailbox-agents`: after the change feed answered
  `410 changes_expired`, the agents look at each open item again. Before,
  the backfill took up only new messages, and an update in the gap was
  lost: an invoice marked in the inbox and moved into a folder `invoices`
  looks in was never filed, and a keyword taken off for `awaiting_reply`
  went unseen.
- The mail page of the configuration UI and the MCP server show the text
  of the HTML part of a mail whose text part holds white space only.
  Before, the page showed nothing and the MCP server an empty body.
  `benethos-mailbox-common`: `plaintext.mail_text` gives the text of a
  mail as both read it.
- `benethos-mailbox-service` no longer stops when the server of an
  account with push fails to answer for days. After about 1025 failed
  watches in a row the pause before the next attempt became too large a
  number, and the error ended the service. The pause an unreachable
  server gets had the same fault and then no longer held requests back.
  `benethos-mailbox-common`:
  `pauses.doubled` gives a pause that doubles up to a ceiling.
- `benethos-mailbox-mcp` over streamable HTTP ends a stream a client
  holds open cleanly when it stops. Before, the client saw an answer cut
  off, and the log named `ASGI callable returned without completing
  response`. The image and the lockfile take sse-starlette 3.7.1.

### Security

- **Breaking:** `benethos-mailbox-agents` refuse a
  `MAILBOX_AGENTS_GATEWAY_URL` with a user or a password in it, as the
  client refuses one in `MAILBOX_SERVICE_URL`. The address is named in
  errors, and a password in it would be named with it.
- `benethos-mailbox-service`: a setting that does not validate is named
  with its rule on one line, as `error: wrong settings: NAME: rule`.
  Before, every command printed the error of pydantic, with the settings
  as given: a client secret set without its client id was printed to
  stderr, and in a container to its log. `benethos-mailbox-common`:
  `files.problems` and `files.env_name` name a wrong setting without
  what was given. `benethos-mailbox-mcp` no longer names the value of a
  wrong setting either: it left out only a setting with `TOKEN` in its
  name.
- `benethos-mailbox-agents`: a sender pattern of `sorting` is matched in
  time linear in the length of the address. Before, a pattern of several
  `*` took time that grew with a power of that length, and a mail from a
  long address that did not match held the worker for seconds to
  minutes.
- `benethos-mailbox-agents`: a model call kept under
  `MAILBOX_AGENTS_PROMPT_RETENTION_DAYS` is overwritten when it is
  deleted after that time. Before, the text of its mail stayed readable
  in the free space of the state file and its write-ahead log.
- `benethos-mailbox-service`: a line of its log writes the control
  characters U+0080 to U+009F, the marks that turn the direction of the
  text and a lone surrogate as their escapes, as it wrote line breaks
  already. Before, a name an account or a client chose could hold a
  command for the terminal that showed the log, turn the line around,
  or make the log drop the line.

## [0.10.0] - 2026-11-22

### Added

- `GET /v1/metrics` hands the state of the sync worker, of every account
  and of the webhooks to Prometheus, in its text format. It needs the
  new right `get_metrics` of the service, in the group `metrics`, and
  names an account by its id and provider, never by its address.
  `MAILBOX_SERVICE_METRICS=false` switches it off. The service now needs
  `prometheus-client`.
- `benethos-mailbox-service alert-rules` prints three alerts on the
  figures of `GET /v1/metrics`, a file for `rule_files` of Prometheus.
  They come with the service, so they match the figures of its version.
- `benethos-mailbox-client`: `get_metrics()` of both clients answers
  the figures of `GET /v1/metrics` as text.
- `MAILBOX_SERVICE_LOG_FORMAT=json` writes each line of the service's
  log as one JSON object, for a log collector: `time`, `level`,
  `source`, `message`, `traceback` where there is one, and for a
  request `method`, `path`, `status` and `client`. `text` stays the
  default. The log page shows text either way.
- `benethos-mailbox-common`: `log.lines.Json` writes each line of a log
  as one JSON object, a noted secret masked in each field, with the
  fields a program adds through `fields_of`.

### Changed

- Should the sync worker or the delivery of webhooks end with an error,
  the service stops, closes its connections, and `serve` ends with
  exit code 1, so a supervisor starts it anew. Until now it went on
  answering requests and `/health` without syncing or delivering. A
  worker switched off with `MAILBOX_SERVICE_SYNC_INTERVAL=0` stops
  nothing.
- The service image installs publicsuffixlist 1.1.2.20261122 from the
  lockfile.
- The files to run the published images moved to
  `containers/production/mailbox-service/`, the development compose file
  to `containers/development/mailbox-service/`: the download loop of
  its README fetches from there. The documents moved into a folder per
  package under `docs/`, `openapi.json` to `docs/mailbox-service/`.

## [0.9.0] - 2026-11-21

### Added

- `benethos-mailbox-common`: `benethos_mailbox_common.log.redact.forget()`
  forgets every noted secret, for tests.

### Changed

- The four packages name their README as `Documentation` on PyPI, beside
  `Homepage`.
- The descriptions of the client, the MCP server and the common package
  name the service as PyPI has it, `benethos-mailbox-service`. So do the
  MCP Registry entry, the Claude Desktop extension and the descriptions
  of the two images.
- The images install platformdirs 4.14.8 from the lockfile, the service
  image publicsuffixlist 1.1.2.20261120. platformdirs checks
  the folders it creates and their parents more strictly on Unix. The
  service and the MCP server only look up their folders with it, and
  the folders they name stay the same.
- Both images install certifi 2026.11.20. It drops five root
  certificates Mozilla removed: Buypass Class 2 and Class 3, Certigna,
  and QuoVadis Root CA 1 G3 and 3 G3. The client uses it for HTTPS, so
  the MCP server no longer trusts a service whose certificate chains
  only to one of them. The service checks certificates against the
  CAs of the system.

### Fixed

- On IMAP accounts, a folder made, given a message and renamed before
  the next sync left the message's id answering `404` for good, and the
  sync gave the message a new id. The sync now also reads a folder that
  is gone when messages are still known in it, and the message keeps its
  id.

- A message listed while a sync pass ran keeps its id. Before, the pass
  could drop it, and the change feed told a creation and a deletion for
  it.

### Security

- **Breaking:** a change no longer puts a message into the drafts
  folder: it answers `400`, as it did on Gmail accounts. Before, a
  message moved there could be deleted for good with `delete_draft`, or
  sent with `send_draft`, without `delete_message_permanent`.

- A token narrowed to folders no longer learns from a message change
  whether a folder outside its reach exists.

- A token narrowed to folders can no longer take a message out of a
  folder it does not reach by replacing its folders: that answers
  `403`. `add_folder_ids` and `remove_folder_ids` work as before.

- A message marked as a draft whose reference header holds free text in
  place of a message id names no `reference`. Before, a foreign mail
  could put a line of its own there, which the MCP server showed outside
  the mail's content.

## [0.8.0] - 2026-11-19

### Added

- Each message carries `sender_check`: what the account's receiving
  server stated about the domain in `from`, read from its
  Authentication-Results entry. `result` is `pass`, `fail` or `unknown`,
  with `domain`, `matches_from`, `method` and, for `unknown`, a
  `reason`. It is a fact about the sender's domain, never about the
  content. The account's capability `sender_check` says whether it can
  be other than `unknown`. `benethos-mailbox-client`: the record
  `SenderCheck` and `MessageSummary.sender_check`.
- IMAP, POP3 and JMAP accounts take `settings.authserv_id`: the name of
  the receiving server as it stands at the start of its
  Authentication-Results entries, several with commas, a leading dot for
  every host below a domain. Without it the sender check stays unknown.
  Gmail and Microsoft accounts need no setting: they read the entry of
  `mx.google.com` and of `mx.microsoft.com`.
- The MCP server shows `sender_check`: each summary carries its
  `result`, with `domain` and `reason` where set, and `get_message` and
  `get_thread` name it in a line before the sender's content. The
  server's instructions, the note of a list and the descriptions of
  these tools say what it means: the receiving server's statement about
  the domain in `from`, never about the content.
- The configuration UI shows the sender check beside the sender of a
  message, and `check failed` in lists. The account page of an IMAP,
  POP3 or JMAP account shows, when asked, the names receiving servers
  wrote into its newest ten mails, each with how many mails carry it
  and in how many it is on top.
- `GET /v1/accounts/{account_id}/server-names`, operation
  `list_server_names` in `accounts.manage`, lists the names receiving
  servers wrote into the newest ten mails of an IMAP, POP3 or JMAP
  account's inbox, for choosing `settings.authserv_id`. `mails` says
  how many were read, and each name how many of them carry it
  (`count`) and in how many it is the topmost entry (`top`), those most
  often on top first. It needs `update_account`, and a Gmail or
  Microsoft account answers none. `benethos-mailbox-client`: the
  records `ServerName` and `ServerNameList` and `list_server_names` in
  both clients.
- Passkeys as a second method of the second factor of the UI sign-in,
  beside authenticator apps (TOTP). A person adds them on the page
  Second factor, and after the password a passkey signs in as a code
  does. A passkey also stands in for a code wherever one is asked:
  adding or removing a device, new recovery codes, the recovery key.
  The recovery codes and the step after the password are shared. A
  browser makes passkeys for a service at a name over HTTPS or at
  localhost, not at an address alone. The audit names
  `users.passkey_added`, `users.passkey_renamed` and
  `users.passkey_removed`, and a sign-in `password+passkey`. The
  database moves to schema 23.
- `benethos-mailbox-client`: `message_body` takes a recipient as an
  `Address` record too, beside the pair of email and name.
- `get_second_factor` answers a user's `passkeys` beside `totp`, each
  with id, name, `created_at` and `last_used_at`, never a key.
  `DELETE /v1/users/{user_id}/second-factor/passkeys/{passkey_id}`,
  operation `remove_passkey` in `users.manage`, removes one, as
  `remove_totp_device` removes an authenticator app.
- `benethos-mailbox-client`: `SecondFactor.passkeys`, a tuple of
  `Passkey`, empty from a service without passkeys, and
  `remove_passkey` in both clients.

### Changed

- Changing the own password in the configuration UI asks for the
  second factor as well, for a user with one. The forced change after
  the sign-in asks for none: the sign-in asked for it a moment before.
- The configuration UI asks for the second factor one method at a
  time: a passkey, else a code of an authenticator app, else a
  recovery code, with "Try another way" to the others. This holds for
  the code page after the password and for each step that asks for the
  second factor. Adding a device or a passkey, new recovery codes and
  the recovery key ask in a dialog.
- The pages of the second factor are clearer: the step is a named
  group, a refused dialog opens again with its reason, a wrong code
  shows its field first again, the browser's answer about a passkey
  shows as a notice, and the page says at its top whether the second
  factor is on.
- The MCP server's tools that answer JSON name its fields in their
  output schema: `list_accounts`, `list_folders`, `search_messages`,
  `whats_new`, `update_messages`, `create_folder`, `update_folder`,
  `list_drafts`, `create_draft`, `update_draft`, `send_message` and
  `send_draft`. Each schema said "an object" before. The answers
  themselves are unchanged: a key without a value is still left out.
- **Breaking:** the cursor of a list of messages, drafts or threads,
  and of the list across accounts, carries a seal of the service. A
  cursor made up or changed is refused with `400 bad_request`, "invalid
  cursor", and so is one from before the service started last: its list
  starts again.
- **Breaking:** `benethos-mailbox-common`: `mail.marks.Mark` has no
  field `icon`. A mark is its keyword, its word and whether it shows.
  The configuration UI picks its icons itself.
- **Breaking:** a folder named in a message change, or as the parent of
  a folder, must be one the account lists, by id or role. Any other name
  answers `404`, as it did on Gmail and JMAP accounts. On Microsoft
  accounts Graph's well-known folder names no longer pass: use the role,
  such as `trash`.
- The images install platformdirs 4.14.7 and pydantic 2.14.4 from the
  lockfile, the service image fastapi 0.165.0, annotated-doc 0.0.7,
  imapclient 4.3.0 and publicsuffixlist 1.1.2.20261118. imapclient 4.3.0
  refuses NUL, CR and LF in every IMAP command, also in those it hands
  to imaplib. The service already
  refuses them in folder names, keywords and search text.
- The UI ships htmx 4.0.2 instead of 4.0.1. It fixes swaps in Chrome 124
  to 145.

### Fixed

- The change feed and the webhooks no longer report a new message
  twice, once under an id that answered `404`. It happened on an IMAP
  or POP3 account where a list named the message while a sync pass
  read it.
- A list of messages no longer answers `500` where a message on its
  page was moved or deleted while the list read the header of a new
  one.
- A message another mail program moved keeps its id also where a list
  reads its new folder before the service synced. Before, the list
  gave it a new id, the old one answered `404`, and the feed reported
  a `message.created` and a `message.deleted`. Such a list now syncs
  the account once first. The database moves to schema 24.
- `update_folder` on an IMAP account answered `502 provider_error`
  although the server had renamed the folder, where the server moves
  the subscription along itself, as Stalwart does.
- A message moved or deleted through the API while the service syncs the
  account keeps its id. Before, a sync pass that read the folders around
  the move could drop the id, which then answered `404` and came back as
  a new message, or give the old place a new id that answered `404`.
  The feed reported a `message.deleted` and a `message.created` for it.
- A draft replaced through the API while the service syncs the account
  keeps its id, and a draft deleted is gone at once. A sync pass that
  read the drafts folder between the server's answer and the index
  could give the new draft a new id, the old one answering `404`.
- A batch that names a message another program moved keeps the ids of
  the messages it moved itself. Two copies of one `Message-ID` among
  them answered `404` after the batch before, and the feed reported
  them deleted.
- `text_body` and `html_body` of a message whose text part names a
  Western single-byte charset (windows-1252, iso-8859-1, iso-8859-15,
  us-ascii) but holds UTF-8 read as UTF-8. Such a mail showed "fÃ¼r"
  for "für" before. Text really written in such a charset reads as
  before.
- A file of a stored mail is attached again by `attachments_from` and
  `keep_attachments` whatever its name, as the mail carried it. A name
  longer than 200 characters answered `500` before.
- A JMAP server that redirects to, or names in its session, a URL that
  cannot be read is the server's failure (`502`), no longer a `500`.
- `server_status` of the MCP server no longer counts a `502` or `504` of a
  proxy in front of a stopped service, or an answer it could not read, as
  the service running and taking the token. What it saw before stands.
- A second `restore` in the same second keeps the copy of the database
  the first one kept, as `….before-restore-<time>-2`. It replaced that
  copy before, the only one of the original.
- `get_attachment` of the MCP server queues no work for a PDF it gave
  up on: a call still waiting for its turn renders nothing. Each call on
  a slow PDF added a whole render before, and other PDFs ran out of time
  behind them.
- The sender check reads a `From` written raw in UTF-8 (RFC 6532), such
  as `a@bücher.example`. It was `unreadable` for IMAP, POP3 and a single
  message of Gmail and JMAP before.
- A code of an authenticator app typed with a space, `123 456` as many
  apps show it, signs in and confirms a step of the UI. It was taken
  for a recovery code before and refused.
- The audit page names a sign-in with a passkey "the UI, with a
  passkey". It showed it as a token before.
- The `409` for removing one's own second factor through the API says
  it is done with a code or a passkey, not with a code alone.
- A list, thread or search of a Gmail account with a message whose
  addresses are beyond ASCII (SMTPUTF8, such as `jörg@example.com`)
  answers. It answered `500` before. Its sender check is the same in
  the list as in the message, also where the entry names such an
  address.
- The sender check of a Microsoft account is `unreadable` for a mail
  with several addresses in `From`, as for every other kind. Graph
  names the first alone, and the check passed for it.
- A passkey whose answer is cut short is refused on the page Second
  factor. It answered `500` before.
- Renaming an IMAP folder keeps its subfolders subscribed under their
  new names.
- In the configuration UI the question before a mail is sent and before
  a draft is deleted names its button, Send and Delete draft. It said
  OK.

### Security

- A list of a Microsoft account's messages or drafts shows only what lies
  in the folder asked for. A cursor made up by the caller could name
  another folder's path, so a token that may reach drafts alone could
  read the summaries of the inbox.
- The Python client, and the MCP server with it, takes no proxy from the
  environment for a service over http. The token went in clear to a
  proxy named by `HTTP_PROXY`, or on Windows by the system. Over https a
  proxy of the environment still counts.
- The Python client, and the MCP server with it, no longer repeats a
  `MAILBOX_SERVICE_URL` it cannot read, or one that is not http or
  https, in its error. A password in such an address stood in the
  error, and with it in a model's context and logs.
- A grant's recipients compare without regard to case alone. `ß` matched
  `ss` before, so a grant for `weiß@example.org` allowed
  `weiss@example.org`, another mailbox, and `*@straße.example` another
  domain.
- A domain beyond ASCII is written as IDNA 2008, as registries and mail
  programs do. Python's own codec made `strasse.example` of
  `straße.example`, so a mail to `info@straße.example` went to
  `info@strasse.example`, and the discovery of `straße.example` asked
  the servers of `strasse.example`.
- Every connection of the service trusts the certificate authorities of
  the system, `SSL_CERT_FILE` included. Microsoft Graph, Gmail, the
  discovery of servers and webhooks took a bundle of their own before,
  so a private authority named there counted for IMAP, POP3, SMTP and
  JMAP alone.
- The sender check compares a domain beyond ASCII as IDNA 2008, as the
  servers write it. It took the domain of `a@straße.example` for
  `strasse.example` before, so a signature of `strasse.example` passed
  for it, and the real `xn--strae-oqa.example` did not.
- The sender check judges the address in `From` only when it is the one
  the message shows as its sender. A broken, folded `From` could show
  one address and have the check pass for another.
- `settings.authserv_id` refuses a name with a label that starts or ends
  with a dash or is longer than 63 characters, and the sender check
  reads no such domain. An account that stored such a name fails to
  connect until it is changed.
- **Breaking:** a move into the trash or a folder below it needs
  `delete_message` as well, by `update_message` and by a batch, and so
  does moving a folder below the trash with `update_folder`. A grant
  that names `update_message` without `delete_message` could put mail
  into the trash. `mail.write`
  holds both, so a grant with the group changes nothing. Where the
  grants narrow `delete_message` to folders, the move takes only a
  message in one of them, as `DELETE` does. Moving out of the trash and
  into junk need `update_message` alone. Another spelling of the trash's
  id no longer passes.

## [0.7.5] - 2026-11-17

### Fixed

- The MCP server's log holds `httpx2` and `httpcore2` at `warning` too,
  the copies of httpx and httpcore that the MCP library 2.x brings.
  Their `info` lines would name a request's URL. The server asks the
  service through httpx, which was held already, and makes no request
  through httpx2, so nothing reached the log.

### Changed

- The images build with uv 0.13.9.

## [0.7.4] - 2026-11-16

### Changed

- The images install python-multipart 0.0.34 from the lockfile, the
  service image publicsuffixlist 1.1.2.20261116, the MCP server's
  image httpx2 and httpcore2 2.16.2.

## [0.7.3] - 2026-11-15

### Changed

- The images install imapclient 4.2.0, fastapi 0.163.1 and
  publicsuffixlist 1.1.2.20261115 from the lockfile. imapclient 4.2.0
  refuses NUL, CR and LF in the arguments of an IMAP command. The
  service already refuses them in folder names, keywords and search
  text.

## [0.7.2] - 2026-11-14

### Changed

- The images install fastapi 0.163.0 and publicsuffixlist
  1.1.2.20261114 from the lockfile.

## [0.7.1] - 2026-11-13

### Changed

- The images install fastapi 0.162.6, annotated-doc 0.0.6,
  pydantic-settings 2.16.3 and publicsuffixlist 1.1.2.20261113 from the
  lockfile.
- The images build with uv 0.13.8.

### Fixed

- The Audit page of the UI named a sign-in with a second factor as one
  with a token. It now reads `the UI, with a code` or `the UI, with a
  recovery code`.

## [0.7.0] - 2026-11-10

### Added

- `MAILBOX_MCP_CATALOGUE=true` starts the MCP server without a service
  or a token: it lists every tool and refuses every call but
  `server_status`. It is meant for directories that read the tool list
  in a sandbox. Beside `MAILBOX_SERVICE_TOKEN` the server does not
  start. Without the setting nothing changes.
- `benethos-mailbox-mcp --list-tools` prints every tool of the MCP server
  as a client lists it, as JSON, without a service or a token.

### Changed

- **Breaking:** the MCP server over HTTP on an address other hosts
  reach, such as `0.0.0.0` in its image, no longer starts without
  `MAILBOX_MCP_BEARER_TOKEN` and `MAILBOX_MCP_ALLOWED_HOSTS` or
  `MAILBOX_MCP_ALLOWED_ORIGINS`. Before, it started with a warning and
  admitted anyone who reached the port. On `127.0.0.1` and over stdio
  nothing changes.
- The MCP tools describe every parameter, the ids by the tool that
  answers them. Each tool says when to use it rather than a related
  one, whether it changes anything, and what it answers. What the tools
  do is unchanged.
- The images install fastapi 0.162.2, pypdfium2 5.15.2 and
  publicsuffixlist 1.1.2.20261109 from the lockfile. pypdfium2 brings
  PDFium 8149 and fixes a rare error when its objects are closed while
  the garbage collector runs or the interpreter shuts down.

### Fixed

- On Python 3.11 and 3.12 the descriptions of the MCP tools carried the
  indentation of their source code, spaces a client sent to the model
  with every description. They are now the same on every Python version.
- A page of the UI given a return address whose host cannot be read,
  such as `next=//[`, answered with a plain error 500. It now goes to
  the page's own default, as for any address outside the UI.
- A cursor of a Microsoft account's message list that names a host
  which cannot be read answered with an error 500 outside the error
  envelope. It is now `400` with the code `bad_request`, as any other
  forged cursor.
- The client raised httpx's own error for an answer it could not read,
  such as a body that is not what its `Content-Encoding` says. It is now
  an `ApiError` with the code `unexpected_response`. The MCP server,
  which asks the service what its token may do while it runs, ended on
  such an answer. It now keeps its tools and asks again.
- The MCP tool `get_thread` said the bodies together are cut at
  `max_chars`. Each mail keeps at least 200 characters, so twenty mails
  can bring more. The description now says so. What the tool does is
  unchanged.

## [0.6.1] - 2026-11-07

### Changed

- The images install anyio 4.16.0, python-multipart 0.0.33, platformdirs
  4.14.5, typing-inspection 0.4.5, pydantic 2.14.3, publicsuffixlist
  1.1.2.20261107, fastapi 0.162.1, click 8.5.1, sse-starlette 3.7.0 and
  pypdfium2 5.15.0 from the lockfile. The PDFium of pypdfium2 5.15.0 has
  fixes for known vulnerabilities.
- The images build with uv 0.13.7, on the build of `python:3.15-slim` from
  2026-11-05, still Python 3.15.2.
- `benethos-mailbox-service` needs dnspython 2.9.2 or newer, the first
  version without a known vulnerability. The images install it from the
  lockfile. The advisory concerns zone files, and the service reads none.
- The images name their user by its id, `USER 10001` instead of
  `USER mailbox`, so that a host or an orchestrator can see it is not root.
  It is the same user.
- The UI ships htmx 4.0.1 instead of 2.0.4. Only the page of a sign-in with a
  code uses it, and that page works as before.

### Fixed

- The UI's `next` and `back` values no longer lead out of `/ui` with a
  `..` in the path, also written as `%2e%2e`. Such a value lands on the
  fallback page. It could not reach another host before either.

## [0.6.0] - 2026-10-29

### Added

- `benethos-mailbox-mcp`: the tool `server_status`, always offered. It
  names the server's version, the transport, Python, the MCP library
  and the uptime. With `details` it adds the service as the server last
  saw it: whether it answered and how long ago, its version and whether
  it matches, whether it took the token, and the tools offered. The
  server asks `/health` for the service's version as it starts and each
  time it asks what its token may do.
- `benethos-mailbox-client`: `Folder.subscribed`, whether the folder is
  subscribed on the server, as the API says.
- `benethos-mailbox-mcp`: `list_accounts` names three more things an
  account may lack in `unsupported`: a mail in several folders,
  conversations and a copy in the sent folder.
- `benethos-mailbox-mcp`: `send_message` and `send_draft` answer
  `sent_copy_id`, the copy in the sent folder where the account keeps
  one.
- `benethos-mailbox-mcp`: `list_accounts` names per account the marks
  it writes in `marks_written`. A mark outside them is refused.
- `benethos-mailbox-mcp`: `search_messages` and `whats_new` take
  `account_ids`, several accounts in one call, beside `account_id`.
- `benethos-mailbox-mcp`: `share_attachment` takes `expires_in`, a
  link that lives fewer seconds than the service's default.
- `benethos-mailbox-mcp`: each hit of `search_messages` carries the
  first 120 characters of its text as `snippet`. `get_message` marks an
  inline attachment, such as a logo in a signature, as `(inline)`.
- `benethos-mailbox-client`: `ApiError.retry_after`, the seconds the
  `Retry-After` header of a limit asks to wait, else `None`.
- `benethos-mailbox-client`: `Sent.sent_copy_id`, the copy in the sent
  folder where the service put one. `Sent.message_id_header` is a
  string, as the API always answers one.
- `benethos-mailbox-client`: `Failed.code`, the code of the error a
  batch answered for an id, and `Page.incomplete`, the accounts that did
  not answer as records `NotAnswering` with their code. `not_answering`
  stays as it was.
- `benethos-mailbox-client`: `list_changes` takes `since` and `limit`
  as optional, as the API does, and `list_messages`, `list_drafts` and
  `list_threads` their `limit`.

### Changed

- **Breaking:** a replacement list `keywords` in
  `PATCH /v1/accounts/{account_id}/messages/{message_id}` and the
  batches keeps the marks a message has, such as `$answered`. It took
  them off on IMAP and JMAP, but not on Microsoft. Name a mark in
  `remove_keywords` to take it off.
- `GET /v1/messages` reads at most ten pages of an account for one page
  of the list. Where the grants reach little of the folder, a page may
  hold fewer messages than `limit`, or none, with a `next_cursor` to
  read on. One request read the whole account before.
- The help of `keys import`, `backup verify --recovery-key` and
  `restore --recovery-key` says the recovery key is asked for at a
  hidden prompt, and read from stdin only when piped.
- The service runs on FastAPI 0.162 and Starlette 1.10.
- Both images run on Python 3.15.2. It rejects TLS certificate chains
  with the compromised eMudhra intermediate CA keys.
- The images install pydantic 2.14.2, platformdirs 4.14.0 and dnspython
  2.9.1 from the lockfile.
- `benethos-mailbox-service` needs dnspython 2.9.0 or newer, the first
  version without a known vulnerability. An install from the lockfile,
  as the images do, had it already.
- `POST /v1/users/{user_id}/tokens` refuses an `expires_at` more than
  3650 days, ten years, ahead with `400`, as the UI did. A token without
  an end stays possible.
- `benethos-mailbox-client`: the repr of `Environment` leaves the token
  out.
- `benethos-mailbox-mcp`: the filters `text`, `sender`, `to` and
  `subject` of `search_messages` take one line of 1 to 200 characters,
  as the API does, and refuse other values in their own names. The
  name of `create_folder` and `update_folder` takes at most 200.
- `benethos-mailbox-mcp`: the log names why a tool failed when it was
  no refused argument: a PDF that took too long, an attachment too large
  to hand over, a mail without a thread.
- `benethos-mailbox-client`: the `content_type` of an `AttachmentLink`
  is a media type, else `application/octet-stream`, as for the bytes of
  an attachment. The sender of the mail chose it.
- `benethos-mailbox-client` and `benethos-mailbox-mcp` refuse a
  `MAILBOX_SERVICE_URL` with a user or password in it. The address is
  named in the error when the service cannot be reached, which reaches
  the model.
- `benethos-mailbox-mcp`: `share_attachment` names the content type
  inside the marker, beside the file name, since the sender chose it.
- The account page of the UI says what the account can do and which
  marks it writes.
- A sign-in with a code in the UI answers a page of its own, so a reload
  starts no second sign-in at the provider. The batch of the Users list
  and Set password for another user ask first.

### Fixed

- `benethos-mailbox-mcp`: `get_message` shows `bcc` and `reply_to`
  where a mail has them. A draft replaced with `update_draft` after
  reading it lost both.
- A list of messages or threads in a folder the account does not have
  answers `404` on every provider. It reached the provider first, and
  Microsoft answered `400`.
- A message id that Microsoft cannot read answers `404` when the message
  is read, fetched raw, deleted or its keywords changed, as on every
  other provider. Graph answered `400`.

### Security

- A folder name with a line break or NUL never reaches a command of an
  IMAP server. A folder id is not signed:
  a caller with `mail.read` could build one whose name ended `SELECT`
  and started a command of their choosing, run with the account's
  credentials. Python 3.14 and newer refused it already, 3.11 to 3.13
  sent it. The images run on 3.15 and were not affected.
- An IMAP folder id, message id or cursor whose folder name holds a
  control character answers like one of the wrong form: `404` for an
  id, `400` for a cursor. No server has such a folder.

## [0.5.2] - 2026-10-22

### Changed

- The images build on Python 3.15.1 and uv 0.13.5.
- The service runs on FastAPI 0.161.
- The icons of the UI come from Bootstrap Icons 1.13.2.

## [0.5.1] - 2026-10-20

### Changed

- The images take the tag `latest` from a full release only, not from a
  pre-release, and `edge` from `main` only.
- The service runs on FastAPI 0.149 and Starlette 1.9.
- The images build on `python:3.15-slim` and `uv` 0.13.2, each pinned
  by its digest.

## [0.5.0] - 2026-10-17

### Added

- The MCP server asks what its token may do every
  `MAILBOX_MCP_RIGHTS_SECONDS`, 60 by default, and when a tool is
  refused with `403 forbidden`, a right missing, at most every five
  seconds. With `0` it asks only at start.
  When its tools change it tells its clients with
  `notifications/tools/list_changed` and announces `tools.listChanged`,
  so a right granted or taken away shows without a restart. When the
  service refuses the token, every tool goes away, also when a tool is
  refused with `401`. A user that may do nothing keeps `list_accounts`
  alone, which lists no account. A refused token is asked
  for no more, since each refusal counts against the address, and a new
  one needs a restart.
- `POST /v1/accounts/{account_id}/messages/{message_id}/attachments/{attachment_id}/links`
  (`share_attachment`) makes a link to an attachment for another
  service, which fetches the file itself with `GET /v1/links/{secret}`:
  once, without a token, until `expires_at`. A link holds
  `MAILBOX_SERVICE_LINK_SECONDS`, 120 by default, and `expires_in` asks
  for fewer. It needs an API token and the new group `mail.share`, which
  is in no role template. When the link is used, its token must still
  act and hold `get_attachment` and `share_attachment` on the message.
  Every refusal answers the same `404` and counts against the client
  address as a wrong token does. The audit keeps `mailbox.link_shared`
  and `mailbox.link_used`, never the secret or the URL. When the mail
  server fails to
  hand out the file, the link holds for the rest of its time, the answer
  is `502 provider_unavailable` to try again, the audit says
  `mailbox.link_returned`, and the address that asked counts no
  failure. Whoever holds the URL fetches the
  file. The service logs its path masked, but a reverse proxy in front
  writes the whole URL into its access log, where it opens the file
  until the link is used or ends. The Python client has
  `share_attachment`, the MCP server a tool of the same name. The tool
  is not marked read-only, and `list_accounts` names `share` as a kind
  of its own. The database moves to schema 22.
- An account answers `operations`, in `GET /v1/accounts/{id}`, the list
  and `GET /v1/me`: the operations the caller can run there, its rights
  and what the account can do together, by their names in the catalogue
  of rights. A client offers what is in it and needs no knowledge of
  providers. The Python client reads it as `Account.operations`.
- The connect page of the UI offers one form per kind of account to
  set up by hand, IMAP, POP3 and JMAP, each with what to know of it.
  The forms follow from each kind's description of its connection.
- The MCP server shows a mail's marks in words, such as `answered`,
  apart from its keywords, and its tools name no provider.
- A send of a reply or a forward answers `original_marked`: whether the
  original carries `$answered` or `$forwarded` now. False where the
  account does not write that mark, as on Gmail, or the mark failed.
- A Microsoft account reads and writes `$answered` and `$forwarded`, as
  the verb Outlook last carried out on a message, so Outlook shows a
  reply or a forward of the service too. One of the two at a time, as
  Outlook keeps it. Its `marks` name both. A change Exchange refuses as
  a conflict right after another one is tried again after a pause.
- `PATCH .../messages/{id}` and a batch `update` take `add_keywords` and
  `remove_keywords`, which change the keywords a message has instead of
  replacing them, and `add_folder_ids` and `remove_folder_ids`, which
  put a message into folders and take it out of them where it can be in
  several, such as Gmail's labels. Each goes beside the list it changes,
  not with it. A message keeps one folder at least.
- A draft and a message to send take `attachments_from`: attachments of
  other messages of the same account by message and attachment id,
  attached as they are. It needs the right to read that mail.
- `/v1/me` says per account its `status`, whether it needs `attention`
  and when its last sync succeeded (`last_sync_at`).
- An account and the accounts of `/v1/me` carry `marks`: the marks of
  RFC 8621, such as `$answered` or `$junk`, it reads (`marks.read`) and
  those it writes (`marks.written`). Setting or taking off a mark it
  does not write answers `501`. The Python client has them as `Marks`.
- Messages of IMAP accounts carry a `thread_id`. The service threads
  them itself, across folders, by `Message-ID`, `In-Reply-To` and
  `References`. Mail already known is threaded over the next sync
  passes. A message that ties two threads together merges the younger
  into the older, whose messages show as updated in the change feed.
  Every kind of account but POP3 has the capability `threads`: Gmail,
  JMAP and Microsoft keep the threads themselves.
  `MAILBOX_SERVICE_THREAD_REFERENCES` (20) sets how many of the
  `References` of a message count. The database moves to schema 20.
- `GET /v1/accounts/{account_id}/threads/{thread_id}` (`get_thread`)
  answers a thread with its messages in every folder, oldest first. A
  longer thread lists its newest `MAILBOX_SERVICE_THREAD_MESSAGES` (500)
  and says `truncated`. `GET /v1/accounts/{account_id}/threads`
  (`list_threads`) answers the threads of a `folder`, each where its
  newest message in the folder is, with that message's subject, date
  and snippet. Both are in `mail.read`, and a grant
  that names folders sees the messages of a thread in them. POP3 answers
  `501`. The Python client has `list_threads` and `get_thread`.
- The UI lists a folder by conversations where the account keeps
  threads, shows a conversation on a page of its own, and names the
  others of its conversation below a message.
- The MCP server:
  - A new tool `get_thread` reads a conversation in every folder,
    oldest first, from a mail of it such as a search hit or from its
    thread id. The newest 20 mails come as plain text and share
    `max_chars`. Search results and `get_message` name the thread of
    a mail.
  - `update_messages` adds and takes off keywords and labels
    (`add_folders`, `remove_folders`, `add_keywords`,
    `remove_keywords`). At Gmail it labels a mail and leaves it in the
    inbox.
  - `send_message`, `create_draft` and `update_draft` take `quote`,
    `forward_as`, `reply_to`, `attachments` as base64 and
    `attach_from`, attachments of other mail of the account.
  - A new tool `update_folder` renames and moves a folder.
  - `list_accounts` names an account that needs a person, and why.
  - Search results and `get_message` name the folders and keywords of a
    mail. `get_message` names the mail a draft answers.

### Changed

- **Breaking:** a provider that refuses a request with `403` answers
  `provider_error` on every kind of account: the server took the
  credential and refused the request. A JMAP server's `403` answered
  `provider_auth_failed` and marked the account as needing a new
  sign-in. The same holds for a JMAP method error `forbidden`, as from
  a read-only token. A JMAP server's `400` and `409` answer
  `bad_request` and `conflict`, as Gmail's and Microsoft's do.
- **Breaking:** `PATCH /v1/accounts/{account_id}` with settings that
  name a new server needs every credential of the account in the same
  request, else it answers `400`. A server removed needs none. The UI
  says so under the password of an account.
- `benethos-mailbox-mcp` requires mcp 2.3 and uvicorn 0.38 at least,
  the versions the workspace and the service already ask for.
- **Breaking:** `operations` of an account in `GET /v1/me` leaves out
  what the account cannot do, such as `list_threads` on POP3. It named
  the caller's rights alone.
- **Breaking:** the capabilities of an account are finer, each guarding
  one thing: `read_state`, `stars`, `keywords`, `folders`, `move`,
  `trash`, `purge`, `labels`, `search`, `drafts`, `send`, `sent_copy`,
  `threads`, `push`, `external_changes` and `refused`. `flags` is gone,
  and `stable_ids`, `delta` and `server_search` left the API. A client
  that checks the values strictly fails on the new ones.
- **Breaking:** what an account lacks answers `501 not_supported`, the
  same on every account, before the provider is asked: a send without
  an SMTP server, a draft without a drafts folder and a delete without a
  trash answered `409`, several folders without `labels` `400`. A
  change with something the account lacks changes nothing, also where
  the rest of it would work.
- **Breaking:** `date` is the message's Date header on every account,
  the time its sender wrote it. Microsoft answered the received time,
  and Gmail and JMAP the received time where a mail had no Date header,
  which is now null. A new field `received` says when the account
  received the message: INTERNALDATE on IMAP, the topmost `Received`
  header on POP3. Lists sort by it, `after` and `before` compare it, and
  the list across accounts merges by it.
- **Breaking:** a list without a folder is the inbox on every account.
  It was every folder on Gmail, Microsoft and JMAP, the trash and junk
  among them. The role `all` lists every folder but the trash and junk.
  Where the account has such a folder, Gmail's All Mail or a JMAP or
  IMAP server's own, that folder is `all`. On Microsoft, and on JMAP and
  IMAP without one, the service shows a folder "All Mail" with that
  role. A grant narrowed to folders lists `all` within them. The list across
  accounts takes the inbox without `folder` as well. A cursor of a list
  without a folder handed out before this version is refused once.
- **Breaking:** a role the account has no folder for answers `501
  not_supported`, in a list, a move or as a parent, and names the
  account in `incomplete` across accounts. It answered `404`, and an
  adapter `409`.
- An IMAP server without a folder `\All` gets one from the service:
  "All Mail", with the id `all` and the role `all`. It lists every
  folder but the trash and junk, one SEARCH per folder, newest first by
  when the mail arrived. A mail filed late with an old date can come on
  a later page than its date says, never twice or not at all. A message
  cannot be moved into it.
- `has_attachments` in a list counts real attachments as a whole
  message does, not an image the body shows: IMAP reads BODYSTRUCTURE
  with the headers, Gmail the parts of a message, JMAP its attachments.
  A list guessed from the header before (`multipart/mixed`). A POP3 list
  still guesses, since it reads the headers alone.
- **Breaking:** keywords keep the provider's spelling, such as an
  Outlook category `Work`, and compare without case. They came in lower
  case. The marks keep the spelling of RFC 8621, such as `$answered`.
  A keyword may hold spaces and other characters, on one line and up to
  100 characters, so an Outlook category goes back as it came. IMAP and
  JMAP keep atoms only and answer anything else with `400`.
- **Breaking:** notes a server keeps for itself leave `keywords`:
  `$hasattachment`, `$hasnoattachment`, `$mdnsent`, `$submitpending`
  and `$submitted`. A change of the keywords leaves them on the message.
- An account's capabilities follow from what its server answers, asked
  when it is connected or verified, when a folder comes or goes, and
  when the server refuses what they promised. They are stored with the
  account and answered while its server cannot be reached. The database
  moves to schema 21. An account connected before is asked once when
  the service takes it up.
- After a reply or a forward the service adds `$answered` or
  `$forwarded` to the original instead of writing its keywords anew, so
  a keyword another client set meanwhile stays.
- The Claude Desktop extension and the registry entry say that the
  setting for plain http is not needed for localhost or https.
- The images of the service and the MCP server run on Python 3.15.

### Fixed

- `GET /v1/accounts/{account_id}/messages` for a grant that names
  folders asks the mail server for the account's folders once. It asked
  up to three times, with the folder `all` or a role.
- A message id that the index still holds but the server no longer
  finds starts one sync pass of its account until the next pass, not
  one per request.
- An operation the server refuses with `501` although the account's
  abilities let it pass asks the server what it can do once a minute
  at most. A client that asked again and again made a round trip to
  the mail server each time.
- `GET /v1/changes` with `since` answers for a grant that names
  folders also while one of its accounts does not answer. One account
  down failed the whole request. The page ends before that account's
  first change of a message, with `state` before it, and that change
  comes once the account answers again. A webhook of such a grant
  waits there too. Webhooks left those changes out for good.
- A reply joins the thread of the mail it answers also where its
  `In-Reply-To` holds a comment beside the id, or its `References`
  are folded inside an id. The ids are read between their angle
  brackets.
- `GET /v1/accounts/{account_id}/threads` shows each thread once, page
  by page. In the folder `all` a thread came again on later pages, as
  in the UI's conversations of All Mail, and so did one whose messages
  came in the same second at the end of a page. A cursor of the list
  made before is refused once. Where a folder does not list by date,
  as IMAP lists a mail moved into it last, no thread is left out, and
  messages of one second over three pages no longer repeat a thread.
- `GET /v1/accounts/{account_id}/threads` of an IMAP account shows a
  message the service has no thread for yet as a thread of its own
  under the message's id, which `GET .../threads/{thread_id}` takes as
  well. It was left out until the next sync pass.
- A list across accounts, `GET /v1/messages`, gives every message once
  when a client asks the next page for fewer messages than the one
  before. It gave some twice, as the MCP server's `search_messages`
  could. The cursor carries the size the accounts are read in.
- The Python client names a charset of an attachment only where it
  decodes text. `charset=base64` came through, and the MCP server's
  `get_attachment` failed on it. The MCP server reads a text whose
  charset decodes none as UTF-8.
- A Gmail account tries a request again, twice at most with a short
  pause, when Gmail answers with an error of its own side, such as
  `500 backendError`, as Gmail asks. Only requests that change nothing
  more when they run twice are tried again, never a send or a new
  draft. Such an error ended the operation at once.
- A text part without a file name, not marked as an attachment, is
  the body and no longer listed in `attachments`, also where it carries
  a Content-ID. Exchange gives the body one when a large mail's files
  are added one by one, so such a mail listed its text as a nameless
  attachment.
- `list_threads` answers `501` on a POP3 account, as `get_thread` does,
  instead of an empty page.
- A Gmail draft carries the keyword `$draft`, as on the other providers,
  and `get_message` names the mail it answers (`reference`). It was
  always null on Gmail.
- A Microsoft account answers `501` when a change sets or takes off a
  mark it does not write, such as `$junk`, which Outlook keeps no place
  for. It answered success and stored nothing.
- The `next_cursor` of a Microsoft account belongs to its folder and
  search, as on the other providers. Sent with another folder or filter,
  it answered the first list's next page. Now it answers `400
  invalid_cursor`. A cursor handed out before this version is refused
  once.
- `GET /v1/messages` with a `folder` role names each account without such
  a folder in `incomplete`, on the first page, as `not_found`. It left
  them out without a word.
- An IMAP folder below one that holds no messages (`\Noselect`), which
  is not listed, names the nearest listed folder above as `parent_id`,
  or none. It named the unlisted one. Renamed, it stays where it is on
  the server.
- When Gmail, Microsoft or a JMAP server forgot the state of the last
  sync, the mail that arrived since then is reported as
  `message.created`. It was taken as known and never reported.
- `update_draft` that cannot delete the draft it replaces takes the new
  one back and answers the error, so one draft stays. Where even that
  fails, the error names the new draft. On IMAP without `UIDPLUS` it
  answers `501` before storing anything. It could leave both drafts.
- A batch whose connection or login fails after some messages are done
  answers those as done and the rest with the failure. It answered only
  the failure, though the first messages were changed. A delete for good
  on Microsoft that stops in the trash says so.
- `GET /v1/messages` across accounts no longer skips or repeats a mail of
  an IMAP account between pages. IMAP lists by arrival, and an old mail
  filed late threw the pages off. Each page is still newest first.
- A reply sent or drafted through a Gmail account joins the thread of
  the mail it answers, in Gmail and in `get_thread`. Gmail started a
  thread of its own for it, since it threads a reply only when told.
- `get_message` of a Microsoft account answers `text_body`, `html_body`
  and `in_reply_to` as the mail has them, as on the other providers. A
  plain text mail had `text_body` null and Exchange's HTML in
  `html_body`, and `in_reply_to` was null on every mail but drafts.
- `get_message` of a Microsoft account lists inline images as
  attachments, which can be downloaded. A mail with inline images only
  listed none. Attachment ids of Microsoft mail now look like those of
  the other providers, such as `att_0`. An id handed out before answers
  `404`.
- A send through a Microsoft account answers `sent_copy_id`, and
  `message.sent` in the change feed names the copy. Both carried the
  `Message-ID` header before.
- A change of an IMAP message that sets flags and moves it, on a server
  without `MOVE` and `UIDPLUS`, answers `501` before anything changes.
  It stored the flags and then refused the move. A move that fails after
  the flags were stored says so in its error.
- A Microsoft account sends and saves mail above about 3 MB, up to the
  25 MiB of attachments the service allows. It answered a provider
  error, since Graph takes at most 4 MB per request. Such a mail is
  stored without its files, which follow one by one, a large one in
  ranges.

### Security

- The MCP server's `get_attachment` gives up a PDF whose pages take
  longer than 30 seconds to render, and renders one PDF at a time. A
  PDF made to take long held the tool without end.
- A grant's recipient pattern `*@domain` matches only an address with
  one `@` and a local part. It matched `domain` alone and
  `a@b@domain` as well.
- The UI shows a refusal when an account is connected, and one of a
  send or a draft, with every secret masked, as every other page
  does. A server that echoed a password showed it there.
- A sent draft marks the message it answers or forwards only where the
  caller may change that message, with `update_message` and a grant
  that reaches its folder. Any client that writes drafts could name a
  message there, and the send marked it.
- A change or delete of a folder with a role, such as the trash,
  answers `404` to a caller whose grants do not reach it. It answered
  `409` with the folder's name before.
- Under `/v1`, a request counts against the limit of its client address
  unless a valid token counted it. Any `Authorization` header took it
  off that count before, and another scheme than `Bearer` or an empty
  bearer counted no failure of the address either. Now both count.
- A change of an account's settings that names a server it did not
  name before, another `host`, `port`, `smtp_host` or `smtp_port`, no
  longer tries the stored credentials there. Whoever may change an
  account could send its password to a server of their choice.
- `GET /v1/messages` masks every secret in the message of an account
  that failed, in `incomplete`, as an error answer does.
- A cursor of `GET /v1/messages` that asks for pages above 200, the
  largest `limit`, is refused with `400`. An edited cursor made every
  account read pages of any size.

## [0.4.1] - 2026-10-10

### Added

- From this release on, the MCP server is listed in the official MCP
  Registry as `io.github.benethos-hub/benethos-mailbox-mcp`, installed
  from PyPI with `uvx` or as the Claude Desktop extension below. It asks
  for `MAILBOX_SERVICE_TOKEN`, and takes `MAILBOX_SERVICE_URL` and
  `MAILBOX_SERVICE_ALLOW_HTTP` if set.
- Each release carries the MCP server as a Claude Desktop extension,
  `benethos-mailbox-mcp.mcpb`. Claude Desktop installs it with uv and
  Python of its own, and asks for the token, the address of the service
  and whether plain http to another machine is allowed.

### Changed

- The package description of `benethos-mailbox-mcp` is one sentence of
  at most 100 characters, the same as in its registry entry.

## [0.4.0] - 2026-10-10

### Added

- A second factor for the sign-in to the UI, a choice of each user. Its
  first method is an authenticator app (TOTP): a code after the
  password. A user holds it on up to ten named devices, each with codes
  of its own, added, renamed and removed on the page **Second factor**
  with a QR code. The first device brings ten recovery codes shown
  once, also as a text file to download. A further device, new
  recovery codes and the recovery key need a code. A password set by
  someone else is changed only after the code. docs/AUTHENTICATION.md
  has the details. Recovery codes made before schema 19 are void: make
  new ones on the page **Second factor** after the update.
- Gmail and Google Workspace accounts over the Gmail API, with the
  kind of account `gmail`. They sign in with Google in the browser,
  through a Google client of the deployment's own, set up as
  docs/GOOGLE.md says and named in `MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_ID`
  with its secret. Without one, Gmail connects over IMAP with an app
  password as before.
- In a Gmail account labels are folders, and a message can be in
  several. "All Mail" is the folder `ALL_MAIL` with the role `all`.
  Setting keywords answers `501 not_supported`. The change feed follows
  Gmail's history, asked every `MAILBOX_SERVICE_SYNC_INTERVAL` seconds.
- Looking up a Gmail address offers **Sign in with Google** first,
  where the deployment has a Google client. The way over IMAP links to
  Google's page for app passwords.
- Each user in `/v1/users` says whether it has a second factor for the
  UI sign-in, in `second_factor`. `GET /v1/users/{user_id}/second-factor`
  (`get_second_factor`, in `users.read`) lists the devices of each
  method, `totp` so far, never a secret. `DELETE
  /v1/users/{user_id}/second-factor` (`remove_second_factor`) removes the
  whole second factor, `DELETE
  /v1/users/{user_id}/second-factor/totp/{device_id}`
  (`remove_totp_device`) one TOTP device, both in `users.manage`, for a
  user whose rights the caller holds, never for the caller itself. The
  database moves to schema 19.
- `PATCH /v1/webhooks/{webhook_id}` (`update_webhook`) changes a
  webhook's `url`, `events` or `accounts`. A field left out stays,
  `accounts` set to `null` is every account the owner may read. Its
  deliveries, where its posts stand and its secret stay. `POST
  /v1/webhooks/{webhook_id}/secret` (`renew_webhook_secret`) answers a
  new signing secret, shown once. The one before stops at once. Both are
  in `webhooks.manage`, for the webhook's owner alone, and audited as
  `webhooks.changed` and `webhooks.secret_renewed`. The UI's webhook
  page has a Change card and **New secret**. `mailbox-client` has both
  as `update_webhook` and `renew_webhook_secret`, with the records
  `Webhook` and `WebhookSecret`. The secret is a `Secret`, kept out of
  `repr` and `str`, read with `get_secret_value()`.
- `users reset-second-factor <name>` on the host removes a user's
  second factor, for the last administrator who lost every device and
  the recovery codes.
- `mailbox-client` covers the whole REST API: every operation is a
  method of both clients, named like its `operationId`. New are the
  administration side (accounts, discovery and the sign-in with a
  code, users and passwords, tokens, roles, second factors, webhooks,
  the audit of administration and of sends, the state of the service,
  the catalogue of rights, `health`), folders renamed, moved and
  deleted, a message's source (`get_message_raw`), one message changed
  (`update_message`), a batch (`batch_messages`) and the lists across
  accounts (`list_all_messages`, `list_all_changes`, `list_all_sends`).
  They answer records such as `Account`, `User`, `Grant`, `Role`,
  `Token`, `Webhook` and `Activity`, a list that pages as `Paged`. A
  secret shown once, a new token, a one-time password or a signing
  secret, comes as a `Secret`, kept out of `repr` and `str`.
- Python 3.15. The packages support 3.11 to 3.15. The images stay on
  3.14 until a Python 3.15 base image exists.

### Changed

- The MCP server reads its settings as the service does, through
  `benethos-mailbox-common[settings]`, and no longer needs
  `python-dotenv`. A wrong value in the environment or the settings
  file stops the start and names the setting. The settings file no
  longer changes the environment of the process.
- The service and the MCP server install a fourth package,
  `benethos-mailbox-common`, of the same version: what both of them
  need. The MCP server's log is written as the service's: in colour on
  a terminal unless `NO_COLOR` is set, and its tokens masked as `***`.
- A wrong password or code asked once more before a step, such as the
  recovery key or new recovery codes, counts against the client address
  as a failed sign-in does, not only against the name. Ten from one
  address lock it out, whichever users they were for.
- A session of the UI ends after 24 hours however it is used
  (`MAILBOX_SERVICE_SESSION_MAX_HOURS`), and a user holds 10 at most: a
  new sign-in ends the oldest (`MAILBOX_SERVICE_SESSIONS_PER_USER`). A
  secret shown once, such as a new token, recovery codes or the
  recovery key, waits 5 minutes for the page that shows it
  (`MAILBOX_SERVICE_SHOWN_ONCE_MINUTES`).
- **Breaking:** `mailbox-client`: `list_messages` and `list_changes` take one
  account, `account_id` is required. `list_all_messages` and
  `list_all_changes` read every account. A change of the feed is the
  record `Change` and a failed id of a batch the record `Failed`,
  where both were a dict.
- **Breaking:** `mailbox-client`: a message is the record `Message`,
  a summary in a page, a changed message and a written draft the record
  `MessageSummary`, where each was a dict. The API's `from` is
  `sender`, a time a `datetime`, an address an `Address`, an attachment
  of a message an `AttachedFile`. `Change.at` is a `datetime` too.
- **Breaking:** `mailbox-client`: `me()` is now `get_me()`, named like
  its operation, as every method of the client is.
- The UI names the company a person signs in at: "Sign in with
  Google" for Gmail. It offers a sign-in with a code only where the
  provider has one.
- The UI shows icons, a set of Bootstrap Icons kept in the service, and
  asks before a form that changes much in a dialog of its own. Every
  secret shown once has a copy button. Lists show recent times as
  "3 minutes ago". `/` puts the cursor in the search field. Nothing is
  loaded from elsewhere.
- The UI's sidebar ends in an account menu with your page, Password,
  Second factor and Sign out. It folds to icons, and a dot marks
  Accounts or Webhooks when something there needs a look. Mail is now
  **Mail search**. The Status page is gone: the Accounts list shows
  each account's last sync and error, the overview the sync worker.
- Lists in the UI create at their head and act on their rows: a plus in
  the card's header, a pencil and a bin on each device, token and the
  folder shown. Several devices or tokens are ticked and removed or
  revoked together, all of them or none, devices after one password
  and one code. A folder is renamed and moved in one form, and a move
  asks first.
- A user's page in the UI has the tabs Rights, Access and Activity. The
  grant editor shows each grant as a line to change or remove. The
  Users list disables, enables, gives or takes a role of the ticked
  users, all of them or none, and names those it could not change.
- Each row of the UI's Accounts list links to the account's mail and
  sends. A message has its actions in its header and its keywords as
  chips, and Move asks for the folder in a dialog. The batch bar of a
  mail list asks for a folder only to move, and its head ticks all.

### Fixed

- The MCP server writes a sender's name, a subject and a file name on
  one line each. A line break in them could start a line inside the
  mail's marker that looked like a header of its own.
- The mail form of the UI shows a name with a double quote or a
  backslash in it so that a reply or a forward reads it back as it was.
- A Gmail or Microsoft account whose OAuth app is missing from the
  settings no longer breaks every page of the UI. The Accounts list
  says it cannot be used, it counts as needing attention, and it can be
  removed. In `GET /v1/status` it is not `synced` and needs
  `attention`.
- Changing your password checks the current one as any confirmation
  does: a wrong one counts against your name and is audited as
  `auth.confirm_failed`.
- A webhook's `accounts` cannot be an empty list, which would hear
  nothing. Send `null` for every account.
- Changing a webhook needs `list_changes` only on the accounts the
  change adds. An owner who lost the right on one of its accounts can
  still change the URL or the events.
- The UI's Users list counts only the users a batch changed, not those
  that were as asked already.
- `mailbox-client`: `Me` has the caller's `user_id` and `name`.
- The text of a mail written as HTML only, on the mail page and as the
  text part of a send, leaves out what its inline style hides as the
  MCP server does: too small, too faint, off the page, cut to nothing,
  or in the colour of its background. An end tag without its start tag
  no longer ends hidden text early.
- The MCP server's text of an HTML mail keeps a link's address after
  its text and puts a dash before each list item, as the mail page
  does.
- The text of an HTML mail keeps text whose colour and background are
  alike only by a keyword such as `inherit` or `currentcolor`. Only
  colours of their own count, such as `#fff`, `rgb(...)` or `white`.
  `left` and `top` far off the page hide text only with `position`
  `absolute`, `fixed` or `relative`.

### Security

- A secret shown once in the UI goes when its 5 minutes run out, at
  the next request of its session or the next sign-in of anyone, not
  only at the next page that could show it.
- The audit keeps `auth.session_evicted` when a sign-in ends the
  user's oldest session of the UI, and `users.change_refused` for each
  user a batch of the Users list could not change.

## [0.3.1] - 2026-10-08

### Added

- The project has a logo. Its icon heads each README, and the
  configuration UI shows it in the sidebar and as the favicon. The
  sign-in page shows the logo with its word mark.

### Changed

- `containers/dev/` is now `containers/development/`. This concerns a
  clone of the repository only, not the packages or the images. A
  master key kept in `containers/dev/secrets/` moves along by hand.
  The compose project keeps its name `mailbox-dev`, and with it its
  volume.

## [0.3.0] - 2026-10-07

The status is beta: usable with real accounts. A breaking change of
the API or the configuration is announced here. Stored data is
carried forward by migrations.

### Added

- `benethos-mailbox-client`, the Python client of the REST API, as a
  package of its own on PyPI: `MailboxClient` for async code and
  `SyncMailboxClient` for code without an event loop, with the same
  methods and records. The MCP server is built on it. Its interface has
  no stability promise yet. Every error is a `MailboxError`. An answer it
  cannot read, one that is no JSON or lacks a field, is an `ApiError`
  with the code `unexpected_response`. `from_environment()` reads
  `MAILBOX_SERVICE_URL`, `MAILBOX_SERVICE_TOKEN` and
  `MAILBOX_SERVICE_ALLOW_HTTP` once, for a program that makes clients
  for a long time.
- Microsoft accounts connect without an app of your own: the service
  comes with the project's app, a public client without a secret, used
  when `MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID` is not set. Changing
  between it and an app of your own asks every Microsoft account to sign
  in again.
- Sign in with a code: `POST /v1/oauth/{provider}/device` returns a code
  to enter at the provider on any device, and
  `POST /v1/oauth/{provider}/device/{sign_in_id}` answers with the
  account once the person signed in. It needs no address the provider
  sends a browser back to, so it works on a server. The UI offers it
  beside the sign-in in the browser, when connecting and on an account's
  page. With the project's app away from localhost, it is the only way.
- `MAILBOX_SERVICE_PROVIDERS`, a JSON list of the kinds of account a
  deployment offers, every kind without it. Discovery leaves out the
  others, and connecting one answers `501`. Accounts connected before
  keep working.
- JMAP accounts, `"provider": "jmap"`, for Fastmail, Stalwart, Cyrus and
  any JMAP server. The settings name `host`, `port` and `path` of the
  session (default `/.well-known/jmap`), and `auth`: `password` with
  `username`, or `token` with the credential `token`. Everything an IMAP
  account does works, sending included, through JMAP without SMTP
  settings. Ids stay when a message moves, and a message can be in
  several folders (`labels`). The change feed learns of changes since a
  state, and the server's event source wakes the sync. A deleted message
  is reported without a folder. A replaced draft gets a new id.
- Discovery asks `https://{domain}/.well-known/jmap` and the SRV record
  `_jmap._tcp`, without a credential: `jmap` is a source, a `provider`
  of a candidate and a `protocol` of a server, whose `path` names the
  session. A JMAP candidate comes before IMAP, and POP3 is offered only
  where neither is. `api_token` is a new `credential`. The Fastmail
  preset offers JMAP with an API token. The UI connects a JMAP server
  from discovery or by hand, with a password or an API token.
- POP3 accounts, `"provider": "pop3"`, for mailboxes without IMAP. The
  inbox is the one folder. Messages are listed newest first, read and
  deleted for good, and sending goes over SMTP. Read state, stars,
  keywords, a delete into the trash, search, folders and drafts answer
  `501`. The sync polls the mailbox, so the change feed, `whats_new` and
  webhooks report what arrives and leaves. A server without `UIDL` is
  refused. Discovery offers POP3 where it finds no IMAP: `pop3` is a
  `provider` of a candidate and a `protocol` of a server. The UI offers
  POP3 when setting up by hand.
- `capabilities` on an account and on each account of `/v1/me`: what it
  can do beyond reading its inbox. `flags`, `folders` and `search` are
  new. A POP3 account has none of them. The UI offers no action an
  account cannot do, and the MCP server's `list_accounts` names what an
  account lacks as `unsupported`.
- `containers/production/`: Mailbox in operation from the published
  images, without a clone of the repository. `.env` names the version,
  the profile `https` puts Caddy in front with a certificate from Let's
  Encrypt. The MCP server is not part of it by default: each client starts
  one of its own, with its own token, against the service's address. `setup.sh` does the
  first start: the master key, the keys, the first administrator. Its
  README has the same steps by hand. It keeps the project name
  `benethos-mailbox`, so the data volume of the compose file before
  stays: copy its `secrets/master_key` over.
- MCP server instances beside the service in `containers/production/`,
  for clients that connect over HTTP. Each is a block in
  `compose.override.yaml` that extends `mcp.yaml`, with the profile
  `mcp`, one user's token and a bearer token of its own. It listens on
  `127.0.0.1`, or Caddy routes to it under a path of its own, such as
  `/mcp/agent`, by a file in `caddy.d/`.
- `MAILBOX_TLS` in `containers/production/.env`: where Caddy's
  certificate comes from. `acme` is Let's Encrypt as before, `internal`
  Caddy's own CA, `files` a certificate of your own in `secrets/tls/`,
  for a network without access from the internet.

- Settings and data in the folders of the operating system, for an
  installation without the repository: `%LOCALAPPDATA%\benethos-mailbox-service\`
  with `config` and `data` on Windows, `~/.config/benethos-mailbox-service/`
  and `~/.local/share/benethos-mailbox-service/` on Linux. A file named
  with `--env-file` comes first, then `config/benethos-mailbox-service/`
  or `data/benethos-mailbox-service/` in the working directory, as
  before.
- `benethos-mailbox-service paths` names the settings file, the data
  folder, the database and where the master key is.
- The MCP server reads an optional `.env`: `--env-file` or
  `MAILBOX_MCP_ENV_FILE`, else `config/benethos-mailbox-mcp/.env` in the
  working directory, else its config folder of the operating system. The
  environment wins over it.

- `service` on users and roles, in `POST`, `PATCH` and `PUT`: rights of
  the service, bound to no account. `accounts.connect`, `users.read`,
  `users.manage`, `webhooks.manage`, `audit` (below) and `admin` belong
  there, or single operations of them. `/v1/permissions` lists these
  groups as `service`.
- `accounts.connect`: `discover_account` and `create_account`, which
  were part of `accounts.manage`, and the sign-in with a code.
- `users.read`: `list_users`, `get_user`, `list_tokens`, `list_roles` and
  `get_role`, to see users and roles without changing them. `users.manage`
  keeps every right it had.
- Whoever connects an account gets `accounts.manage` on it, unless it
  holds that there already.
- `expires_at` on a grant, with a time zone, null for never. An expired
  grant grants nothing and stays until it is removed. A grant is handed
  out for no longer than the giver holds it. The editor has a field
  "Valid until", and the user's page marks an expired grant.
- `/v1/me` gives each account a `sending` list, one entry per grant that
  allows sending there: its `recipients`, `max_sends_per_day` and
  `sends_left`, how many more the limit allows now.
- The MCP server's `list_accounts` names these limits beside `send`, and
  warns of an account where the token may read mail and send it anywhere.
- The UI's New role page offers four templates that fill the form:
  Reader, Agent, Sender and Operator.
- `folders` on a grant: reading, writing and deleting mail only in these
  folders and their subfolders, named by role, name or id. A message or
  folder outside answers `404`, a move or a new folder outside `403`.
  Deleting to the trash stays allowed, reading the trash needs it in the
  list. Folder lists, message lists, the change feed and webhooks leave
  out the rest, and a reply or forward needs its original in reach. The
  editor has a field "Only in the folders".
- `GET /v1/audit` (`list_activity`): the audit of administration, newest
  first. Sign-ins, failed ones and refused tokens, and who changed users,
  passwords, tokens, roles, accounts and webhooks, with the user, the
  credential, the client address, the record touched, the outcome and
  what was done. Never a secret, never mail content, and a failed sign-in
  with a name that is no user's keeps no name. Filters `user`,
  `activity` (a name or its area), `record`, `after`, `before`. Kept for
  `MAILBOX_SERVICE_AUDIT_DAYS` days, as the audit of sends.
- `audit` in `service` reads it. `audit` in a grant stays the audit of
  sends. `/v1/permissions` lists `audit` among the groups of the service,
  with `list_activity` in the group.
- The UI has a page Audit under Service, and a user's page a card Recent
  activity, both for `audit` in `service`.
- Filters on the lists, as the UI has them. Each is optional, and a list
  without one answers as before. `GET /v1/sends` and
  `GET /v1/accounts/{id}/sends`: `user`, `outcome`, `recipient` (part of
  an address), `after` and `before` (a time with a zone).
  `GET /v1/users`: `name` (part of it), `role`, `disabled`, `ui_sign_in`.
  `GET /v1/accounts`: `address` (part of it), `provider`, `status`.
  `GET /v1/webhooks`: `url` (part of it), `account`, `failing`.
- A user in the answers of `/v1/users` says how it signs in to the UI:
  `has_password`, `must_change` (a password set for it, to be changed at
  the next sign-in) and `last_sign_in_at`. The schema is `UserInfo`, the
  fields of `User` and these three. The user's page in the UI names a
  password still to be changed.
- The UI shows a message's keywords in the list and adds or removes them
  on the message. Those starting with `$` stay as they are.
- `accounts` on `GET /v1/sends`: the audit of the named accounts alone,
  as `/v1/messages` and `/v1/changes` take it. An account the caller
  may not audit is left out without a word.
- `GET /v1/status` (`get_status`, in `accounts.read`): the sync worker
  and the accounts the caller may see the status of, as the UI's status
  page shows them. Per account its status, the last pass, the last error
  and whether it needs a look. Nothing is asked of a provider. The UI's
  status page needs `get_status` too, which `accounts.read` holds.

### Changed

- **Breaking:** `POST /v1/oauth/{provider}/start` is gone, and with it
  the right `start_oauth`. The provider sent the browser back to a page
  of the UI, so an API caller could start the sign-in but never finish
  it. The API signs an account in with a code
  (`POST /v1/oauth/{provider}/device`), the UI in a browser or with a
  code as before. A stored grant naming `start_oauth` keeps its other
  rights.
- **Breaking:** `DELETE /v1/users/{user_id}/tokens/{token_id}` answers
  `204` without a body, as every other delete does. It answered `200`
  with the token's record. The token stays in
  `GET /v1/users/{user_id}/tokens` with its `revoked_at`.
- `disabled` is no longer a value of an account's `status`: nothing
  ever set it. The values are `connected`, `needs_reauth` and
  `unreachable`.
- The OpenAPI document names on each operation the errors it can
  answer: `413`, `429` and `500` on every one, `404` and `409` where a
  record is touched, `501` and `502` where a provider is asked. Before,
  every operation named the same list, without the first three.
- A webhook's body carries text beyond ASCII as UTF-8, not as `\u`
  escapes. It is the same JSON, and the signature covers the bytes sent.
- A cursor of a JMAP account's message list from an earlier version
  answers `400 invalid cursor`: start the list again.
- What an account cannot do answers `501 not_supported` with the same
  message for every kind of account, e.g. "this account keeps no
  drafts". A change of a POP3 message answers `501` even when it would
  change nothing.
- A change and its record in the audit of administration are stored in
  one transaction. When the record cannot be written, the change is
  undone and the request fails with `500`. Before, the
  change stood and the log said `system.not_audited`. A user's deletion
  now removes its tokens, password, webhooks and the user in one step as
  well.
- `backup` writes format 2: the database is encrypted in blocks of 1 MiB
  from a copy beside the database, and `restore` and `backup verify`
  decrypt it block by block. Before, the database was held in memory
  twice. Backups of format 1 are still read. A backup of format 2 needs
  this version or later to be read.
- Rights that do not exist in a stored grant or role, e.g. of an older
  version, are logged once per user as the activity
  `users.unknown_rights`, not on every request.
- A Microsoft client secret without
  `MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID` stops the service: it would
  belong to no app. An empty secret counts as none.
- The sync worker takes up an account at once when it is connected, its
  servers or credential change, or it is verified after a rejected login.
  Before, it waited for its next round, 5 minutes by default: a mail that
  arrived in between never reached the change feed, and push started
  late.
- **Breaking:** `containers/dev/compose.yaml` hands the MCP server its
  API token as `MAILBOX_SERVICE_TOKEN`, the name the server reads. The
  variable `MAILBOX_MCP_API_TOKEN` is gone.
- **Breaking:** `containers/compose.yaml` moved to `containers/dev/` and
  builds from the repository only. `MAILBOX_SERVICE_IMAGE` and
  `MAILBOX_MCP_IMAGE` are gone: the published images run from
  `containers/production/`. The Dockerfiles are in `containers/images/`.
- **Breaking:** a key file in the data folder is refused
  (`MAILBOX_SERVICE_KEY_FILE` below `MAILBOX_SERVICE_DATA_DIR`). A copy
  of the folder would carry the key to the credentials with it. Move the
  file elsewhere, e.g. into the config folder that `paths` names.
- **Breaking:** `GET /v1/accounts` and `GET /v1/users` are paged like
  the other lists. They answer `{"items": [...], "next_cursor": ...}`
  instead of an array and take `limit` (1 to 200, default 50) and
  `cursor`. Accounts come by address, users by name, both regardless of
  case. The filters narrow the list before it is paged. The UI pages
  Accounts and Users the same way.
- The UI's filters have the API's query names: `user` on Sends and
  Audit, `recipient` on Sends. A kept link with `who` or `to` no longer
  filters.
- Minimum versions without a known vulnerability. `benethos-mailbox-service`:
  fastapi 0.133.0, starlette 1.3.1 (now named, fastapi asks for no safe
  version), python-multipart 0.0.31, cryptography 50, anyio 4.14.2,
  jinja2 3.1.6, dnspython 2.6.1. `benethos-mailbox-mcp`: starlette 1.3.1,
  anyio 4.14.2. An install from the lockfile, as the images do, had them
  already.
- The project is named Mailbox, its packages `mailbox-service`,
  `mailbox-client` and `mailbox-mcp`. The OpenAPI document's title is
  `mailbox-service`, the MCP server's `mailbox-mcp`. On PyPI and
  ghcr.io the names stay `benethos-mailbox-service`,
  `benethos-mailbox-client` and `benethos-mailbox-mcp`.
- A right of the service or `admin` in a grant's `allow` answers `400`,
  and a right on accounts in `service` as well. Stored rights move at the
  first start: what a grant named of the service goes to `service`, a
  grant with `accounts.manage` on every account gets `accounts.connect`.
  Nobody loses a right. The log names each user and role whose rights
  moved.
- `accounts.manage` is about existing accounts alone: `update_account`,
  `delete_account` and `verify_account`.
- On an IMAP server that keeps every folder below the inbox, such as
  `INBOX.Sent`, the folders right below it are at the top, as mail
  clients show them: `parent_id` is null for them. Their ids stay.
- A change that would leave no enabled administrator who can sign in to
  the UI answers `409`: disabling, deleting, taking `admin` or the UI
  sign-in away, directly or through a role. Where there is none to begin
  with, nothing is held back. `users set-password` on the host stays the
  way back.

### Fixed

- `GET /v1/sends` goes by its own right, `list_all_sends`, as the lists
  of messages and changes across accounts do. A grant naming that one
  operation got an empty list, one naming `list_sends` alone got every
  account's audit. Grants with the group `audit` were not affected.
- `backup FILE --recovery-key` is refused: the option belongs to
  `backup verify FILE`. Before, it was accepted and ignored, and the
  backup written with the master key the service holds.
- The days of the filter on the pages Audit and Sends start at midnight
  in the local time of the service's machine, the time the pages show.
  Before, they started at midnight UTC.
- A sign-in with a code survives a provider that is not reached for a
  moment: the poll answers `502 provider_unavailable`, the code stands,
  and the next poll waits longer. A token endpoint that answers `5xx` or
  `temporarily_unavailable` is `502 provider_unavailable` everywhere,
  not `502 provider_error`.
- The MCP server makes its REST client in its lifespan, one per server.
  It reads the service's address and token once, when it starts.
- Old records of the audit, the change feed and the audit of sends go
  when the service starts. Before, they waited for the first new record
  of their kind.
- A subject, a display name or a file name of an attachment that holds
  a control character is sent with a space in its place, as one with a
  line break already was.
- A line break in a user name, password or token is refused with `400`
  before the IMAP or POP3 login: it would have ended the command and
  started another. An SMTP address with a blank or a line break is
  refused with `400`. Before, it ended in `500`.
- A quote in a Microsoft search no longer ends its phrase: the rest of
  the text could pass for search syntax.
- The display name of an account is one line of at most 200 characters,
  else `400`. One stored with a line break made every send fail with
  `500`. It now goes out on one line.
- A line break in a name or an address, such as CR LF or U+2028, no
  longer starts a line of its own in the log. The log writes it as its
  escape.
- Connecting an account refuses an address that is none, e.g. without a
  domain or with a line break, with `400`. A host that is neither a
  name nor an IP address, e.g. `imap.example.org:993`, is refused with
  `400` before it is looked up. Before, it ended in `502`.
- The sync worker forgets a deleted account. It kept a note of each one
  for as long as the service ran.
- `openapi` and `keys generate` take `--env-file`, before or after the
  command, like every other command. They stopped with "unrecognized
  arguments".
- The audit of administration names the role of a `users.role_deleted`
  record. Its `record` was empty.
- `PUT /v1/accounts/{account_id}/drafts/{draft_id}` said the draft keeps
  its id. That holds for IMAP only: a Microsoft or JMAP draft is stored
  as a new message under a new id, which the answer names. The UI's
  "Save" and "Send" on an edited draft used the old id at Microsoft and
  JMAP and ended in `404`, with the draft saved and nothing sent. They
  now go on with the new id. The MCP server's `update_draft` says so.

## [0.2.0] - 2026-10-03

The status is alpha: usable with real accounts for testing. The API and
the configuration may still change. Stored data is carried forward by
migrations.

### Added

- `MAILBOX_SERVICE_AUDIT_DAYS` (90): how long the audit of sends keeps a
  record. `0` keeps every record, as before. Old records are purged as a
  send comes in, once an hour at most, and the log names the count.
- `MAILBOX_SERVICE_SYNC_WATCHERS` (50): how many accounts the sync worker
  watches over IMAP IDLE at once. Further accounts are polled only, and
  the log says so once per account.
- Requests are limited: 120 a minute per API token or UI session, and 30
  a minute per client address for requests without a credential, each
  with a burst of half as many. Past the limit the service answers `429`
  `rate_limited` with `Retry-After`. `/health` is not limited. Set by
  `MAILBOX_SERVICE_RATE_LIMIT_PER_MINUTE` and
  `MAILBOX_SERVICE_RATE_LIMIT_ANONYMOUS_PER_MINUTE`, `0` switches a
  limit off. Behind a reverse proxy set
  `MAILBOX_SERVICE_FORWARDED_ALLOW_IPS`, or every visitor counts as the
  proxy's address.
- `MAILBOX_SERVICE_IMAP_REQUESTS_PER_MINUTE` (60) and
  `MAILBOX_SERVICE_IMAP_BURST` (10): how fast the service sends requests
  to an account's IMAP server. An account's `max_requests_per_minute`
  still wins over the rate.
- Every other limit is a setting too, with the value it had:
  `MAILBOX_SERVICE_SIGN_IN_FAILURES` (10) and
  `MAILBOX_SERVICE_SIGN_IN_LOCKOUT_MINUTES` (15) for the lockout of a
  client address, `MAILBOX_SERVICE_SIGN_IN_NAME_WAIT` (60 seconds) for a
  user name, `MAILBOX_SERVICE_PASSWORD_HASHES_AT_ONCE` (2),
  `MAILBOX_SERVICE_SESSION_IDLE_HOURS` (8),
  `MAILBOX_SERVICE_DISCOVERY_PER_MINUTE` (10 per user),
  `MAILBOX_SERVICE_IMAP_ATTEMPTS` (3), `MAILBOX_SERVICE_IMAP_FIRST_PAUSE`
  (30 seconds) and `MAILBOX_SERVICE_IMAP_LONGEST_PAUSE` (900) for a
  server that does not answer. `docs/LIMITS.md` has every limit.

- A log page in the UI under Service, for a user with `admin` on every
  account: the newest 1000 lines of the service log since the start,
  newest first, with a search and the least level. Secrets are masked.
  The right `read_service_log` comes with `admin` alone and cannot be
  granted by name.
- `--env-file PATH` for every command of the service, before or after
  the command, and `MAILBOX_SERVICE_ENV_FILE`: the settings file to read.
  A file named this way must exist, and relative paths in the settings
  count from its folder. `serve` names the settings file it read at
  start.
- `GET /v1/sends` (`list_all_sends`, in `audit`): the audit of sends of
  every account the caller may audit, newest first, as the UI's sends
  page shows it.
- `GET /v1/webhooks/{webhook_id}` (`get_webhook`, in `webhooks.manage`):
  one of the caller's webhooks with its last 20 posts, each with the
  number of events, the receiver's answer and the error.
- `POST /v1/users/{user_id}/password` (`set_password`, in
  `users.manage`): a password for a user with UI sign-in, to be changed
  at its next sign-in. Without a password in the request the service
  makes a one-time password and answers it once. The rules are those of
  the UI: the caller covers the user, and neither the caller itself nor
  an API user gets one (`409`).
- `ui_sign_in` on a user, in `POST /v1/users`, `PATCH
  /v1/users/{user_id}` and every user in an answer: whether it may sign
  in to the configuration UI. Without it the user is an API user and
  works with tokens only. Switched off, its password is deleted and its
  UI sessions end. The UI asks for it when a user is made, shows API
  users with a tag and filters by it.
- Webhooks in the configuration UI: a list with the state of each, a
  page to create one that shows its secret once, and a page per webhook
  with its last deliveries. The service keeps the last 20 posts of each
  webhook: when, how many events, the receiver's answer and the error.
- A status page in the UI: each account with its status, last sync and
  last error, the sync worker, and the user's webhooks. It asks no
  provider. The sync state is kept in memory, so it starts empty.
- A recovery key page in the UI, for a user with `admin` on every
  account. It shows the key once, after the password is typed again, and
  the service log notes to whom. The right `show_recovery_key` comes
  with `admin` alone and cannot be granted by name.
- A change feed: `GET /v1/accounts/{account_id}/changes` and
  `GET /v1/changes` (`list_changes`, `list_all_changes`, both in
  `mail.read`) name each message created, updated or deleted since a
  `state`, oldest first, ids only. Without `since` the answer holds only
  the current state. `more` says to ask again at once. A state the feed no
  longer knows answers `410 changes_expired`. Changes come from the sync
  (IMAP), from Graph delta queries (Microsoft) and from the API.
- `MAILBOX_SERVICE_CHANGES_DAYS`: days a change is kept, 7 by default.
- On an IMAP server with CONDSTORE, flags another mail client changes
  reach the change feed as `message.updated`.
- Microsoft accounts reach the change feed: the sync worker now polls
  them too, at `MAILBOX_SERVICE_SYNC_INTERVAL`, with one Graph delta query
  per folder.
- Webhooks: `POST /v1/webhooks` registers a URL for events,
  `GET /v1/webhooks` lists the caller's own, `DELETE
  /v1/webhooks/{webhook_id}` removes one, all under the new right
  `webhooks.manage`. The answer to `POST` holds the signing secret, the
  only time it is shown. A host in the local network is allowed. Events:
  `message.created`, `message.updated`, `message.deleted`, `message.sent`
  and `account.needs_reauth`.
- The service posts events to each webhook, up to 100 in one JSON post,
  signed in `X-Mailbox-Signature` as `t=<unix time>,v1=<hex>`, the
  HMAC-SHA256 of `<unix time>.` and the body with the webhook's secret.
  A post the receiver does not answer with 2xx is tried again after 30
  seconds, then twice as long each time up to an hour, 8 times in all.
  Then its events are dropped and `last_error` says so. The settings
  `MAILBOX_SERVICE_WEBHOOK_ATTEMPTS`, `_FIRST_RETRY`, `_LONGEST_RETRY` and
  `_TIMEOUT` change that. Link-local, multicast and unspecified addresses
  are refused, redirects are not followed.
- The MCP tool `whats_new`: mail created, updated or deleted since the
  `state` of an earlier call, in one account or all. A token with
  `mail.read` gets it.

- The configuration UI signs in with a user name and a password. A user
  changes its own password under **Password** with the current one. A
  user with the new right `set_password` (in `users.manage`) sets another
  user's password on its page, within its own rights. That user must
  change it at the next sign-in. A changed password signs out every
  other session of its user. Passwords have 15 to 256 characters.
- A wrong user name and a wrong password answer alike. After ten failures
  in fifteen minutes a user name waits one minute, from any address, on
  top of the lockout per client address.

### Changed

- Every log line writes the time alike: ISO 8601, local, to the
  millisecond, with the offset, such as `2026-09-30T10:12:22.123+02:00`.
  The plain lines had a space instead of the `T`, the terminal and the
  log page no offset, a time inside a line was in UTC. The MCP server's
  log had no time at all.
- An `Idempotency-Key` sent before this version and sent again within
  its 24 hours answers `409 idempotency_conflict`, as if the request had
  changed: a request is fingerprinted anew. A `next_cursor` of the lists
  across accounts from before is refused once as belonging to another
  search. Start such a list again without the cursor.
- The service log writes what was done as one sentence per activity,
  each under a name of its own, `activity.<area>.<name>`, such as
  `activity.auth.signed_in` or `activity.users.token_revoked`. The areas
  are the parts of the service, and docs/LOGGING.md lists every name.
  The console and the log page show the source without the package's
  name. A line says who, what, to which record, from which client
  address, and why. A
  caller with a token is named with the token's name. `serve` logs where
  its settings came from, the database and its schema when it starts,
  instead of printing them, and logs when it stops. A migration of the
  schema is logged at start with its notes. Users, tokens, roles and
  accounts are logged when they are created, changed or removed, an
  OAuth sign-in when it starts, finishes or fails, an account's status
  when it changes, and a token that is refused because it is revoked or
  expired. A sent mail names the count of its recipients, a refused or
  failed send the error's code, never an address. Webhooks are logged
  when created or removed and when a post fails, gives up or goes
  through again, never with their URL. Each limit is logged once when it
  engages: a client address locked out after failed sign-ins, a user
  name slowed down, the discovery and the send limit, a request body too
  large. At `DEBUG` each sync pass with its counts, IDLE renewed, a token
  refreshed, a discovery by its domain, an Idempotency-Key replayed.
- A technical line of the service names its module in the package it
  moved to, such as `domain.sync.worker` for `domain.worker`.
- The MCP server logs at start which tools it serves, over which
  transport, for which service, and a warning for each tool that fails,
  with the tool's name and the service's error code, never its
  arguments. The MCP library logs from `WARNING` on, like httpx.
- The MCP server refuses a `MAILBOX_MCP_LOG_LEVEL` or `MAILBOX_MCP_PORT`
  it cannot use with a message, as it does `MAILBOX_MCP_TRANSPORT`.
  Before, it stopped with a traceback.
- The MCP server does not start without `MAILBOX_SERVICE_TOKEN` and
  names the variable. Before, it stopped with the service's `401`.
- The health check of the service image asks the port
  `MAILBOX_SERVICE_PORT` names. Before, another port made the container
  unhealthy for good.
- In `compose.yaml` the allowed Host values of the MCP server follow
  `MAILBOX_MCP_PORT`. Before, another port answered `421`.
- An HTML attachment reaches the model of the MCP server as the text a
  reader sees, as an HTML body does. Before, it came as markup with its
  hidden parts.
- `list_drafts` of the MCP server carries a `note` that `to` and
  `subject` may be the words of the mail a draft answers, as
  `search_messages` does for `from` and `subject`.
- The MCP server leaves out more hidden text of an HTML mail: a font
  below 2px, opacity below 0.1, text pushed far off the page, a box of
  height 0 with its overflow hidden, and text in the colour of its own
  background.
- The MCP server tells a slow answer of the service from a service that
  is not running: a request waits 30 seconds, an attachment 120. Before,
  a timeout said the service was not reachable.
- `update_draft` with the draft as it is stored, every attachment kept,
  stores nothing and answers the stored draft. Before, the provider
  stored it again. The UI did this check on its own so far.
- The OpenAPI document names `400` and `409` on every route under `/v1`,
  as the service answers them.
- A refused editor in the configuration UI is shown again with what was
  typed and the reason, and answers `400`: users, tokens, roles, an
  account's settings, webhooks and folders. The password is left out.
  Before, it went back to an empty editor with the reason alone.
- A cursor from another folder of an IMAP account answers
  `invalid cursor`, like every other cursor the service did not hand out.
- A new user is an API user unless `ui_sign_in` is set. Existing users
  with a password keep their UI sign-in, those without are API users.
  Setting a password for an API user is refused with `409`.
  `users set-password` on the host switches the UI sign-in on.
- The configuration UI has a lighter, bluish look. The sidebar shows only
  the pages the signed-in user may open, grouped as Mailboxes and
  Service.
- The overview of the UI starts with the signed-in user: roles, rights
  and the sign-in before this one. For a user who may list accounts it
  names the accounts that need attention, failing webhooks and the sync
  worker's last pass.
- Connecting an account in the UI starts with the address alone. The
  ways found follow, the recommended one first, setting up by hand
  folded below them. A refused connect shows the page again with what
  was typed, the reason under the password. An account's page shows its
  last sync, and an OAuth account can change its display name.
- A new user in the UI can get a one-time password, made by the service
  and shown once, to be changed at the first sign-in. A user's page
  shows its last sign-in. A new role has a page of its own.
- Every list in the UI that filters has the same filter bar: a search
  field, more filters folded, the active ones as chips that remove
  themselves. A page below another names the way back in a breadcrumb,
  a message has a link back to its list.
- Sends, users, accounts and webhooks in the UI have that filter bar.
  Sends are one list for every account the user may audit, filtered by
  account, who, outcome, days and recipient, and paged across accounts.
  `/ui/accounts/{account_id}/sends` leads there.
- The configuration UI no longer takes an API token to sign in. Tokens
  are for the API and the MCP server.
- `users create-admin` prints a one-time password instead of a token. The
  first sign-in to the UI asks for a password of one's own. A second user
  of the same name is refused. `users set-password NAME` gives a user a
  new one-time password, e.g. when the last administrator forgot theirs.
- The last two places with the old name use the new one. A draft marks
  what it replies to with `X-Mailbox-Service-Reference` (was
  `X-Mailbox-Api-Reference`), and a backup starts with
  `MAILBOX-SERVICE-BACKUP 1` (was `MAILBOX-API-BACKUP 1`). A backup
  made by 0.1.0 is refused. A draft saved by 0.1.0 loses its reference,
  and the old header stays in the mail when that draft is sent.
- User names are unique regardless of case, since a person will sign in
  with one. The database moves to schema 9. Of two users with the same
  name, the later one gets part of its id appended.

### Removed

- IMAP accounts with `auth: xoauth2` answer `501 not_supported`. Nothing
  renewed their access token, so the login was rejected within the hour
  and the account blocked. They come back with a token refresher.
- The built-in admin key `MAILBOX_SERVICE_KEY`. Every call is made by a
  user, so the audit names one. Make the first user with
  `users create-admin` and a token for the API on its page in the UI. A
  send from the UI has no token in the audit (`credential_id` null).

### Fixed

- A watched account no longer holds a thread of the pool that answers
  requests while it waits in IDLE. With many IMAP accounts, requests and
  pages of the UI had to wait for a free thread.
- The compose file caps the log Docker keeps of each container at 5
  files of 10 MB. Before, the log grew for as long as the container ran.
- The database file shrinks after an account is removed or old records
  are purged. Before, it stayed at its largest size for good. A database
  made by an earlier version is rewritten once when the service opens it,
  which takes a moment for a large one, and the log says so.
- A host in `MAILBOX_SERVICE_DISCOVERY_INTERNAL_HOSTS` matches however
  it is written, in Unicode or in punycode. Before, an internal host
  written in Unicode was refused as non-public when an account or
  autodiscovery named it in punycode, and the other way round.
- A command that cannot build the service, such as `serve` with a
  client secret file that is missing, closes the database again before
  it stops. Before, the connection stayed open until the process ended.
- The service log holds what the service writes. `serve` left the
  service's own records without a handler: sign-ins to the UI and
  changes to users were dropped, and warnings came without time or
  source. Now every line of the service and of uvicorn goes to stderr
  with time, level and source, at `MAILBOX_SERVICE_LOG_LEVEL`. The
  access log goes there too, not to stdout. At a terminal the lines are
  short and in colour, unless `NO_COLOR` is set. Each line has the date
  and the time to the millisecond, with its offset from UTC outside a
  terminal, and so does the log page.
- A user could disable itself and so lock out its own session and
  tokens. `PATCH /v1/users/{user_id}` now refuses that with `409`, as
  deleting oneself already was.
- `benethos-mailbox-service` requires fastapi 0.129.1, pydantic 2.12 and
  defusedxml 0.7.1 at least. With defusedxml 0.7.0, a broken autoconfig
  file ended discovery with an unhandled error. With an older fastapi,
  the served OpenAPI document differed from `docs/openapi.json`.
  pydantic 2.11 could not be installed beside the other minimums.
- The IMAP sync could miss a change in the folder its connection had
  selected last, e.g. a new mail in the inbox: the server answered STATUS
  for that folder from an older view. The sync now sends a NOOP first.
- A send the provider accepted answers with its result, even when the
  service cannot record the sent copy, the change or the audit entry
  afterwards. Before, such a failure answered `500`, stored nothing for
  the `Idempotency-Key`, and a retry with the same key sent the mail a
  second time.
- An unexpected error with one account or one webhook is logged and the
  sync worker and the webhook posts go on. Before, it ended both for the
  life of the process, while the API went on answering.
- A login the mail server refuses for now no longer blocks the account.
  IMAP answers with `[UNAVAILABLE]`, `[INUSE]`, `[LIMIT]` or
  `[SERVERBUG]`, or a text such as "too many connections", and SMTP
  answers with a 4xx code, now count as `502 provider_unavailable` and
  are tried again later. Before, they counted as a rejected credential
  and the account stayed blocked until it was verified.
- A user or role whose stored grant names a right that a release renamed
  stays manageable. Before, every change to it, its tokens and its
  password answered `400 unknown right`. New grants still refuse such a
  name.
- A user with `accounts.manage` or `admin` on named accounts can manage
  itself and hand out what it holds. Before, those groups name
  `create_account` and the like, which only a grant on `*` gives, so the
  user could not even rename itself.
- A mail from or to an address with an international domain is sent,
  with the domain in punycode in its headers and its Message-ID. Before,
  composing it answered `500`. An address whose local part goes beyond
  ASCII makes a message with UTF-8 headers, for servers with SMTPUTF8.
- `expires_at` of `POST /v1/users/{user_id}/tokens` needs a time zone,
  e.g. `2026-12-31T23:59:59Z`. Without one it answers `422`. Before, it
  answered `500`.
- The sends page of the UI lists the sends of deleted accounts too, for
  a user whose `audit` grant names every account, as
  `GET /v1/accounts/{account_id}/sends` does. Before, it listed existing
  accounts only.
- The names of users, tokens and roles are kept without the spaces
  around them, in the API as in the UI, and a user name has 200
  characters at most. Before, the API kept " Admin" with its space: it
  could not sign in, and "Admin" could be created beside it.
- A cursor of `GET /v1/messages` continues the search it came from and
  no other. With another `folder` or other search parameters it answers
  `400`. Before, it went on from its positions under the new parameters,
  and the folder of the new request was ignored. Cursors handed out
  before this version are refused once.
- An SMTP server that refuses an XOAUTH2 token counts as a rejected
  login, `502 provider_auth_failed`. Before, the service answered the
  server's challenge with the token again until smtplib gave up, and it
  counted as a failure of the server.
- A token made in the UI is valid for 1 day at least. Before, `0` made a
  token that had run out when it was shown.
- `port` and `smtp_port` in the settings of an IMAP account must be a
  whole number from 1 to 65535, else the account answers `400`. Before,
  a word answered `500`.
- `openapi` prints the document whatever key provider and OAuth app the
  settings name. Before, it failed when the key file or the client secret
  file was missing.
- A key provider whose content is no recovery key is named in the error,
  e.g. `the key file ... holds no recovery key`. Before, the error said
  only `not a recovery key`.
- The service refuses to start with a log level uvicorn does not know, a
  port outside 1 to 65535, or a longest webhook retry shorter than the
  first, and names the setting. Before, the log level ended in a
  traceback and the retry was capped quietly.
- `users` and `keys init` and `keys import` refuse to run with
  `MAILBOX_SERVICE_STORAGE=memory`, as `backup` did. Before, they
  reported success for a user or a data key that vanished with the
  command.
- A backup file that cannot be read or written, and a client secret file
  that is missing, are named in one line by the commands. Before, they
  ended with a traceback.
- A database of a newer schema, e.g. after a downgrade, is named in one
  line by every command. Before, each ended with a traceback.
- The database stores every time in UTC. A time with another offset was
  stored as given and compared wrongly with the others. The service
  itself always passed UTC.
- Sending from an IMAP account goes to the SMTP server while the IMAP
  server rests after it was unreachable. Before, the send was refused
  with "the mail server was unreachable".
- Verifying a Microsoft account asks Microsoft again for an access token
  when a refresh was refused before. Before, only a new sign-in or a
  restart of the service did.
- `has_attachments` means one thing in a list and in the message: a part
  a person sees as an attachment. An image the HTML shows in its place
  is none, a file marked inline, as Apple Mail sends a PDF, is one.
  Before, an opened HTML mail with inline images had attachments and the
  same mail in a list had none.
- `in_reply_to` of a message is one Message-ID, the first the header
  names. Before, a header the sender had folded came with its line break
  and every id in it.
- A top-level folder of a Microsoft account has `parent_id` null, as on
  IMAP. Before, it named the mailbox's root folder, which no list shows.
- `max_requests_per_minute` in the settings of an IMAP account must be a
  number above 0, else the account answers `400`. Before, a word or a
  negative number answered `500`.
- A message that another IMAP client removes while the service changes
  its flags is answered as not found, in `batch_messages` too. Before,
  it was missing from the answer.
- Moving a message whose Message-ID holds characters beyond ASCII on an
  IMAP server without COPYUID answers with the move. Before, the move
  went through and the request answered `500`.
- A search with text and `has_attachments=false` on a Microsoft account
  leaves out mail with attachments. Before, `false` was ignored there.
- On IMAP, a write the service tried again after the connection dropped
  answers with its result when the first try went through: a folder
  made, renamed or deleted, a message deleted. Before, it answered `409`
  or `404` for its own work.
- Replacing a draft that is gone answers `404` on IMAP accounts too, and
  stores nothing. Before, IMAP stored the new draft beside it and
  answered success, so a second draft appeared.
- Deleting a user removes its webhooks. Before, they stayed, posted
  nothing, and nobody could list or remove them. The database moves to
  schema 13, which drops those of users deleted before.
- `restore` refuses while the service runs on the database, as CONCEPT
  7.8 promised. A running service holds the lock file `mailbox.db.lock`
  beside its database. Before, on Linux the running service went on
  writing into the old file and the restore was lost at its next start,
  and on Windows the restore ended with a traceback.
- `restore` writes and migrates the backup beside the database first,
  then puts it in place in one step. Before, a crash in between left no
  database, and the next start created an empty one.
- `restore --recovery-key` no longer overwrites another master key the
  key provider holds, which the previous database needs. It refuses
  before restoring, and `--replace-master-key` overwrites it. The
  keyring provider now refuses to store over another key, as the file
  provider did.

### Security

- A valid API token passes while its client address is locked out for
  failed sign-ins, and clears no failures. Before, a lockout of an
  address refused every token behind it, so one client with a stale
  token stopped the others behind a proxy or NAT, and a working client
  reset the count of a guessing one.
- Renaming a user, or naming a new token of a user, is checked against
  the caller's rights on that user first. A caller who may not manage
  the user gets `403` and no longer learns from a `409` whether a name
  is taken.
- The access log writes the path of a request without its query, which
  held what a person typed, such as search terms.
- The service masks every secret it holds as `***` in its log and in
  error texts of the API, the UI and an account's last sync error:
  account passwords, OAuth tokens and client secret, webhook secrets.
  CONCEPT 7.4 promised this filter, but it was missing.
- IMAP reads have a limit. A message larger than 40 MB is refused with
  `502 provider_error`, as Microsoft accounts already did. In a list,
  headers beyond 256 KB are cut off.
- Discovery accepts only a host name as the domain. An address with a
  port, a path, invalid Punycode or whitespace answers `400 bad_request`.
  Before, a port or path went into the autoconfig URL, and invalid
  Punycode answered `500`.
- The check for public addresses takes an IPv6 address as public only
  inside `2000::/3`. Before, IPv4-compatible addresses such as `::a00:1`
  and site-local addresses passed. Webhook receivers are judged by the
  IPv4 address inside a NAT64 address.
- Every connection to an IMAP or SMTP server passes the host check again,
  and goes to the address it checked, with TLS verified against the host
  name. Before, the hosts of an account were checked only when it was
  created or changed, and each connection resolved the name anew. A host
  that now resolves to a non-public address answers `502 provider_error`.
  The IMAP probe of discovery connects to the address it just checked.
- A recipient pattern `*@domain` in a grant no longer accepts a local
  part with `%` or `!`, such as `bob%evil.org@domain`, which some servers
  route on to another host. Such an address needs its exact entry.
- An `Idempotency-Key` counts per account and user. Before, another user
  who sent the same key on the same account got `409
  idempotency_conflict`, e.g. a second MCP client sending the same mail.
  The database moves to schema 8, and the stored results of the last 24
  hours are dropped.
- The configuration UI keeps the message of a form in the session and
  shows it once. Before, it travelled in the URL as `?msg=` or `?err=`,
  and a link could put any text into the UI. The sign-in page takes only
  its own codes, `?notice=`. After an OAuth sign-in the provider's error
  text shows only for a sign-in the user started.
- `get_attachment` of the MCP server names the attachment's type outside
  the foreign-content marker only when it is a plain media type such as
  `image/png`. Any other value, which a sender may have chosen, counts as
  `application/octet-stream`.
- The MCP server sends its token over `http` only to this machine.
  `http` to another host needs `MAILBOX_SERVICE_ALLOW_HTTP=1`, else the
  server does not start. The compose file sets it for the network between
  the two containers.
- A Microsoft account takes its address from Graph `/me`, the mailbox's
  own address, no longer from the `email` claim of the ID token, which a
  tenant's administrators may set to anything. The sign-in asks for
  `User.Read` instead of `openid`, `email` and `profile`. Accounts
  connected before keep working. A new sign-in shows the new permission.
- A password beyond ASCII no longer leaks into an error. IMAP logs in
  with it by SASL PLAIN, where the server offers `AUTH=PLAIN`. SMTP and
  IMAP without it answer `400` that the login cannot carry it. Before,
  IMAP answered `500`, and SMTP answered `400` with a message that
  quoted one character of the password and its position.
- `get_attachment` of the MCP server hands an image to the model only up
  to 5 MB, larger ones by name. The PDF pages of one call share 12
  megapixels, so ten pages each come smaller than three. Before, an image
  of 10 MB and ten pages of 4 megapixels each went into one result.
- The MCP server no longer logs the URL of each request to the service
  at `INFO`. httpx wrote it, with search terms and message ids, into the
  log files of the MCP client.
- `keep_attachments` of `PUT /v1/accounts/{account_id}/drafts/{draft_id}`
  reads attachments of that draft alone. Before, a message id outside
  the drafts made the service fetch that message's attachment for a
  caller with the right to write drafts only, and the answer told
  whether the id existed.
- `PUT /v1/roles/{role_id}` needs the caller to cover every user who
  holds the role, as a change to those users would. Before, a delegated
  administrator could shrink a role that a stronger user held.
- An OAuth sign-in that comes back to another signed-in user answers as
  an unknown one and stays open for the user who started it. Before, it
  answered that someone else started it and ended it.
- A webhook may not post to the metadata services of AWS over IPv6
  (`fd00:ec2::254`) and of Alibaba Cloud (`100.100.100.200`). Their
  ranges stay open for receivers in a private network or a VPN.
- A request body larger than 40 MB is refused with `413
  payload_too_large`, in the API and in the UI, before the service reads
  it whole. Before, any size was read, and only a send checked the 25 MB
  of attachments afterwards.
- The grant editor of the UI takes 100 grants at most. Before, the row
  count came from the form unchecked, and a large one held up the
  service for minutes.
- A token revoked while a request with it was being checked stays
  revoked. Before, that request could save the token back as it had read
  it, and the revocation was lost.

## [0.1.0] - 2026-09-25

Pre-alpha. Not ready for production use: the API, the stored data and
the configuration may change without notice.

### Fixed

- `PATCH /v1/accounts/{account_id}/folders/{folder_id}` takes a role
  such as `archive` as the new `parent_id`, as creating a folder does.
- The start page of the configuration UI shows a right that covers only
  part of a group as that operation, as the user page does. Before, one
  operation showed as its whole group.
- `PATCH /v1/accounts/{account_id}` logs in to the provider only when
  the settings sent differ from the stored ones. Before, any `settings`
  in the body logged in, the same values included.
- A Microsoft account's keywords come back in lower case, as the other
  providers answer them. Renaming a top-level folder there no longer
  moves it. A move of a batch to several folders is refused per message,
  as on the other providers, not for the batch as a whole.
- A Microsoft account is left alone for as long as Graph's `Retry-After`
  asks, and a refresh token the provider refused is not sent again until
  the account is signed in anew.
- The next page of an IMAP folder asks the server for the older messages
  only, instead of reading every match and cutting the page here.
- A message of a Microsoft account deleted with `permanent=true`, and a
  draft there that is deleted or replaced, are gone for good. Before,
  one not in Deleted Items was only moved there, since that is what
  Graph's delete does outside the trash.
- A draft saved or a sent copy stored over a connection the IMAP server
  dropped right after the APPEND is stored once: the retry finds it by
  its Message-ID instead of storing it again.
- A connection dropped by the IMAP server during the login answers `502`
  (`provider_unavailable`) and is tried again on the next call. Before,
  it counted as a rejected credential and blocked the account until
  `verify`.
- Sending to an internationalised domain puts it in punycode on the SMTP
  envelope. An address with a local part beyond ASCII is sent with
  SMTPUTF8 where the server supports it, else refused with `400`. Before,
  both failed with `500`.
- Outgoing messages are composed 7bit clean: a body beyond ASCII is
  encoded, since the service asks no SMTP server for 8BITMIME.
- Keywords are set on an IMAP server that lists them in PERMANENTFLAGS or
  sends no PERMANENTFLAGS at all. Before, only `\*` counted, and such
  servers answered `501`.
- A credential encrypted with a key the service does not hold answers
  `500` (`credential_unreadable`) naming that key, instead of a failed
  decryption with the active one.
- Deleting an account forgets its `Idempotency-Key` results in the
  in-memory storage as well, as the database did.
- The sign-in page of the configuration UI leads back to the page that
  was asked for, with its query. After a posted form it leads to the
  start page. Before, it led to the path alone, and to a `405` after a
  form.
- A token's days valid on the configuration UI are bound to 3650. A
  larger number answered `500`.
- A reply's recipients are counted against the limit of 100 once they are
  taken from the original, not before.
- Cancelling an OAuth sign-in on the UI ends only a sign-in the caller
  started.
- Idle sessions of the configuration UI are swept at each sign-in.
- A missing attachment, draft or folder on an IMAP account answers `404`
  for that. Before, it was taken for a moved message: a sync ran and the
  answer said the message was not found.
- A list across accounts ends once every account still open has failed.
  An account that fails keeps its place while others deliver, as before,
  but no longer keeps the `next_cursor` alive forever with empty pages.
- The OAuth callback of a sign-in again needs the right that started it
  (`accounts.manage`), not the right to read the account.
- The configuration UI lists under a user's rights the limits of every
  grant that allows sending, `send_draft` included. Before, only `send`
  grants counted.
- Changing an account stores the new credentials before the record, so a
  failure between the two cannot leave settings without the credentials
  they need.
- The background watcher of an account ends as soon as the account is
  deleted, instead of logging a failure and waiting a minute first.
- `backup verify` without a file says how to use it. Before, it wrote a
  backup to a file named `verify`.
- `restore` moves a journal file left beside the old database along
  with it, so SQLite cannot roll it into the restored file.
- A truncated encrypted record, a key file that cannot be read and a
  credential store that does not answer are reported as what they are,
  instead of failing with a traceback.
- Autodiscovery keeps a mail server under an internationalised top-level
  domain such as `.рф`. Before, its punycode form was dropped as no host.
- A failure of the service's own database answers `500` with the code
  `storage_error` and the reason, a violated constraint `409`
  (`conflict`). Before, both were unhandled and the background sync
  stopped for good when an account was deleted during its sync.
- The MCP server's `--allowed-origins` without `--allowed-hosts` admits
  the hosts of those origins. Before, it answered every request with
  `421`, since no host was allowed.
- The MCP server tells the model what a `422` was about: the field and
  the reason, as `validation_error`. An answer that is not JSON is
  reported as `unexpected_response` instead of failing the tool.
- The MCP server reads an attachment only up to its limit of 10 MB and
  stops there. A PDF page is rendered within a budget of 4 million
  pixels, whatever size its MediaBox declares. An attachment with a
  charset Python does not know is read as UTF-8.
- The MCP server's bearer guard closes a websocket instead of passing it
  through unchecked.
- The MCP server quotes the ids a model hands it before they go into
  an API path.

### Security

- An `Idempotency-Key` belongs to the caller: the same key from another
  user answers `409` (`idempotency_conflict`) instead of the first
  caller's result.
- A source locked out after failed sign-ins stays locked out for its
  fifteen minutes. Before, a flood of failures from other addresses could
  push the lockout out of memory.
- A right on accounts that may not exist yet (`discover_account`,
  `create_account`, `start_oauth`) no longer makes every account visible:
  an account the caller has no other right on answers `404`, not `403`.
- The findings autodiscovery caches and the callers it counts are capped
  in memory.
- A NAT64 address (`64:ff9b::/96`) counts as public only when the IPv4
  address it carries is. Before, `64:ff9b::10.0.0.1` passed the check
  of autodiscovery and of an account's hosts as a public address.
- The MCP server puts the sender's words inside the `<mail-content>`
  marker in full: a message's date, from, to, cc, subject and attachment
  names as much as its body, and an attachment's filename. A list of
  messages carries a `note` that `from` and `subject` are the sender's.
  Before, only the body sat inside the marker.
- An HTML body cannot end a hidden element with an end tag of another
  name: `<div style="display:none">...</span> text</div>` kept `text`
  hidden in a mail client but the MCP server showed it. Now an end tag
  closes the innermost open element of its own name, and a stray one
  closes nothing.
- Listing the tokens of a user needs the rights that user holds, as
  creating and revoking them already did. Before, `users.manage` alone
  listed the token names and dates of any user, an admin's included.
- Guessed credentials are slowed down: a client address that fails to
  sign in ten times within fifteen minutes is locked out for fifteen
  minutes. On the API every request from it answers `429 rate_limited`
  with `Retry-After`, on the UI the sign-in page says so. A successful
  sign-in clears the count. Behind a reverse proxy, set
  `MAILBOX_SERVICE_FORWARDED_ALLOW_IPS` to the proxy's address, so the
  client address is read from `X-Forwarded-For`. Without it, every client
  behind the proxy counts as one.
- Every line break is refused in a header field of an outgoing message,
  not only CR and LF: `422` for a subject, a recipient name or an
  attachment name with a vertical tab, a form feed, NEL (U+0085) or a
  Unicode line or paragraph separator. A reply or a forward folds what the
  original carried in its subject or attachment names onto one line.
  Before, both answered `500`.
- The hosts in an account's settings (`host`, `smtp_host`) pass the same
  check as autodiscovery when the account is created or changed, before
  the first connection: a host that resolves to a private, loopback or
  link-local address is refused with `400`, unless it is listed in
  `MAILBOX_SERVICE_DISCOVERY_INTERNAL_HOSTS`. Before, anyone who could create
  or change an account could make the service connect into its own
  network. A host that does not resolve is refused with `400` as well.
- A request that fails validation (`422`) no longer comes back in the
  answer: `detail` carries `type`, `loc` and `msg` only, not FastAPI's
  `input` and `ctx`. Before, a wrong `POST /v1/accounts` returned the
  provider password it was sent, where proxies and client logs keep it.
- The database file is created readable by its owner alone (`0600`). An
  existing one that others may read is narrowed on start. On POSIX
  systems only.
- Search text with a line break or another control character is refused
  (`422`). Before, `q` could carry further IMAP commands into the
  account's session.

### Changed

- The MCP server's `--log-level` (and `MAILBOX_MCP_LOG_LEVEL`) takes
  `DEBUG`, `INFO`, `WARNING` or `ERROR`, in any case. Another value is
  refused at start instead of failing later.
- New API tokens are 64 characters after `mbx_` (were 43). Tokens made
  before stay valid.
- The service is now called `benethos-mailbox-service` (was
  `benethos-mailbox-api`). This covers the package, the command, the
  container image, the folders under `config/` and `data/`, and the entry
  of the master key in the OS credential store. Its settings start with
  `MAILBOX_SERVICE_` (was `MAILBOX_API_`). The MCP server reads
  `MAILBOX_SERVICE_URL` and `MAILBOX_SERVICE_TOKEN`.
- An account that has no credential of the kind its sign-in needs
  answers `409` (`credential_missing`). Before, it answered `500`
  (`credential_unreadable`), which stays for a credential that cannot be
  decrypted.
- A message without a recipient, one with more than 100 recipients or
  attachments over 25 MB is refused with `400` (`bad_request`) instead
  of `422`, on `send` and on the draft routes alike.
- A blank name for a user, a role or a token is refused with `400`, and
  so is a token `expires_at` that lies in the past.
- An IMAP account's `username` defaults to its address when left out, on
  create and when it is removed.
- The keywords `$seen`, `$flagged`, `$deleted` and `$recent` are refused
  with `422` on every provider: use `unread`, `starred` or a delete.
  Before, IMAP answered `400` and other providers stored them.
- A cursor that names no page answers `400` (`bad_request`) on every
  provider. Before, IMAP answered `404` and the memory provider failed.
- A missing drafts or trash folder answers `409` on every provider.
  Before, Microsoft answered `404`, and a batch delete failed as a whole.
- `folder_ids` with several folders answers `400` on every provider that
  keeps a message in one folder. Before, Microsoft moved to the first.
- Both packages ship the MIT license text.
- An account carries its `settings` (host, port, security, username,
  `smtp_*`), never a secret. Settings whose name looks like a secret
  (`password`, `secret`, `token`, `api_key`, ...) are refused with `400`:
  secrets go in `credentials`.
- Grants in responses carry `recipients` and `max_sends_per_day`, null
  where not set.
- `GET /v1/me` lists `accounts` as objects with `id`, `email`,
  `display_name` and `operations`, instead of a map from id to operations.
- New ids of accounts, users, tokens, keys and messages carry 64 random
  hex digits after their prefix (`acc_`, `usr_`, `tok_`, `key_`, `msg_`).
  Existing ids stay valid.
- Message ids of IMAP accounts are the service's own (`msg_…`) and stay the
  same when another client moves a message or the server renumbers a
  folder. Earlier ids are no longer accepted.
- Without `MAILBOX_SERVICE_KEY` and without any user, `/v1` answers
  `503 setup_required`.

### Added

- `PUT /v1/accounts/{account_id}/drafts/{draft_id}` takes
  `keep_attachments`, the ids of attachments of the stored draft that go
  into the new one. The MCP tool `update_draft` passes it on.
- Configuration UI: the grant editor shows the rights the MCP server uses
  (`mail.read`, `mail.write`, `drafts`, `send`) apart from the others. The
  tooltip of each group names the MCP tools it opens.
- Configuration UI: the user page shows the effective rights, the grants
  of the user and of its roles together. It lists them per account, with
  whole groups by name, the limits on sending and the warning where the
  user may read mail and send it anywhere. Only accounts the viewer can
  see are listed.
- MCP: every tool has a title and the hints read-only, destructive,
  idempotent and open world. `update_messages`, `update_draft` and
  `delete_draft` are idempotent. `list_accounts` is the only tool that
  stays inside the service.
- `folder_ids` of a message update and `parent_id` of a new folder take a
  role such as `archive` in place of a folder id, as `folder` of
  `list_messages` does.
- A token carries its `state`: `active`, `expired` or `revoked`.
- Each release publishes both packages to PyPI and both container images
  to `ghcr.io`, for `linux/amd64` and `linux/arm64`, under the same
  version.
- Accounts can connect by OAuth once the operator sets up an app for the
  provider (`MAILBOX_SERVICE_OAUTH_MICROSOFT_CLIENT_ID`, `_CLIENT_SECRET` or
  `_CLIENT_SECRET_FILE`, `_TENANT`). `POST /v1/oauth/{provider}/start`
  returns the provider's sign-in URL, to connect an account or, with
  `account_id`, sign it in again. The browser comes back to
  `/ui/oauth/{provider}/callback`. Only the refresh token is stored. The
  configuration UI offers "Sign in with Microsoft" when connecting and
  "Sign in again" on the account page. `MAILBOX_SERVICE_PUBLIC_URL` sets the
  address the redirect is built from.
- The `microsoft` adapter: Outlook.com and Microsoft 365 over Microsoft
  Graph, connected by OAuth. Folders, lists and search, messages,
  attachments, the source, flags, categories as keywords, moving,
  deleting, drafts and sending. Message ids stay the same when a message
  moves, search results included.
- A draft read with `get_message` carries its `reference`. A reference
  with `quote: false` keeps the link to the original without adding its
  quote, forwarded original or attachments again, so a draft can be
  replaced as a whole and stay in its thread. The configuration UI edits
  reply and forward drafts that way.
- Configuration UI under `/ui`. Not part of the OpenAPI document.
  - Sign in with an API token or the admin key. An overview of your
    accounts, rights and warnings.
  - Accounts: connect through autodiscovery or by hand, change, verify,
    remove.
  - Users, roles and their grants (with `recipients` and
    `max_sends_per_day`), tokens created (shown once) and revoked.
  - Mail: every inbox together, folders, search, a message as text,
    attachments and the original as downloads. Flags, moving and
    deleting, one message or the ticked ones. Folders created, renamed,
    moved and deleted. Writing, replying and forwarding with attachments,
    drafts saved, changed and sent, each send form with its own
    idempotency key.
  - The send audit of one account or of every account together.
- MCP server over streamable HTTP (`--transport streamable-http`, or
  `MAILBOX_MCP_*` in the environment), behind a bearer token
  (`MAILBOX_MCP_BEARER_TOKEN`, else `401`) and a Host/Origin check against
  DNS rebinding. Its container image `benethos-mailbox-mcp` is built with
  the service's and runs in compose with the profile `mcp`.
- Container image of the service (`containers/benethos-mailbox-service/`), for
  `linux/amd64` and `linux/arm64`, with a compose file that publishes the
  port on `127.0.0.1` only, and a GitHub workflow that pushes it to the
  GitHub container registry. See `containers/README.md`.
- `benethos-mailbox-service keys generate` prints a new master key for a key
  file or container secret and stores nothing.
- `GET /v1/me`: each account carries `warnings`, among them
  `read_and_send_anywhere` where the caller may read mail and send it to
  any address. The MCP
  server logs it at start.
- A mail or draft with `html` and without `text` gets a text part made
  from the HTML, without its hidden parts. Before, the text part was empty.
- MCP server: `send_message`, `create_draft` and `update_draft` take
  `html` besides `text`.
- Grants take `recipients` (addresses, `*@domain`, `*`) and
  `max_sends_per_day`, which narrow `send_message` and `send_draft`:
  `403 recipient_not_allowed`, `429 send_limit_reached` with
  `Retry-After`. A user with `users.manage` hands out sending only as
  narrow as its own.
- `GET /v1/accounts/{account_id}/sends`: every attempt to send, with user,
  token, recipients and outcome, never content. Right `list_sends`, group
  `audit`.
- MCP server: `list_folders`, `search_messages` and `get_message` besides
  `list_accounts`, which now says what may be done on each account. Only
  the tools the token's rights allow are offered. Mail content comes back
  as plain text inside `<mail-content>` markers, hidden HTML left out.
  stdio only for now.
- MCP server: `get_attachment` hands images over as images, PDF pages as
  PNG images, text types as text and other types by name, type and size.
- MCP server: `update_messages` marks read or unread, stars, moves (by
  folder id or role) and trashes up to 100 messages. `create_folder`
  creates a folder.
- MCP server: `list_drafts`, `create_draft`, `update_draft` and
  `delete_draft`. Drafts take plain text. A reply, reply to all or
  forward names its original with `original_id`.
- MCP server: `send_message` and `send_draft`, each with an
  `Idempotency-Key` derived from the call.
- Search filters on `GET /v1/accounts/{account_id}/messages` and
  `GET /v1/messages`: `from`, `to`, `subject`, `after`, `before` (days),
  `starred` and `has_attachments`, besides `q` and `unread`. `folder` on
  one account also takes a role such as `inbox`.
- `PATCH /v1/accounts/{account_id}/messages/{message_id}` sets `unread`,
  `starred` and `keywords` and answers the changed summary. Right:
  `update_message` (`mail.write`).
- `POST /v1/accounts/{account_id}/send` sends a message: `to`, `cc`,
  `bcc`, `reply_to`, `subject`, `text`, `html`, `attachments` (base64, 25 MB
  in all). The service sets From, Date and Message-ID and keeps a read
  copy in the sent folder. The answer names both and any refused
  recipients. Right: `send_message` (`send`). An account without an SMTP
  server answers `409`.
- `reference` on `POST .../send` replies to (`reply`, `reply_all`) or
  forwards (`forward`, with `forward_as` `inline` or `attachment`) a
  message of the account. The service sets the recipients of a reply,
  the subject prefix, In-Reply-To, References and the quote, and marks the
  original `$answered` or `$forwarded`. Needs `get_message` as well.
- Drafts: `GET`, `POST /v1/accounts/{account_id}/drafts`, `PUT` and
  `DELETE .../drafts/{draft_id}`. A draft takes the body of `send`,
  recipients optional, and is stored in the drafts folder. Its id is a
  message id and stays when the draft is replaced. Ids of other messages
  answer `404`. Right: `drafts`. A `reference` needs `get_message` as
  well.
- `POST /v1/accounts/{account_id}/drafts/{draft_id}/send` sends a draft as
  stored, dated now, then deletes it. A reply or forward marks its
  original. Takes `Idempotency-Key`. Right: `send_draft` (`send`).
- `Idempotency-Key` on `POST .../send`: the same key within 24 hours
  returns the first result instead of sending again. With a different
  message it answers `409 idempotency_conflict`.
- `PATCH /v1/accounts/{account_id}` changes the display name, settings
  (merged, `null` removes one) or credentials. New settings or credentials
  are tried first. Right: `update_account` (`accounts.manage`).
- IMAP accounts take an SMTP server for sending: `smtp_host`, `smtp_port`,
  `smtp_security` (`tls` or `starttls`), optionally `smtp_username`. The
  password is the IMAP one. Discovery fills them in, and creating or
  verifying an account logs in over SMTP too.
- `POST /v1/accounts/{account_id}/folders` creates a folder, subscribed,
  in the account's personal namespace. `PATCH .../folders/{folder_id}`
  renames or moves it, `DELETE` deletes it when it is empty and has no
  subfolders. Folders with a role answer `409`. Rights: `create_folder`,
  `update_folder` (`mail.write`), `delete_folder` (`mail.delete`).
- `POST /v1/accounts/{account_id}/messages/batch` applies one action,
  `update` with `changes` or `delete` with `permanent`, to up to 100
  messages and answers a result per id. Needs `batch_messages`
  (`mail.write`) and the right of the single operation.
- `DELETE /v1/accounts/{account_id}/messages/{message_id}` moves a message
  into the trash (`delete_message`, `mail.write`). `?permanent=true`
  deletes it for good and needs `delete_message_permanent` (`mail.delete`).
  `409` when there is no trash folder or the message is in it already.
- The same `PATCH` with `folder_ids` moves a message. Its id stays. An IMAP
  server needs `MOVE` or `UIDPLUS` for it, otherwise `501 not_supported`.
- Messages carry `keywords`, named as in JMAP: `$answered`, `$forwarded`,
  `$draft` and the provider's own.
- Folders carry `subscribed`: whether the folder is subscribed on the IMAP
  server, which decides whether mail clients such as Outlook show it.
  `null` where the provider has no subscriptions.
- A sync worker runs with `serve`: it watches the inbox of IMAP accounts
  over IDLE and polls the other folders, every 5 minutes by default
  (`MAILBOX_SERVICE_SYNC_INTERVAL`, `MAILBOX_SERVICE_SYNC_IDLE`). Accounts that need
  a new credential are left alone.
- `config/benethos-mailbox-service/.env.example` lists every setting of the
  service with its default. The service reads `.env` from that folder,
  relative to the working directory.
  `serve` names the database it uses.
- `POST /v1/discovery` with `{"email": ...}` returns ways to connect the
  address, best first: servers with port and encryption, the credential to
  ask for, hints, whether the answer is `confirmed`, and `settings` for
  `POST /v1/accounts`. Sources: built-in presets, the domain's autoconfig
  file, Thunderbird's ISPDB, the MX record. IMAP servers are asked for their
  capabilities without a login. `sources` reports what each source found.
  Right: `discover_account` (`accounts.manage`) on every account.
- `MAILBOX_SERVICE_DISCOVERY_ISPDB=false` switches ISPDB off,
  `MAILBOX_SERVICE_DISCOVERY_INTERNAL_HOSTS` (a JSON list) allows hosts with
  private addresses.
- `429 rate_limited` with `Retry-After`: more than 10 discoveries per minute
  by one user.
- Creating an account logs in first. Nothing is stored unless the provider
  accepts the credential: a rejected login answers `502
  provider_auth_failed`, a missing credential `400`.
- `POST /v1/accounts/{account_id}/verify` logs in afresh, clears a rejected
  login and updates the status. Right: `accounts.manage`.
- `GET /v1/messages` lists messages across accounts, newest first, with the
  same filters as one account plus `accounts` and a folder role. Accounts the
  caller may not read are left out. An account that fails is named in
  `incomplete` and keeps its place for the next page.
- Every message carries its `account_id`.
- IMAP special folders without SPECIAL-USE flags are recognised by their
  German or English name (Gesendet, Entwürfe, Papierkorb, Spam, Archiv, ...).
- Internationalised domains in addresses are returned in Unicode. A `Date`
  header without a zone is returned as UTC.
- IMAP accounts are paced by a rate limiter (setting
  `max_requests_per_minute`, default 60). A rejected login is not retried
  until the credential changes. Timeouts and dropped connections are retried
  with backoff, then the server is left alone for a pause that grows from 30
  seconds up to 15 minutes. The client identifies itself with IMAP `ID`.
- Account status `unreachable`. The status follows the provider: a rejected
  login sets `needs_reauth`, an unreachable server `unreachable`, success
  `connected`. Errors of an unreachable server carry the code
  `provider_unavailable`.
- IMAP accounts (`provider: imap`), read-only: folders with their roles,
  messages newest first with cursor paging, unread and text filters, single
  messages with text, HTML and attachments. Settings `host`, `username`,
  `port`, `security` (`tls` or `starttls`) and `auth` (`password` or
  `xoauth2`), credential `password` or `access_token`. Reading never marks a
  message as read.
- `GET .../messages/{message_id}/raw` returns the RFC 822 source,
  `GET .../messages/{message_id}/attachments/{attachment_id}` an attachment.
- `benethos-mailbox-service backup FILE`, `backup verify FILE` and
  `restore FILE`: encrypted backups of the whole database, opened with the
  master key or, with `--recovery-key`, the recovery key.
- Accounts take `credentials` on creation. They are stored encrypted and
  never returned. An account lists only which credentials it has.
- `benethos-mailbox-service keys init` creates the keys and prints the recovery
  key once, `keys import` stores the master key from a recovery key.
- Master key providers: the OS credential store (default), a key file, or
  `MAILBOX_SERVICE_MASTER_KEY`.
- Accounts, users, roles and tokens are stored in SQLite in
  `data/benethos-mailbox-service/`, relative to the working directory. `MAILBOX_SERVICE_DATA_DIR` moves it,
  `MAILBOX_SERVICE_STORAGE=memory` keeps nothing.
- `benethos-mailbox-service users create-admin` creates a user with every right
  and prints its token once.
- Users with roles and grants per account and per operation:
  `/v1/users`, `/v1/roles`.
- API tokens per user: `/v1/users/{user_id}/tokens`. A token is shown once on
  creation and can expire and be revoked.
- `/v1/me` returns the caller and its effective rights, `/v1/permissions`
  the catalogue of rights and groups.
- A caller can only grant rights it holds, and only manage users whose rights
  it holds.
- Rights are checked on every `/v1` request, per account and per operation.
  An account without a grant answers `404`, a missing right `403 forbidden`.
  `list_accounts` returns only the accounts the caller may read.
- Every `/v1` operation carries its required right as `x-permission` in the
  OpenAPI document.
- Two distributions in one uv workspace: `benethos-mailbox-service` (the service)
  and `benethos-mailbox-mcp` (the MCP server, a REST client only).
- MCP server skeleton over stdio or streamable HTTP with a first tool,
  `list_accounts`. Configured by `MAILBOX_SERVICE_URL` and `MAILBOX_SERVICE_TOKEN`.
- REST skeleton on FastAPI: `/health`, account CRUD, folder list, message list
  with cursor pagination and filters, single message.
- Bearer authentication on every `/v1` route.
- In-memory provider for tests and local development.
- OpenAPI 3.1 document with stable `operationId`s, the `bearerAuth` scheme
  and documented error responses. `benethos-mailbox-service openapi` prints it,
  and `docs/openapi.json` holds the current version.
- One error envelope `{"error": {"code", "message"}}`, authentication errors
  included.

[Unreleased]: https://github.com/benethos-hub/mailbox/compare/v0.19.0...HEAD
[0.19.0]: https://github.com/benethos-hub/mailbox/compare/v0.18.1...v0.19.0
[0.18.1]: https://github.com/benethos-hub/mailbox/compare/v0.18.0...v0.18.1
[0.18.0]: https://github.com/benethos-hub/mailbox/compare/v0.17.2...v0.18.0
[0.17.2]: https://github.com/benethos-hub/mailbox/compare/v0.17.1...v0.17.2
[0.17.1]: https://github.com/benethos-hub/mailbox/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/benethos-hub/mailbox/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/benethos-hub/mailbox/compare/v0.15.2...v0.16.0
[0.15.2]: https://github.com/benethos-hub/mailbox/compare/v0.15.1...v0.15.2
[0.15.1]: https://github.com/benethos-hub/mailbox/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/benethos-hub/mailbox/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/benethos-hub/mailbox/compare/v0.13.1...v0.14.0
[0.13.1]: https://github.com/benethos-hub/mailbox/compare/v0.13.0...v0.13.1
[0.13.0]: https://github.com/benethos-hub/mailbox/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/benethos-hub/mailbox/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/benethos-hub/mailbox/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/benethos-hub/mailbox/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/benethos-hub/mailbox/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/benethos-hub/mailbox/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/benethos-hub/mailbox/compare/v0.7.5...v0.8.0
[0.7.5]: https://github.com/benethos-hub/mailbox/compare/v0.7.4...v0.7.5
[0.7.4]: https://github.com/benethos-hub/mailbox/compare/v0.7.3...v0.7.4
[0.7.3]: https://github.com/benethos-hub/mailbox/compare/v0.7.2...v0.7.3
[0.7.2]: https://github.com/benethos-hub/mailbox/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/benethos-hub/mailbox/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/benethos-hub/mailbox/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/benethos-hub/mailbox/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/benethos-hub/mailbox/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/benethos-hub/mailbox/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/benethos-hub/mailbox/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/benethos-hub/mailbox/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/benethos-hub/mailbox/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/benethos-hub/mailbox/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/benethos-hub/mailbox/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/benethos-hub/mailbox/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/benethos-hub/mailbox/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/benethos-hub/mailbox/releases/tag/v0.1.0
