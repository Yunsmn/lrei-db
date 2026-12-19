"""The demo's insert attacker: one insert shows the tag group on TAG_b, not on padded TAG_b.

Skipped when PostgreSQL is unreachable, unless T11_REQUIRE_DB=1 (CI).
"""

import os

import psycopg
import pytest

from t11.config import dsn
from t11.data import sample, zipf_pmf
from t11.demo import insert_tagged, verdict, watch_insert
from t11.tag import TagCipher
from t11.tag_pad import group_tags, insert
from t11.tag_pad import load as load_padded
from t11.tag_store import create_table, load

BITS = 2
TAG_TABLE = "t11.test_demo_tag"
PAD_TABLE = "t11.test_demo_pad"
MASTER = bytes(range(96))
TRUTH = sample(zipf_pmf(20, 1.0), 2000, seed=5)


@pytest.mark.parametrize(
    ("growth", "written", "expected"),
    [
        ([0, 1, 0, 0], [False, True, False, False], "MA is in group 01"),
        ([0, 0, 0, 0], [False, False, True, False], "MA is in group 10"),  # no rewrite: xmin
        ([0, 0, 0, 0], [True] * 4, "cannot tell the group"),
        ([1, 1, 1, 1], [True] * 4, "cannot tell the group"),
        ([0, 0, 0, 0], [False] * 4, "cannot tell the group"),
    ],
)
def test_verdict_names_a_group_only_when_one_stands_out(growth, written, expected):
    assert verdict("MA", growth, written, ["00", "01", "10", "11"]) == expected


@pytest.fixture(scope="module")
def conn():
    try:
        connection = psycopg.connect(dsn(), connect_timeout=5, autocommit=True)
    except psycopg.OperationalError as exc:
        if os.environ.get("T11_REQUIRE_DB") == "1":
            pytest.fail(f"T11_REQUIRE_DB=1 but PostgreSQL is unreachable: {exc}")
        pytest.skip("PostgreSQL not running (make up)")
    with connection:
        yield connection
        connection.execute(f"DROP TABLE IF EXISTS {TAG_TABLE}, {PAD_TABLE}")


@pytest.mark.db
def test_insert_attacker_sees_the_group_only_without_padding(conn):
    cipher = TagCipher(MASTER, BITS)
    groups = group_tags(BITS)
    create_table(conn, TAG_TABLE)
    load(conn, TAG_TABLE, ((i, f"c{i}", v) for i, v in enumerate(TRUTH, 1)), cipher)
    load_padded(conn, PAD_TABLE, TRUTH, cipher, seed=1)
    for value in ("MA", "US", "FR", "ES"):
        only_its_group = [tag == cipher.tag(value) for tag in groups]
        growth, written = watch_insert(
            conn, TAG_TABLE, BITS, lambda v=value: insert_tagged(conn, TAG_TABLE, cipher, v)
        )
        assert [g == 1 for g in growth] == written == only_its_group
        growth, written = watch_insert(
            conn, PAD_TABLE, BITS,
            lambda v=value: insert(conn, PAD_TABLE, cipher, v, groups, rewrite_all=True),
        )  # fmt: skip
        assert len(set(growth)) == 1 and all(written)
