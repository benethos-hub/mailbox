"""What the live checks of the MCP server share, one module per subject.
What every package's checks share is in ``live/common/``.

- ``mcp_session`` and ``mcp_sending``: the MCP server over stdio as a
  session, and the sending checks of ``mcp_stdio.py``.
- ``mcp_writing``, ``mcp_links`` and ``mcp_rights``: writing, a link to
  an attachment and the rights of its token, through the MCP server of
  ``mcp_stdio.py``.
- ``mcp_attach``: files attached by a path or a link, through the MCP
  server of ``mcp_stdio.py``.
- ``mcp_caller_attach``: a file attached by a URL below a caller's own
  address, for ``mcp_passthrough.py`` and ``mcp_oauth.py``.
- ``mcp_status``: the MCP server's ``server_status``, for
  ``mcp_stdio.py``, ``mcp_http.py`` and ``mcp_oauth.py``.
- ``mcp_oauth_client``: the MCP SDK's own OAuth client as an app goes
  the way, the person's browser driven through the consent, for
  ``mcp_oauth.py`` and ``mcp_production.py``.
- ``production_folder``: the production folder with connected apps set
  up as a project of its own on the Docker host, for
  ``mcp_production.py``.
"""
