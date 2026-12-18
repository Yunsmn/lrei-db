"""Padded TAG_b: planning without a database, then load / insert / lookup on PostgreSQL.

The DB tests are skipped when the database is unreachable, unless T11_REQUIRE_DB=1 (CI).
"""

import os
from collections import Counter

import psycopg
import pytest

from t11.config import dsn
from t11.data import sample, zipf_pmf
from t11.tag import TagCipher
from t11.tag_pad import DECOY, group_tags, insert, load, plan
from t11.tag_store import lookup

REQUIRE_DB = os.environ.get("T11_REQUIRE_DB") == "1"
TABLE = "t11.test_tag_pad"
MASTER = bytes(range(96))
TRUTH = sample(zipf_pmf(20, 1.0), 2000, seed=11)


def test_group_tags_match_the_tag_packing():
    for bits in (1, 2, 4, 8, 12):
        tags = group_tags(bits)
        assert len(tags) == 2**bits == len(set(tags))
        cipher = TagCipher(MASTER, bits)
        assert {cipher.tag(f"v{i}") for i in range(500)} <= set(tags)


@pytest.mark.parametrize("bits", [2, 3, 4])
def test_plan_fills_every_group_to_the_largest(bits):
    cipher = TagCipher(MASTER, bits)
    sizes = Counter(cipher.tag(v) for v in TRUTH)
    decoys = plan(TRUTH, cipher, "all")
    assert set(decoys) == set(group_tags(bits))
    assert {sizes[t] + decoys[t] for t in decoys} == {max(sizes.values())}
    assert min(decoys.values()) == 0  # the largest group gets no decoy


def test_plan_occupied_only_pads_used_groups():
    cipher = TagCipher(MASTER, 8)
    decoys = plan(TRUTH, cipher, "occupied")
    assert set(decoys) == {cipher.tag(v) for v in set(TRUTH)}


def test_decoy_ciphertext_has_the_length_of_a_country():
    cipher = TagCipher(MASTER, 2)
    assert len(cipher.encrypt(DECOY)[0]) == len(cipher.encrypt("MA")[0])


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
        connection.execute(f"DROP TABLE IF EXISTS {TABLE}")


def tag_counts(conn) -> dict[bytes, int]:
    rows = conn.execute(f"SELECT country_tag, count(*) FROM {TABLE} GROUP BY 1").fetchall()
    return {bytes(t): n for t, n in rows}


@pytest.mark.db
def test_load_gives_equal_groups_and_correct_lookups(conn):
    cipher = TagCipher(MASTER, 2)
    loaded = load(conn, TABLE, TRUTH, cipher, seed=1)
    counts = tag_counts(conn)
    assert len(counts) == 4 and len(set(counts.values())) == 1
    assert sum(counts.values()) == loaded.total_rows
    assert sorted(conn.execute(f"SELECT id FROM {TABLE}").fetchall()) == [
        (i,) for i in range(1, loaded.total_rows + 1)
    ]
    heap_order = [i for (i,) in conn.execute(f"SELECT id FROM {TABLE} ORDER BY ctid LIMIT 2000")]
    real_share = sum(i in loaded.real_ids for i in heap_order) / len(heap_order)
    assert abs(real_share - loaded.real_rows / loaded.total_rows) < 0.1  # not "real rows first"
    for value in set(TRUTH):
        expected = sorted(i for i, v in loaded.real_ids.items() if v == value)
        assert list(lookup(conn, TABLE, cipher, value).ids) == expected


@pytest.mark.db
@pytest.mark.parametrize("rewrite_all", [False, True])
def test_insert_moves_no_count_or_every_count(conn, rewrite_all):
    cipher = TagCipher(MASTER, 2)
    load(conn, TABLE, TRUTH, cipher, seed=2)
    groups = group_tags(2)
    for value in ["MA", "NG", "MA", "ZZ", "FR"] * 4:
        before = tag_counts(conn)
        before_hits = len(lookup(conn, TABLE, cipher, value).ids)
        row_id = insert(conn, TABLE, cipher, value, groups, rewrite_all=rewrite_all)
        after = tag_counts(conn)
        deltas = {after[t] - before[t] for t in groups}
        assert deltas in ({0}, {1})  # nothing moved, or every group grew by one
        result = lookup(conn, TABLE, cipher, value)
        assert row_id in result.ids and len(result.ids) == before_hits + 1
