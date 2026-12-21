"""What every test at the root of the repository shares."""

from __future__ import annotations

import os

import platformdirs
import pytest

from benethos_mailbox_service import config


@pytest.fixture(autouse=True)
def no_configuration_from_this_machine(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """No test at the root reads a developer's ``.env``, environment or
    credential store, or writes into the real data directory."""
    monkeypatch.setitem(config.Settings.model_config, "env_file", None)
    # Nor the settings file in the repository, which load_settings reads,
    # nor the folders of the operating system.
    monkeypatch.setattr(config, "ENV_FILE", f"config/{config.APP}/no-such.env")
    # Through the library that names them, so the public functions of the
    # common package, which tests/test_interfaces.py reads, stay as they are.
    system = tmp_path_factory.mktemp("system")
    monkeypatch.setattr(
        platformdirs, "user_config_dir", lambda *_, **__: str(system / "config")
    )
    monkeypatch.setattr(
        platformdirs, "user_data_dir", lambda *_, **__: str(system / "data")
    )
    for name in list(os.environ):
        if name.startswith(("MAILBOX_SERVICE_", "MAILBOX_MCP_", "MAILBOX_AGENTS_")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(tmp_path_factory.mktemp("data")))
    # Never the machine's real credential store.
    monkeypatch.setenv("MAILBOX_SERVICE_KEY_PROVIDER", "env")
