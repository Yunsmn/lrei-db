"""PostgreSQL side of TAG_b: tagged table, loading, and the indexed equality lookup.

Lookup = index scan on country_tag for the value's search tokens, then client-side
decryption of every candidate row and removal of the false positives (rows of other values
that share the tag). The server never sees the key nor the value being searched.

Interface for the benchmark and experiments (issue #7):
    create_table(conn, table)
    load(conn, table, rows: Iterable[(id, name, value)], cipher)      # COPY + ANALYZE
    lookup(conn, table, cipher, value) -> LookupResult
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

import psycopg

from t11.tag import TagCipher

TABLE_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$")
LOOKUP_SQL = "SELECT id, country_ct FROM {table} WHERE country_tag = ANY(%s)"


@dataclass(frozen=True)
class LookupResult:
    ids: tuple[int, ...]  # rows that really hold the value, sorted
    candidates: int  # rows the server returned (same tag)
    false_positives: int  # candidates dropped after decryption


def checked(table: str) -> str:
    """Only schema.table names made of safe identifiers are spliced into SQL."""
    if not TABLE_RE.match(table):
        raise ValueError(f"invalid table name: {table!r}")
    return table


def create_table(conn: psycopg.Connection, table: str) -> None:
    """(Re)create an empty tagged table with a B-tree on the tag."""
    table = checked(table)
    index = table.split(".")[1] + "_country_tag_idx"
    conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute(
        f"CREATE TABLE {table} (id int PRIMARY KEY, name text NOT NULL, "
        "country_ct bytea NOT NULL, country_tag bytea NOT NULL)"
    )
    conn.execute(f"CREATE INDEX {index} ON {table} (country_tag)")


def load(
    conn: psycopg.Connection,
    table: str,
    rows: Iterable[tuple[int, str, str]],
    cipher: TagCipher,
) -> int:
    """Encrypt and tag client-side, COPY into an existing table, then ANALYZE. Returns rows."""
    table = checked(table)
    count = 0
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(f"TRUNCATE {table}")
        with cur.copy(f"COPY {table} (id, name, country_ct, country_tag) FROM STDIN") as copy:
            for row_id, name, value in rows:
                ct, tag = cipher.encrypt(value)
                copy.write_row((row_id, name, ct, tag))
                count += 1
    conn.execute(f"ANALYZE {table}")
    return count


def lookup(conn: psycopg.Connection, table: str, cipher: TagCipher, value: str) -> LookupResult:
    """All ids holding `value`: index lookup on the tag, then client-side filtering."""
    sql = LOOKUP_SQL.format(table=checked(table))
    rows = conn.execute(sql, (cipher.search_tokens(value),)).fetchall()
    ids = tuple(sorted(row_id for row_id, ct in rows if cipher.decrypt(bytes(ct)) == value))
    return LookupResult(ids=ids, candidates=len(rows), false_positives=len(rows) - len(ids))
