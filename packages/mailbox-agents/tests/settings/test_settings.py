"""Settings: prefix, .env, secrets from files, and the table of
docs/mailbox-agents/concept/configuration.md."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from benethos_mailbox_agents import errors
from benethos_mailbox_agents.settings import DATA_DIR, PREFIX, Settings, load_settings
from benethos_mailbox_common.log import redact

from ..agents_helpers import DOCS, PACKAGE_DIR, ROOT


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No default .env reaches a test. The environment is cleaned for
    every test of the agents in conftest.py."""
    monkeypatch.chdir(tmp_path)


def test_the_defaults() -> None:
    found = load_settings()

    assert found.stage == "shadow"
    assert found.accounts == []
    assert found.prompt_retention_days == 0
    assert found.reply_days == 3
    assert Settings().data_dir == DATA_DIR


def test_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_STAGE", "suggest")
    monkeypatch.setenv("MAILBOX_AGENTS_ACCOUNTS", "acc1, acc2,")
    monkeypatch.setenv("MAILBOX_AGENTS_LOG_LEVEL", "debug")

    found = load_settings()

    assert found.stage == "suggest"
    assert found.accounts == ["acc1", "acc2"]
    assert found.log_level == "DEBUG"


@pytest.mark.parametrize("word", ["keyword", "partial"])
def test_a_stage_that_is_none_of_the_three_is_refused(
    monkeypatch: pytest.MonkeyPatch, word: str
) -> None:
    """keyword, the word of the middle stage before 2026-11-27, is refused
    as any other unknown stage."""
    monkeypatch.setenv("MAILBOX_AGENTS_STAGE", word)

    with pytest.raises(errors.ConfigError, match="STAGE"):
        load_settings()


def test_from_a_named_env_file(tmp_path: Path) -> None:
    env = tmp_path / "agent.env"
    env.write_text("MAILBOX_AGENTS_MODEL=classifier\n", encoding="utf-8")

    assert load_settings(env).model == "classifier"


def test_the_default_env_file_is_read_when_it_exists(tmp_path: Path) -> None:
    folder = tmp_path / "config" / "benethos-mailbox-agents"
    folder.mkdir(parents=True)
    (folder / ".env").write_text("MAILBOX_AGENTS_POLL_SECONDS=5\n", encoding="utf-8")

    assert load_settings().poll_seconds == 5


def test_a_named_env_file_must_exist(tmp_path: Path) -> None:
    with pytest.raises(errors.ConfigError, match="does not exist"):
        load_settings(tmp_path / "missing.env")


def test_a_secret_from_a_file_is_read_and_registered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "token"
    secret.write_text("service-token-value\n", encoding="utf-8")
    monkeypatch.setenv("MAILBOX_AGENTS_SERVICE_TOKEN_FILE", str(secret))

    found = load_settings()

    assert found.secret("service_token") == "service-token-value"
    assert redact.redact("x service-token-value") == "x ***"


def test_a_secret_given_directly_wins_over_its_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY", "direct-key-value")
    monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY_FILE", str(tmp_path / "none"))

    assert load_settings().secret("gateway_key") == "direct-key-value"


def test_an_empty_secret_lets_its_file_be_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "service_token"
    secret.write_text("from-the-file\n", encoding="utf-8")
    monkeypatch.setenv("MAILBOX_AGENTS_SERVICE_TOKEN", "")
    monkeypatch.setenv("MAILBOX_AGENTS_SERVICE_TOKEN_FILE", str(secret))
    monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY", "")

    found = load_settings(None)

    assert found.secret("service_token") == "from-the-file"
    assert found.gateway_key is None
    assert found.missing(("gateway_key",)) == ["MAILBOX_AGENTS_GATEWAY_KEY"]


@pytest.mark.parametrize(
    "name",
    [
        "keyword",
        "ca_file",
        "categorization_file",
        "inquiries_patterns_file",
        "service_token_file",
        "gateway_key_file",
        "embedding_model",
    ],
)
def test_an_empty_line_is_not_set(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv(f"{PREFIX}{name.upper()}", "")

    assert getattr(load_settings(), name) is None


def test_an_unreadable_secret_file_is_a_config_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY_FILE", str(tmp_path / "none"))

    with pytest.raises(errors.ConfigError, match="GATEWAY_KEY_FILE"):
        load_settings()


def test_a_settings_file_that_is_no_utf8_is_refused_by_name(tmp_path: Path) -> None:
    path = tmp_path / "agent.env"
    path.write_bytes("MAILBOX_AGENTS_MODEL=gr\xf6\xdfe\n".encode("latin-1"))

    with pytest.raises(errors.ConfigError, match=r"agent\.env is not UTF-8"):
        load_settings(path)


def test_a_secret_file_with_the_mark_of_utf8_is_read_without_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "token"
    secret.write_text("\ufeffservice-token-value\r\n", encoding="utf-8")
    monkeypatch.setenv("MAILBOX_AGENTS_SERVICE_TOKEN_FILE", str(secret))

    assert load_settings().secret("service_token") == "service-token-value"


@pytest.mark.parametrize("value", ["tokén-value", "token\x07value"])
@pytest.mark.parametrize("from_file", [False, True])
def test_a_secret_that_is_not_printable_ascii_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str, from_file: bool
) -> None:
    if from_file:
        secret = tmp_path / "key"
        secret.write_text(value, encoding="utf-8")
        monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY_FILE", str(secret))
    else:
        monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY", value)

    with pytest.raises(errors.ConfigError) as raised:
        load_settings()

    named = "GATEWAY_KEY_FILE" if from_file else "GATEWAY_KEY holds"
    assert named in raised.value.message
    assert "not printable ASCII" in raised.value.message
    assert "value" not in raised.value.message


def test_a_secret_file_that_is_no_utf8_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "key"
    secret.write_bytes(b"key-\xe9-value")
    monkeypatch.setenv("MAILBOX_AGENTS_GATEWAY_KEY_FILE", str(secret))

    with pytest.raises(errors.ConfigError) as raised:
        load_settings()

    assert "GATEWAY_KEY_FILE cannot be read (UnicodeDecodeError)" in (
        raised.value.message
    )
    assert "value" not in raised.value.message


def test_a_missing_secret_is_named() -> None:
    with pytest.raises(errors.ConfigError, match="MAILBOX_AGENTS_SERVICE_TOKEN"):
        load_settings().secret("service_token")


def test_a_wrong_value_is_named_never_quoted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_STAGE", "everything-now")

    with pytest.raises(errors.ConfigError) as raised:
        load_settings()

    assert "MAILBOX_AGENTS_STAGE" in str(raised.value)
    assert "everything-now" not in str(raised.value)


def test_one_decision_at_a_time_by_default() -> None:
    assert load_settings().model_calls_at_once == 1


@pytest.mark.parametrize("count", ["0", "17"])
def test_decisions_at_once_are_one_to_sixteen(
    monkeypatch: pytest.MonkeyPatch, count: str
) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_MODEL_CALLS_AT_ONCE", count)

    with pytest.raises(errors.ConfigError, match="MODEL_CALLS_AT_ONCE"):
        load_settings()


def test_the_days_of_a_backfill_end_before_the_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_BACKFILL_DAYS", "2026120")

    with pytest.raises(errors.ConfigError, match="BACKFILL_DAYS"):
        load_settings()


def test_the_cockpit_counts_its_days_in_utc_unless_told(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert load_settings().cockpit_time_zone == "UTC"
    monkeypatch.setenv("MAILBOX_AGENTS_COCKPIT_TIME_ZONE", "")
    assert load_settings().cockpit_time_zone == "UTC"
    monkeypatch.setenv("MAILBOX_AGENTS_COCKPIT_TIME_ZONE", "Europe/Berlin")
    assert load_settings().cockpit_time_zone == "Europe/Berlin"


@pytest.mark.parametrize("zone", ["Mars/Olympus", "../etc/passwd", "Atlantis"])
def test_a_time_zone_the_zone_data_does_not_know_is_refused(
    monkeypatch: pytest.MonkeyPatch, zone: str
) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_COCKPIT_TIME_ZONE", zone)

    with pytest.raises(errors.ConfigError, match="COCKPIT_TIME_ZONE") as raised:
        load_settings()

    assert zone not in str(raised.value)


def test_the_mailbox_service_for_the_browser_reads_without_a_closing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert load_settings().cockpit_service_ui_url is None
    monkeypatch.setenv("MAILBOX_AGENTS_COCKPIT_SERVICE_UI_URL", "")
    assert load_settings().cockpit_service_ui_url is None
    monkeypatch.setenv(
        "MAILBOX_AGENTS_COCKPIT_SERVICE_UI_URL", "https://mailbox.example.org/"
    )
    assert load_settings().cockpit_service_ui_url == "https://mailbox.example.org"


@pytest.mark.parametrize(
    "address",
    [
        "mailbox.example.org",
        "ftp://mailbox.example.org",
        "https://mailbox.example.org/?a=b",
        "https://mailbox.example.org/#top",
        "https://mailbox.example.org/?",
        "https://user:word@mailbox.example.org",
        "https://",
    ],
)
def test_a_mailbox_service_for_the_browser_that_is_no_address_is_refused(
    monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv("MAILBOX_AGENTS_COCKPIT_SERVICE_UI_URL", address)

    with pytest.raises(errors.ConfigError, match="COCKPIT_SERVICE_UI_URL"):
        load_settings()


def test_earlier_decisions_alike_have_their_defaults() -> None:
    found = load_settings()

    assert (
        found.alike_threshold,
        found.alike_neighbours,
        found.alike_check_percent,
        found.alike_examples,
        found.alike_retention_days,
    ) == (0.85, 2, 100, 5000, 365)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ALIKE_THRESHOLD", "0"),
        ("ALIKE_THRESHOLD", "1.1"),
        ("ALIKE_NEIGHBOURS", "0"),
        ("ALIKE_NEIGHBOURS", "11"),
        ("ALIKE_CHECK_PERCENT", "-1"),
        ("ALIKE_CHECK_PERCENT", "101"),
        ("ALIKE_EXAMPLES", "0"),
        ("ALIKE_RETENTION_DAYS", "0"),
    ],
)
def test_a_setting_of_earlier_decisions_alike_out_of_bounds_is_refused(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(f"MAILBOX_AGENTS_{name}", value)

    with pytest.raises(errors.ConfigError, match=name):
        load_settings()


@pytest.mark.parametrize(
    "keyword",
    ["two words", "(x)", 'q"', "$Junk", "Agent-X", "a" + chr(1) + "b", "-x"],
)
def test_a_keyword_is_lower_case_letters_digits_and_dashes(keyword: str) -> None:
    with pytest.raises(errors.ConfigError, match="KEYWORD") as raised:
        load_settings(keyword=keyword)

    assert "Junk" not in str(raised.value)


@pytest.mark.parametrize("keyword", ["agent-invoice", "agent-2", "x"])
def test_a_keyword_of_that_form_passes(keyword: str) -> None:
    assert load_settings(keyword=keyword).keyword == keyword


def test_missing_names_the_unset_settings() -> None:
    found = load_settings(model="m")

    assert found.missing(("model", "service_url")) == ["MAILBOX_AGENTS_SERVICE_URL"]


def _configuration_spec() -> str:
    return (DOCS / "concept" / "configuration.md").read_text("utf-8")


def test_every_setting_of_the_configuration_spec_exists() -> None:
    """The table of docs/mailbox-agents/concept/configuration.md against the code."""
    rows = [
        line for line in _configuration_spec().splitlines() if line.startswith("| `")
    ]
    names = {
        name.lower()
        for row in rows
        for name in re.findall(r"`([A-Z_]+)`", row.split("|")[1])
    }

    assert names
    assert names <= set(Settings.model_fields)


def test_the_env_example_names_every_setting() -> None:
    example = ROOT / "config" / "benethos-mailbox-agents" / ".env.example"
    named = set(re.findall(r"MAILBOX_AGENTS_([A-Z0-9_]+)=", example.read_text("utf-8")))

    assert {name.lower() for name in named} == set(Settings.model_fields)


TEST_CA = PACKAGE_DIR / "tests" / "data" / "test-ca.pem"


def test_a_ca_file_is_the_one_authority_trusted() -> None:
    context = load_settings(ca_file=TEST_CA).ssl_context()

    assert context is not None
    names = [dict(n[0] for n in c["subject"]) for c in context.get_ca_certs()]
    assert names == [{"commonName": "mailbox-agents test CA"}]


def test_without_a_ca_file_the_roots_stay() -> None:
    assert load_settings().ssl_context() is None
    assert load_settings(ca_file="").ca_file is None


@pytest.mark.parametrize("name", ["missing.pem", "no-certificate.pem"])
def test_a_ca_file_that_is_no_ca_stops_the_start(tmp_path: Path, name: str) -> None:
    (tmp_path / "no-certificate.pem").write_text("no certificate\n", encoding="utf-8")

    with pytest.raises(errors.ConfigError, match="MAILBOX_AGENTS_CA_FILE"):
        load_settings(ca_file=tmp_path / name)
