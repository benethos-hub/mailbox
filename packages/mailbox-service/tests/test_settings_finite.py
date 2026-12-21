"""A number of the settings that is not finite, inf, nan or one too
large, is refused from every source: the code, the environment and the
settings file, as the page Settings refuses it."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from benethos_mailbox_common.settings import files
from benethos_mailbox_service.config import Settings


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_a_number_that_is_not_finite_is_refused(value: float) -> None:
    with pytest.raises(ValidationError, match="finite"):
        Settings(_env_file=None, webhook_timeout=value)  # type: ignore[call-arg]


@pytest.mark.parametrize("text", ["inf", "Infinity", "nan", "1e400"])
def test_the_environment_refuses_it(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setenv("MAILBOX_SERVICE_WEBHOOK_TIMEOUT", text)
    with pytest.raises(ValidationError, match="finite"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_the_settings_file_refuses_it(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("MAILBOX_SERVICE_SESSION_IDLE_HOURS=inf\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="finite"):
        files.load(Settings, env_file)


def test_a_finite_number_still_holds() -> None:
    settings = Settings(_env_file=None, webhook_timeout=2.5)  # type: ignore[call-arg]
    assert settings.webhook_timeout == 2.5
