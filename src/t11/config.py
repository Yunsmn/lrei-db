"""Connection settings and key handling, read from the environment (and .env, like Docker)."""

import os
from pathlib import Path

DEFAULT_PORT = "5432"
KEY_BYTES_SIV = 64  # AES-256-SIV needs a 512-bit key
KEY_BYTES_GCM = 32  # AES-256-GCM
REPO_ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = REPO_ROOT / ".t11_key"
DOTENV_FILE = REPO_ROOT / ".env"


def read_dotenv(path: Path = DOTENV_FILE) -> dict[str, str]:
    """KEY=VALUE lines of a .env file (blank lines and # comments skipped, quotes stripped).

    Missing file -> {}. Only the simple syntax that docker compose also accepts.
    """
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}
    values = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def setting(name: str, default: str, dotenv: Path | None = None) -> str:
    """Same precedence as docker compose: shell environment, then .env, then the default."""
    if name in os.environ:
        return os.environ[name]
    return read_dotenv(dotenv or DOTENV_FILE).get(name, default)


def dsn() -> str:
    """Return the PostgreSQL DSN; reads ADM_PG_PORT like docker-compose.yml (env, then .env)."""
    port = setting("ADM_PG_PORT", DEFAULT_PORT)
    host = setting("PGHOST", "127.0.0.1")
    return f"host={host} port={port} dbname=adm_lab user=adm password=adm"


def load_or_create_key() -> bytes:
    """Client-side master key. Never stored in the database.

    Taken from T11_KEY (hex) if set, otherwise from .t11_key (gitignored),
    which is created on first use.
    """
    env_key = os.environ.get("T11_KEY")
    if env_key:
        key = bytes.fromhex(env_key)
    elif KEY_FILE.exists():
        key = bytes.fromhex(KEY_FILE.read_text().strip())
    else:
        key = os.urandom(KEY_BYTES_SIV + KEY_BYTES_GCM)
        KEY_FILE.write_text(key.hex())
        KEY_FILE.chmod(0o600)
    expected = KEY_BYTES_SIV + KEY_BYTES_GCM
    if len(key) != expected:
        raise ValueError(f"T11 key must be {expected} bytes, got {len(key)}")
    return key
