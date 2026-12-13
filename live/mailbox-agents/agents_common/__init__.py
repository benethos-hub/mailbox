"""What the live checks of the agents share, one module per subject.

A live check runs against the test account of containers/live/mailbox-agents/ and no
other. So its settings come from its file and from nothing else: a
setting exported in the shell, of a real deployment say, is not read, and
cannot point a check at a real account. A mailbox service that is not on
this machine stops the check with exit code 2 (decided 2026-11-18). The
account and the service are printed before the check reads or writes.

- ``settings``: where the live setup is, and the settings of a check from
  their file alone.
- ``upstreams``: the mailbox service and the model gateway of the
  settings, a worker over them, and the profile of its state as the
  command line writes it.
- ``snapshots``: how the messages of the test account lie, and their mail
  put back after a check.
- ``checks``: the run of the checks, a check skipped, the agent
  ``categorization`` over the test account and the keywords it sets, and the
  labels a state file holds.
- ``processes``: a command of the agents as a process, its environment
  without a setting of the shell, and the cockpit started as a process.
- ``test_database``: the databases and roles a check made on the test
  database of containers/test-database/ dropped, beside what
  ``common.test_database`` holds.
  Imported as ``agents_common.test_database`` by the check that needs it.
- ``stalwart``: Stalwart of the live setup, its address, its ports for
  IMAP and SMTP, the test CA, JMAP as its administrator and a fresh
  password of an account. Imported as
  ``agents_common.stalwart`` by the scripts that need it.
- ``gateway``: LiteLLM of the live setup for the checks of A2A: its
  master key, an agent entered, a message, the lines of its log.
  Imported as ``agents_common.gateway``.
- ``administration``: a token of one day of the administrator of the
  service of the live setup. Imported as ``agents_common.administration``
  by the scripts that need it, as it reads ``common.admin``.
- ``receiver``: a small agent that takes a message over A2A behind the
  gateway and keeps what came. Imported as ``agents_common.receiver`` by
  the check of ``handover``.
- ``clone_source``, ``clone_service``, ``clone_imap``, ``clone_target``
  and ``clone_copy``: the parts of ``clone.py``, the copy of a mailbox.
  Where it comes from, either an account of a mailbox service read
  through its API or a mailbox over IMAP directly, where it goes, a
  Stalwart and a service, and the copy itself. Imported by ``clone.py``
  alone.

The live scripts import this package beside them, as ``agents_common``,
and the invented mail of containers/live/mailbox-agents/mail.py through
it, as ``mail``, with its gold labels from mail_gold.py beside it, as
``mail_gold``.
"""

from __future__ import annotations

import sys

from .checks import Skip, categorization_keywords, labels, run_checks, sort_test_account
from .processes import agents_command, clean_environment, cockpit_process
from .settings import (
    DAYS,
    ENV,
    LIST,
    LIVE,
    LIVE_PORT,
    LOOPBACK,
    ROOT,
    live_settings,
    parse_settings,
)
from .snapshots import Snapshot, inbox_snapshot, put_back, snapshot
from .upstreams import connect_mailbox, open_gateway, profiled, worker

sys.path.insert(0, str(LIVE))

# Beside the setup, not packages: the invented mail and its gold labels.
import mail_gold

import mail

__all__ = [
    "DAYS",
    "ENV",
    "LIST",
    "LIVE",
    "LIVE_PORT",
    "LOOPBACK",
    "ROOT",
    "Skip",
    "Snapshot",
    "agents_command",
    "clean_environment",
    "cockpit_process",
    "connect_mailbox",
    "inbox_snapshot",
    "labels",
    "live_settings",
    "mail",
    "mail_gold",
    "open_gateway",
    "parse_settings",
    "profiled",
    "put_back",
    "run_checks",
    "snapshot",
    "sort_test_account",
    "categorization_keywords",
    "worker",
]
