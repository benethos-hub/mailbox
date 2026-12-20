"""What the live checks of every package share, one module per subject.

Not a test and not part of a package of the project. ``live/`` is
installed into the development environment as an editable project of
its own (``live/pyproject.toml``), so a script in a package's folder
imports from here, and from the folder of shared code beside it, with
``uv run python live/<package>/<name>.py`` from the repository root:

- ``run``: the outcome of a run, and waiting for something to happen.
- ``envfile``: reading a settings file, ``live/.env`` and those beside
  it, one pair of quotes around a value taken off.
- ``accounts``: the test accounts of ``live/.env``, and adding them to a
  service.
- ``processes``: the service as a process of the script's own.
- ``admin``: its first user, the way an operator makes it, and users
  with narrower rights.
- ``page``: what a check reads from a page the service renders, each
  pattern held to its page offline.
- ``service``: a service that is gone at the end, in a process or in
  this one.
- ``mail``: finding a test mail through the API, its change feed and its
  thread, and deleting test mail for good.
- ``test_database``: the test database of containers/test-database/,
  its administrator, a role with a schema of its own for a check, the
  command of Docker, and its container stopped.
- ``authorization_server``: the test authorization server of
  containers/test-authorization-server/ as an app meets it, for
  ``connect.py`` and ``mcp_oauth.py``.
- ``connected_service``: a service with connected apps set up against
  it, on a role of the test database, and its person signed in with a
  second factor, for the same two.

What a check does with mail on the way, it does through the Python
client, ``benethos_mailbox_client``. What a check asks of the API itself,
a status code or an error code, it asks with httpx, since the client
turns those into exceptions on purpose.
"""
