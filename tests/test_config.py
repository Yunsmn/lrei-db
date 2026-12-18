"""dsn() reads ADM_PG_PORT like docker compose: shell environment, then .env, then 5432."""

import pytest

from t11 import config


@pytest.fixture
def no_port(monkeypatch):
    monkeypatch.delenv("ADM_PG_PORT", raising=False)
    monkeypatch.delenv("PGHOST", raising=False)


def test_dotenv_used_when_env_unset(tmp_path, no_port):
    env = tmp_path / ".env"
    env.write_text("# local PostgreSQL uses 5432\n\nADM_PG_PORT=5433\n")
    assert config.setting("ADM_PG_PORT", "5432", env) == "5433"


def test_environment_wins_over_dotenv(tmp_path, no_port, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ADM_PG_PORT=5433\n")
    monkeypatch.setenv("ADM_PG_PORT", "5440")
    assert config.setting("ADM_PG_PORT", "5432", env) == "5440"


def test_default_without_dotenv(tmp_path, no_port):
    assert config.setting("ADM_PG_PORT", "5432", tmp_path / "missing.env") == "5432"


@pytest.mark.parametrize(
    "line", ['ADM_PG_PORT="5433"', "ADM_PG_PORT='5433'", "  ADM_PG_PORT = 5433  "]
)
def test_dotenv_quotes_and_spaces(tmp_path, line):
    env = tmp_path / ".env"
    env.write_text(line + "\n")
    assert config.read_dotenv(env) == {"ADM_PG_PORT": "5433"}


def test_dotenv_written_by_windows_tools(tmp_path):
    env = tmp_path / ".env"
    env.write_bytes(b"\xef\xbb\xbfADM_PG_PORT=5433\r\n")  # BOM + CRLF, e.g. from Notepad
    assert config.read_dotenv(env) == {"ADM_PG_PORT": "5433"}


def test_dsn_uses_dotenv(tmp_path, no_port, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ADM_PG_PORT=5433\n")
    monkeypatch.setattr(config, "DOTENV_FILE", env)
    assert "port=5433" in config.dsn()
