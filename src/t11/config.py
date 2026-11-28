"""Connection settings and key handling, read from the environment."""

import os
from pathlib import Path

DEFAULT_PORT = "5432"
KEY_BYTES_SIV = 64  # AES-256-SIV needs a 512-bit key
KEY_BYTES_GCM = 32  # AES-256-GCM
REPO_ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = REPO_ROOT / ".t11_key"


def dsn() -> str:
    """Return the PostgreSQL DSN; honours ADM_PG_PORT like docker-compose.yml."""
    port = os.environ.get("ADM_PG_PORT", DEFAULT_PORT)
    host = os.environ.get("PGHOST", "127.0.0.1")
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
