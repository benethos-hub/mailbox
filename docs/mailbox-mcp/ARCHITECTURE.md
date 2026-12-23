# Architecture of the MCP server

The modules of `mailbox-mcp`: section 3.3 of the
[architecture](../mailbox-service/ARCHITECTURE.md). The shape, the
layers of the service and the rules for every package (sections 5
to 17) are there.

## 3.3 The MCP server

The MCP server is a package of its own, built on the client. It
cannot import the service, and `tests/test_boundary.py` checks that.

```
packages/mailbox-mcp/
  src/benethos_mailbox_mcp/
    __main__.py         # python -m, calls cli/
    icon.png            # the server's icon, 64 by 64, made by
                        #   assets/build.py --icon
    cli/                # the command line
      __init__.py       # main(): the program named first, its settings
                        #   read, the log, the tokens noted for masking,
                        #   then the program's start. --list-tools
                        #   prints the tools and starts nothing
      options.py        # the programs (PROGRAMS), the token program
                        #   without a sub-command, and the options of
                        #   each over its settings
      others.py         # what stops a program at its start:
                        #   MAILBOX_MCP_CALLERS, and a setting only
                        #   another program has
      log.py            # the log in the lines of mailbox-common, the
                        #   libraries held at WARNING
    programs/           # the three programs, a folder each with its
                        #   settings and its start
      token/            # the server with its one token
        settings.py     # TokenSettings: the shared ones, the transport,
                        #   the two tokens, the files to attach
        start.py        # serve(): the service as the settings name it,
                        #   why it may not serve as set, the catalogue or
                        #   the server with the token's rights asked at
                        #   start, over stdio or HTTP
      passthrough/      # each caller with an API token of its own
        settings.py     # PassthroughSettings: the shared ones, over
                        #   HTTP alone, rights asked again after a
                        #   second or more, how many files it fetches
                        #   at once for one caller
        start.py        # serve(): the service asked nothing at start,
                        #   the door of the callers. with_callers() and
                        #   served(), which the oauth program shares
      oauth/            # each caller with the token of a connected app
        settings.py     # OAuthSettings: those of pass-through, and the
                        #   public address and the authorization server
        start.py        # serve(): pass-through's start with a way of
                        #   its own and the protected resource
    serving/            # a running server
      server.py         # start: what the token may do, asked at the
                        #   service, and the service's version from
                        #   /v1/health, for server_status, then build_server: the MCP
                        #   library's server with every tool registered
                        #   once, a client listing those its caller is
                        #   offered, each logged when it fails.
                        #   build_passthrough: the same for callers that
                        #   bring their own tokens, API tokens or in the
                        #   oauth program those of connected apps, each
                        #   request served as the caller the door named.
                        #   Server: its class, Offering.
                        #   icon: icon.png as the server info names it
      catalogue.py      # build_catalogue: every tool, none run but
                        #   server_status (CATALOGUE).
                        #   tools_json: the tools as a client of a
                        #   program lists them, its record
                        #   docs/mailbox-mcp/mcp-tools-<program>.json
      wording.py        # by_url: a tool as passthrough and oauth list
                        #   it, a file to attach by its content or a
                        #   URL, never a path (BY_URL of tools/compose)
                        #   worded: the same, and the largest file a
                        #   server hands over where that is set
      instance.py       # what one server knows while it runs
                        #   (Instance): server_status's view of it,
                        #   where files are attached from, the largest
                        #   file it hands over, the caller of the
                        #   request (caller())
      rights.py         # Rights: the token's rights asked again while
                        #   it runs in the token program, the tools
                        #   offered changed to match
      listeners.py      # the clients told that the tool list changed:
                        #   their connections, the announcement, the
                        #   bus of listen streams, and the answer to a
                        #   call of a tool taken away (withdrawn)
      stdio.py          # the server over stdio
      http.py           # the server over streamable HTTP (uvicorn),
                        #   behind the bearer guard or the door
      guards.py         # refusal: the one rule of the binds and hosts
                        #   a program may serve on, the
                        #   Host and Origin checks, the bearer guard of
                        #   the token program
      writing.py        # in_pieces: an answer written piece by piece,
                        #   as fast as its client takes it and only for
                        #   so long. answered: the tools told of its end
      door.py           # in passthrough and oauth the door
                        #   that lets in each caller by its own token
      sessions.py       # how many MCP sessions a user keeps open there,
                        #   counted by the answers of the MCP library
    callers/            # who a tool runs for
      caller.py         # the caller (Caller): the REST client of its
                        #   token, the tools it is offered, what the
                        #   service said of that token, and the subject
                        #   a session belongs to
      store.py          # Callers: in passthrough and oauth
                        #   those that bring their own tokens, kept by
                        #   the token's digest, refused tokens
                        #   remembered, bounded
      way.py            # Way: which tokens a program lets in
      protected.py      # oauth: Protected, the 401 that names
                        #   where to sign in, and serve_document, the
                        #   document of the protected resource
    tools/              # one module per kind with its part of TOOLS,
                        #   and what the kinds share
      base.py           # Tool, reads()/changes(), result(): text,
                        #   images and a file (File),
                        #   client(): the one the server set
                        #   around the call, its own in token, the
                        #   caller's in passthrough and oauth, the
                        #   arguments the kinds share (AccountId,
                        #   MessageId, AttachmentId, DraftId, FolderId,
                        #   Limit, Cursor)
      answered.py       # the end of the answer a call is part of
                        #   (Answer), for what is held until then
      turns.py          # one turn at a time, shared out by caller
                        #   (Turns), as handover gives them out
      compose.py        # what drafts and sending share: addresses, the
                        #   message a tool's arguments describe, and
                        #   those arguments (Addresses ... AttachFrom)
      accounts.py       # list_accounts, which reports the kinds
      reading.py        # folders, search, a message, a thread, what
                        #   is new,
                        #   attachments, a link to one for another
                        #   service
      handover.py       # how an attachment leaves beyond its text: the
                        #   pages of a PDF within their time, the file
                        #   itself one at a time until its client took
                        #   it, under a name and a type of the
                        #   server's. No tool of its own
      writing.py        # change messages, create, rename or move a
                        #   folder
      drafts.py         # list, write, replace, delete drafts
      sending.py        # send a mail, send a draft, at once or through
                        #   the outbox, the outbox listed, a send cancelled
      status.py         # server_status: what runs, from memory, and
                        #   the service as the server last saw it
                        #   (Running, Seen), which saw and
                        #   seen_at_start keep
    rendering/          # what the model sees, each module a namespace
      mail.py           # what the model sees of mail, marked as foreign
      marker.py         # the marker around what a stranger wrote, which
                        #   no text inside closes
      outbox.py         # what the model sees of the outbox: a send put
                        #   into it, its jobs and what their states mean
      answers.py        # what a tool answers as JSON, by name: one
                        #   TypedDict per answer, the output schema
      pdf.py            # PDF pages as PNG (pypdfium2)
      images.py         # the size of an image from its header, and
                        #   the types, the bytes and the longest side
                        #   handed over
    attach/             # a new file to attach by its source
      sources.py        # read from the folders or fetched below an
                        #   address, as the settings allow (Allowed)
      folders.py        # read from the folders of
                        #   MAILBOX_MCP_ATTACH_DIRS
      fetch.py          # fetched below an address of
                        #   MAILBOX_MCP_ATTACH_URLS, or of the caller's
                        #   in passthrough and oauth, and how many at
                        #   once (httpx)
      refusals.py       # each refusal as a ToolError, and the size the
                        #   service takes (MAX_BYTES)
    service/            # the way to the REST API
      client.py         # the client package's MailboxClient, the
                        #   one way to the REST API, and the service
                        #   as a program's settings name it
                        #   (environment_of)
      models.py         # the client package's records
    settings/           # what the programs share of their settings
      config.py         # where the settings file is, APP, the program's
                        #   name, variable(): a setting's name in the
                        #   environment, load_settings() of a program,
                        #   written(): settings unchecked, by which a
                        #   relative path counts from the file's folder
      base.py           # Base: the settings every program shares, the
                        #   address and port, the log, the rights'
                        #   interval, the service, the catalogue, how
                        #   many files it fetches at once, the largest
                        #   attachment handed over as a file (FILE_BYTES,
                        #   MAX_FILE_BYTES)
      fields.py         # the kinds of value and their rules: folders
                        #   to attach from, addresses, a token's file
      seen.py           # which settings are set at all, by name, for a
                        #   program to refuse another program's
    errors.py           # ToolError with the kind of its failure, the
                        #   client's errors turned into one for the
                        #   model, why one failed for the log
                        #   (reason), what one tells of the token's
                        #   rights
```

Each folder is a package entered through its `__init__.py`, which
names what others may use. The folders stand in lines,
each importing only lines below:

```
 cli
 programs
 serving
 callers · tools
 rendering · attach
 service
 settings
 errors
```

`tests/test_architecture.py` of the MCP package keeps the folders in
these lines, the modules of each folder in lines of their own, each
folder behind its entry, and one home per library, a module or a
folder.
The command line imports nothing of `tools`: the tools and what the
token may do are `serving`'s.

**The source of a line of the log is its module**, as in the service
([LOGGING.md](../mailbox-service/LOGGING.md) 3 and 6): one logger per
module, `logging.getLogger(__name__)`, such as
`benethos_mailbox_mcp.serving.rights`. Only `cli/log.py` names other
loggers, those of the libraries it holds at WARNING.
`tests/test_logging.py` keeps it.

**A tool of the MCP server** is a function in `tools/<kind>.py` with
its line in that module's `TOOLS`: its title, the rights it needs, and
whether it is read-only, destructive or idempotent. The server
registers every tool and offers one only to a caller whose token holds
one of those rights. The catalogue offers every tool. The
function is thin: it names what it wants in its own terms, the client
package makes the request, and `rendering/mail.py` shapes what the model sees, with
mail content inside the foreign-content marker. An answer in JSON is a
`TypedDict` of `rendering/answers.py`, filled by `rendering/mail.py`, and
for the outbox by `rendering/outbox.py`. A tool never spells
out a path, a query name or a field of the API, and never speaks HTTP
itself. Its docstring is the description the model reads. An argument
may carry a description of its own and its bounds, in `Annotated` with
`Field`. The server checks the bounds before the tool runs. Its test is
in `tests/tools/`, against `httpx.MockTransport`. The tables of the
package's README and of the root README name it, and
`docs/mailbox-mcp/mcp-tools-<program>.json` holds it as a client of
each program lists it
(`test_tools_snapshot.py`). The manifest of the Claude Desktop bundle,
`.github/publish/mcpb/manifest.json`, lists it with the first sentence
of its description (`test_mcpb.py`).
