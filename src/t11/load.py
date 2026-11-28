"""Fill t11.customers_rnd and t11.customers_det from public.customers.

Usage:  python -m t11.load
Encryption is done here, in the client; only ciphertext is sent to PostgreSQL.
"""

import sys
import time

import psycopg

from t11.config import dsn, load_or_create_key
from t11.crypto import ciphers_from_master

TABLES = ("t11.customers_rnd", "t11.customers_det")


def fetch_customers(conn: psycopg.Connection) -> list[tuple[int, str, str]]:
    return conn.execute("SELECT id, name, country FROM customers ORDER BY id").fetchall()


def copy_rows(conn: psycopg.Connection, table: str, rows) -> None:
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {table}")
        with cur.copy(f"COPY {table} (id, name, country_ct) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)


def main() -> int:
    rnd, det = ciphers_from_master(load_or_create_key())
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
            elapsed = time.perf_counter() - start
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Is it running? Try: make up", file=sys.stderr)
        return 1
    print(f"Loaded {len(customers)} rows into each of {', '.join(TABLES)} in {elapsed:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
