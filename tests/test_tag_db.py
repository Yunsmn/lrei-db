"""TAG_b against the real PostgreSQL container (after `make up && make load`).

Skipped when the database is unreachable, unless T11_REQUIRE_DB=1 (set in CI).
"""

import os
from collections import defaultdict

import psycopg
import pytest

from t11.config import dsn, load_or_create_key
from t11.data import sample, zipf_pmf
from t11.tag import DEFAULT_BITS, TagCipher
from t11.tag_store import checked, create_table, load, lookup

pytestmark = pytest.mark.db

REQUIRE_DB = os.environ.get("T11_REQUIRE_DB") == "1"
TEST_TABLE = "t11.test_tag"
ROWS = 3000
K = 20


@pytest.fixture(scope="module")
def conn():
    try:
        connection = psycopg.connect(dsn(), connect_timeout=5, autocommit=True)
    except psycopg.OperationalError as exc:
        if REQUIRE_DB:
            pytest.fail(f"T11_REQUIRE_DB=1 but PostgreSQL is unreachable: {exc}")
        pytest.skip("PostgreSQL not running (make up)")
    with connection:
        yield connection
        connection.execute(f"DROP TABLE IF EXISTS {TEST_TABLE}")


@pytest.fixture(scope="module")
def truth() -> list[str]:
    return sample(zipf_pmf(K, 1.0), ROWS, seed=7)


def expected_ids(truth: list[str]) -> dict[str, tuple[int, ...]]:
    by_value: dict[str, list[int]] = defaultdict(list)
    for row_id, value in enumerate(truth, start=1):
        by_value[value].append(row_id)
    return {v: tuple(ids) for v, ids in by_value.items()}


@pytest.mark.parametrize("bits", [1, 2, 4, 8])
def test_lookup_is_exact_for_every_value(conn, truth, bits):
    """No false negatives, and the client removes every false positive."""
    cipher = TagCipher(os.urandom(96), bits)
    create_table(conn, TEST_TABLE)
    rows = ((i, f"c{i}", v) for i, v in enumerate(truth, start=1))
    assert load(conn, TEST_TABLE, rows, cipher) == ROWS
    expected = expected_ids(truth)
    for value, ids in expected.items():
        result = lookup(conn, TEST_TABLE, cipher, value)
        assert result.ids == ids
        assert result.candidates == len(ids) + result.false_positives
        assert result.false_positives >= 0


def test_server_sees_at_most_2_to_the_b_tags(conn, truth):
    bits = 2
    create_table(conn, TEST_TABLE)
    rows = ((i, "x", v) for i, v in enumerate(truth, start=1))
    load(conn, TEST_TABLE, rows, TagCipher(os.urandom(96), bits))
    distinct = conn.execute(f"SELECT count(DISTINCT country_tag) FROM {TEST_TABLE}").fetchone()[0]
    assert distinct <= 2**bits < K
    cts = conn.execute(f"SELECT count(DISTINCT country_ct) FROM {TEST_TABLE}").fetchone()[0]
    assert cts == ROWS, "the ciphertext column must stay fully randomized"


def test_lookup_uses_the_tag_index(conn, truth):
    cipher = TagCipher(os.urandom(96), 8)
    create_table(conn, TEST_TABLE)
    load(conn, TEST_TABLE, ((i, "x", v) for i, v in enumerate(truth, start=1)), cipher)
    with conn.transaction():
        conn.execute("SET LOCAL enable_seqscan = off")
        plan = "\n".join(
            line
            for (line,) in conn.execute(
                f"EXPLAIN (COSTS OFF) SELECT id, country_ct FROM {TEST_TABLE} "
                "WHERE country_tag = ANY(%s)",
                (cipher.search_tokens("MA"),),
            )
        )
    assert "test_tag_country_tag_idx" in plan, plan


def test_make_load_fills_the_customers_tag_table(conn):
    cipher = TagCipher(load_or_create_key(), DEFAULT_BITS)
    n = conn.execute("SELECT count(*) FROM t11.customers_tag").fetchone()[0]
    if n == 0:
        if REQUIRE_DB:
            pytest.fail("t11.customers_tag is empty, run: make load")
        pytest.skip("t11.customers_tag is empty, run: make load")
    rows = conn.execute(
        "SELECT c.country, t.country_ct, t.country_tag FROM customers c "
        "JOIN t11.customers_tag t USING (id) ORDER BY c.id LIMIT 200"
    ).fetchall()
    for country, ct, tag in rows:
        assert cipher.decrypt(bytes(ct)) == country
        assert bytes(tag) == cipher.tag(country)


def test_table_names_are_validated():
    assert checked("t11.ok_name") == "t11.ok_name"
    for bad in ("t11.x; DROP TABLE customers", "noschema", "t11.X-y"):
        with pytest.raises(ValueError):
            checked(bad)
