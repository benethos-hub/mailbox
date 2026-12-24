# Memory

How much memory the service and the MCP server took in a measured run,
the limits the compose files of this repository put on their
containers, and the two alerts on the memory of the service.

A limit here is a net for the host. A container that grows without end
is ended before the machine runs short of memory. It is no sizing: it
does not say how much an installation needs. The numbers of sections 3
to 5 are what a limit is raised or lowered by.

**Decided 2026-12-23:** a container of the service gets 2 GiB and every
container of the MCP server 1 GiB, as a net for the host and not as a
sizing. An alert fires when the process of the service holds more than
1.5 GiB for 15 minutes, and a second one when it holds more than
200 MiB above its value of 24 hours before, for 15 minutes as well. A
third one fires when it started three times within an hour. The
containers of the agents get no limit yet.

## 1. The limits

| Container | Limit | Written as |
|---|---|---|
| the service | 2 GiB | `mem_limit: 2g` |
| the MCP server, each instance and each of its three programs | 1 GiB | `mem_limit: 1g` |
| `tools` of the two demos, which runs the service's image | 2 GiB | `mem_limit: 2g` |

They stand in the compose files of five folders under `containers/`:
`production/mailbox-service`,
`production/mailbox-service-with-mcp-connector`, `demo/mailbox-service`,
`demo/mailbox-service-with-mcp-connector` and
`development/mailbox-service`. In the two production folders the limit
of the MCP server stands in `mcp.yaml`, the template every instance
extends, so an instance of `compose.override.yaml` has it without a
line of its own. `tests/test_memory_limits.py` holds every container of
the two images to its limit.

No limit stands on Caddy, PostgreSQL, Hydra and Stalwart, nor on the
containers of the agents. The agents' live setup, the security test and
the three test folders have none either.

`mem_limit` is the key docker compose applies by itself, without a
swarm. It counts the memory of the whole container: the process, the
page cache of its files and what the kernel holds for it.
`memswap_limit` stands beside it with the same value and keeps the
container out of the swap of the host. Without it Docker lets a
container use as much swap again as its limit. Measured 2026-12-24 on a
host with 12 GiB of swap: a container with `--memory 128m` alone took
248 MiB until it ended, with `--memory-swap 128m` beside it 120 MiB.

### Past a limit

The kernel ends the process, and `restart: unless-stopped` starts the
container again. Both the service and the MCP server carry that policy
in all five folders. The `tools` container of the demos carries none:
it runs one script and ends by itself.

A container that needs more than its limit is therefore started again
and again until the limit is raised. `docker events --filter event=oom`
names each time as it happens, and `RestartCount` of `docker inspect`
counts the starts. A restart for another reason counts there as well,
such as the MCP server waiting for the service after `docker compose
up`.

### Raise a limit

In a production folder the limit changes in `compose.override.yaml`,
beside `compose.yaml`, so an update of the folder keeps it:

```yaml
services:
  mailbox-service:
    mem_limit: 4g
    memswap_limit: 4g
```

Name both: Docker makes no container whose `mem_limit` is above its
`memswap_limit`, and the one of `compose.yaml` stays otherwise.

An instance of the MCP server names its own limit in its block of the
same file, which replaces the one of `mcp.yaml`. `docker compose up -d`
applies it. With another limit of the service, the 1.5 of the alert
`MailboxMemoryHigh` changes as well (section 6), and again after every
print of the file.

## 2. The measured run

Measured 2026-12-23, 08:44 to 12:24 UTC, on commit `a3c264fe`.

- The demo of `containers/demo/mailbox-service`, with the images built
  from the repository: the service on SQLite with Python 3.15.3, the
  MCP server's program `token` over streamable HTTP, Stalwart v1.3.2
  as the mail server, two IMAP accounts with invented mail.
- Docker 29.10.2 on Linux in WSL2, 24 CPUs, 48 GB of memory, no limit
  on a container.
- The load: 93,337 calls, about 7.8 a second. Two readers on the REST
  API, two clients of the MCP server, a send a minute, and pages of a
  PDF as images.
- Three settings away from their defaults, so the load was not held
  back: `MAILBOX_SERVICE_RATE_LIMIT_PER_MINUTE` `0` in place of `120`,
  `MAILBOX_SERVICE_SYNC_INTERVAL` `30` in place of `300`, and
  `MAILBOX_SERVICE_IMAP_REQUESTS_PER_MINUTE` `1200` in place of `60`.
- One sample a minute, of `docker stats` and of the service's own
  figures of `GET /v1/metrics`.

The mail server of the demo refused 63 of the 149 sends with a limit of
its own, and 1,154 of the 3,975 calls of `get_attachment` asked for the
pages of an invented invoice that is no PDF. Both belong to the setup
and stay in the count of calls.

The commit lies before `get_attachment` handed over a file itself.
Section 5 has that measurement.

## 3. What each container took

`docker stats`, the median in MiB:

| Container | Idle | Warm | End, two accounts | Lowest to highest at the end | Highest of the run |
|---|---|---|---|---|---|
| the service | 119 | 171 | 184 | 183 to 192 | 218, with 16 accounts |
| the MCP server | 76 | 109 | 116 | 115 to 141 | 142 |
| Stalwart | 73 | 81 | 82 | 81 to 83 | 96 |

The process of the service, by its own figures:

| Figure | Idle | Warm | End, two accounts |
|---|---|---|---|
| `process_resident_memory_bytes`, in MiB | 143 | 150 | 154 |
| `process_open_fds` | 15 | 18 | 18 |

The two tables count different things. `process_resident_memory_bytes`
is the process alone. `docker stats` is the container, counted in its
own way. At the end the container held
130 MiB of anonymous memory, 49 MiB of page cache and 20 MiB of the
kernel's. The limit counts the container, the alerts read the process.
Neither figure is always the larger: at idle the process counted
143 MiB and the container 119.

No leak showed in three and a half hours. The MCP server and Stalwart
stayed flat. The process of the service grew 3.4 MiB an hour at
first, then 1.8, then 1.0. By `docker stats` the container rose about
5.5 MiB an hour in the last two hours. How much of that is page cache
was not measured, nor a run of several days.

## 4. An account more

The same two small mailboxes, connected several times, over IMAP:

| Accounts | The container, MiB | The process, MiB |
|---|---|---|
| 2 | 184 | 154 |
| 12 | 203 | 164 |
| 16 | 216 | 175 |

That is about 2.3 MiB an account by the container and 1.5 by the
process. It did not rise evenly: 1.9 MiB for each of the first ten,
3.1 for each of the last four. Reckon with 3 MiB an account. An account
also took two open files and about two threads. The MCP server did not
change with the number of accounts.

By this reckoning a hundred accounts of this size come to about
480 MiB in the container of the service.

## 5. A file handed over

`get_attachment` with `as_file` hands over an attachment as the file
itself. The MCP server fetches and encodes one file at a time in a
process, and the answer stays in memory until its client took it. Over
HTTP the next file waits that long as well, so clients that ask and do
not read add no file each. A client has 60 seconds for an answer, then
its connection is closed and the next file has its turn. A client of a
session (the MCP versions before 2026-07-28) keeps its last answer in
the server's memory until its next message, so there the peak can grow
with the sessions that fetched a file. `MAILBOX_MCP_AS_FILE_BYTES` sets
the largest file, 20 MiB by default and 50 MiB at most.

Measured 2026-12-23 on Windows, the MCP server as a process and not in
a container, its private bytes:

| State of the code | File | Idle | Peak |
|---|---|---|---|
| before the bound of 20 MiB | 5 MiB | 80 MiB | 28 MiB above idle |
| | 10 MiB | 80 MiB | 61 MiB above idle |
| | 25 MiB | 80 MiB | about 150 MiB above idle |
| commit `86109992`, the bound at 20 MiB | 20 MiB, over stdio | 83 MiB | 212 MiB in all |
| | 20 MiB, over streamable HTTP | 80 MiB | 206 MiB in all |

A file at the default bound adds about 130 MiB at its peak. Nine
seconds after the last file the process was back at 83 MiB. By the
same ratio a file at 50 MiB adds about 320 MiB, which was not
measured.

### The service beside it

The service reads the whole mail to hand over one of its files.
Measured 2026-12-24 on the code of commit `26264e91`, in the image, with
the limits of the production folder: SQLite, one IMAP account on the test
mail server, a file of 20 MiB in a mail of 27 MiB, read over the REST
API. The peak is the kernel's own highest value of the process, set back
before each step.

| Files | At rest before | Peak | 60 seconds after |
|---|---|---|---|
| 1 | 211 MiB | 419 MiB | 215 MiB |
| 5 in a row | 215 MiB | 395 MiB | 215 MiB |
| 20 in a row | 215 MiB | 395 MiB | 218 MiB |
| 4 at once | 218 MiB | 424 MiB | 216 MiB |

- **At rest** the process held 150 MiB before it had an account. The first
  read of the large mail, to show it, brought it to 211. It keeps what one
  large mail needed, and does not grow with the number of files: 30 files
  later it held 216.
- **At its peak** a file added up to 209 MiB, ten times its size, for less
  than a second.
- **Files at once** count per account: an account reads one mail at a
  time, so four at once cost no more than one. By these figures the limit
  of 2 GiB holds such a file of eight accounts at the same moment.

Most of the peak was the mail made into a text as a whole before it was
parsed. Since then the parser gets the mail in pieces. Traced with the same
mail, without a container, parsing peaks at 72 MiB beside the mail's own
bytes in place of 209, and the whole read, which decodes the file after
that, at 151.

Measured again the same day with that change, on commit `90ef9316`, in
the same way:

| Files | At rest before | Peak | 60 seconds after |
|---|---|---|---|
| 1 | 205 MiB | 327 MiB | 208 MiB |
| 5 in a row | 208 MiB | 327 MiB | 208 MiB |
| 20 in a row | 208 MiB | 328 MiB | 262 MiB |
| 4 at once | 262 MiB | 443 MiB | 266 MiB |

- **A file read alone** now adds about 121 MiB at its peak, where it added
  up to 209.
- **At rest** the process went up once, by 55 MiB, at the fifth of the
  twenty files, and stayed there for the fifteen after it and until three
  minutes after the last. That is one step, not a rise with every file.
  One run does not tell whether a further step follows later.
- **Four at once** added 181 MiB above rest, where they added 206. With
  the higher resting value the highest value of the run was 443 MiB, above
  the 424 before the change.
- The limit of 2 GiB still holds such a file of eight accounts at the same
  moment.

## 6. How the limits and the alerts follow

**The service.** The highest value of the run was 218 MiB, with 16
accounts. 2 GiB is nine times that. A file of 20 MiB brought it to
443 MiB for a moment (section 5), a fifth of the limit. Large mailboxes,
PostgreSQL and other providers than IMAP were not measured, and the room
is there for them.

**The MCP server.** The highest value of the run was 142 MiB. A file
handed over at the ceiling of 50 MiB adds about 320 MiB. 1 GiB holds
both twice.

**The alerts.** Two of the eight alerts the service prints with
`alert-rules` read `process_resident_memory_bytes`, which the service
writes on Linux, as in its image:

- `MailboxMemoryHigh`: more than 1.5 GiB for 15 minutes, three
  quarters of the limit. That is nearly nine times the 175 MiB the
  process held with 16 accounts, and it leaves an operator time before
  the limit ends the container.
- `MailboxMemoryRises`: more than 200 MiB above the value of 24 hours
  before, for 15 minutes, so one large mail does not fire it. By the
  figure it reads, a start brought 11 MiB in the run, from idle to the
  end with two accounts, and 14 accounts more brought 21 MiB. 200 MiB
  is six times the two together. It is 8.3 MiB an hour, above
  every rate the run showed. The alert counts only once the process
  runs longer than 26 hours. The value of 24 hours before is then its
  own, taken two hours after its start, past the rise a start brings.
  A restart sets the alert back by itself.

A service that reaches its limit again and again sets both back with
every start. `MailboxRestarts` counts the starts: three within an hour
fire it.

How to load them: [Monitoring with
Prometheus](../../containers/production/mailbox-service/README.md#monitoring-with-prometheus).

The MCP server writes no figures. Its net is the limit and the
restart.

## 7. With the limits in force

Checked 2026-12-23, 13:07 to 13:19 UTC, on commit `86109992` with the
limits and the alerts on memory added: the same demo, the same three
settings and ten minutes of the same load, 4,654 calls, about 7.8 a
second.

- `docker inspect` named 2 GiB for the service and 1 GiB for the MCP
  server, and the kernel held the same numbers in `memory.max`. The
  `tools` container had 2 GiB, Stalwart no limit.
- The kernel allowed each as much swap again as its limit:
  `memory.swap.max` was 2 GiB for the service and 1 GiB for the MCP
  server. `docker inspect` names that as 4 GiB and 2 GiB, memory and
  swap together. `memswap_limit` came after this run (2026-12-24).
- All three containers stayed healthy. None was ended for its memory,
  and none started again under the load.
- The highest values of `docker stats`: 128 MiB for the service,
  80 MiB for the MCP server, 81 MiB for Stalwart. The process of the
  service counted 150 MiB at the end.

## 8. What the runs did not cover

- Large mailboxes, and more than 16 accounts. The mail server of the
  demo took no connection beyond 16.
- PostgreSQL as the storage.
- JMAP, POP3, Microsoft and Gmail accounts.
- More than three and a half hours.
- The MCP server's programs `passthrough` and `oauth`, and the file
  handed over inside a container.
- The agents.

A number measured for one of these belongs in this document, with its
date and its commit.
