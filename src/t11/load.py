"""Fill t11.customers_rnd, t11.customers_det and t11.customers_tag from public.customers.

Usage:  python -m t11.load
Encryption is done here, in the client; only ciphertext is sent to PostgreSQL.
"""

import sys
import time

import psycopg

from t11.config import dsn, load_or_create_key
from t11.crypto import ciphers_from_master
from t11.tag import DEFAULT_BITS, TagCipher
from t11.tag_store import create_table, load

TABLES = ("t11.customers_rnd", "t11.customers_det")
TAG_TABLE = "t11.customers_tag"


def fetch_customers(conn: psycopg.Connection) -> list[tuple[int, str, str]]:
    return conn.execute("SELECT id, name, country FROM customers ORDER BY id").fetchall()


def copy_rows(conn: psycopg.Connection, table: str, rows) -> None:
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {table}")
        with cur.copy(f"COPY {table} (id, name, country_ct) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)


def main() -> int:
    master = load_or_create_key()
    rnd, det = ciphers_from_master(master)
    try:
        with psycopg.connect(dsn()) as conn:
            customers = fetch_customers(conn)
            start = time.perf_counter()
            copy_rows(conn, TABLES[0], ((i, n, rnd.encrypt(c)) for i, n, c in customers))
            copy_rows(conn, TABLES[1], ((i, n, det.encrypt(c)) for i, n, c in customers))
            conn.commit()
            conn.autocommit = True
            for table in TABLES:
                conn.execute(f"VACUUM ANALYZE {table}")
            create_table(conn, TAG_TABLE)  # also covers volumes created before init/03
            load(conn, TAG_TABLE, customers, TagCipher(master, DEFAULT_BITS))
            elapsed = time.perf_counter() - start
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Is it running? Try: make up", file=sys.stderr)
        return 1
    tables = ", ".join((*TABLES, f"{TAG_TABLE} (b={DEFAULT_BITS})"))
    print(f"Loaded {len(customers)} rows into each of {tables} in {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
