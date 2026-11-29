"""Integration checks against the real PostgreSQL container (after `make up && make load`).

Skipped when the database is unreachable, unless T11_REQUIRE_DB=1 (set in CI), in which case
an unreachable or empty database is a failure, not a silent skip.
"""

import os
from decimal import Decimal

import psycopg
import pytest

from t11.config import dsn, load_or_create_key
from t11.crypto import ciphers_from_master

pytestmark = pytest.mark.db

REQUIRE_DB = os.environ.get("T11_REQUIRE_DB") == "1"
ORDERS_CHECKSUM = Decimal("27532426.91")  # from scripts/check_env.sql


@pytest.fixture(scope="module")
def conn():
    try:
        connection = psycopg.connect(dsn(), connect_timeout=5, autocommit=True)
    except psycopg.OperationalError as exc:
        if REQUIRE_DB:
            pytest.fail(f"T11_REQUIRE_DB=1 but PostgreSQL is unreachable: {exc}")
        pytest.skip("PostgreSQL not running (make up)")
    with connection:
        loaded = connection.execute("SELECT count(*) FROM t11.customers_det").fetchone()[0]
        if loaded == 0:
            message = "t11 tables are empty, run: make load"
            if REQUIRE_DB:
                pytest.fail(message)
            pytest.skip(message)
        yield connection


def scalar(conn, sql: str):
    return conn.execute(sql).fetchone()[0]


def test_course_dataset_is_the_reference_one(conn):
    assert scalar(conn, "SELECT count(*) FROM customers") == 10_000
    assert scalar(conn, "SELECT count(*) FROM orders") == 500_000
    assert scalar(conn, "SELECT sum(amount) FROM orders") == ORDERS_CHECKSUM


def test_every_customer_is_encrypted_in_both_tables(conn):
    for table in ("t11.customers_rnd", "t11.customers_det"):
        missing = scalar(
            conn,
            f"SELECT count(*) FROM customers c LEFT JOIN {table} t USING (id) WHERE t.id IS NULL",
        )
        assert missing == 0, f"{missing} customers missing from {table}"


def test_random_scheme_hides_equality(conn):
    distinct = scalar(conn, "SELECT count(DISTINCT country_ct) FROM t11.customers_rnd")
    assert distinct == scalar(conn, "SELECT count(*) FROM t11.customers_rnd")


def test_deterministic_scheme_leaks_exact_histogram(conn):
    """The leakage the frequency attack exploits: same histogram as the plaintext."""
    plain = sorted(n for (n,) in conn.execute("SELECT count(*) FROM customers GROUP BY country"))
    cipher = sorted(
        n for (n,) in conn.execute("SELECT count(*) FROM t11.customers_det GROUP BY country_ct")
    )
    assert cipher == plain


def test_ciphertexts_decrypt_back_with_client_key(conn):
    rnd, det = ciphers_from_master(load_or_create_key())
    rows = conn.execute(
        "SELECT c.country, r.country_ct, d.country_ct FROM customers c "
        "JOIN t11.customers_rnd r USING (id) JOIN t11.customers_det d USING (id) "
        "ORDER BY c.id LIMIT 200"
    ).fetchall()
    for country, rnd_ct, det_ct in rows:
        assert rnd.decrypt(bytes(rnd_ct)) == country
        assert det.decrypt(bytes(det_ct)) == country


def test_deterministic_column_is_indexable(conn):
    with conn.transaction():
        conn.execute("SET LOCAL enable_seqscan = off")
        plan = "\n".join(
            line
            for (line,) in conn.execute(
                "EXPLAIN (COSTS OFF) SELECT id FROM t11.customers_det "
                "WHERE country_ct = (SELECT country_ct FROM t11.customers_det LIMIT 1)"
            )
        )
    assert "customers_det_country_ct_idx" in plan, plan
