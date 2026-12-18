"""Padded TAG_b: every tag group holds the same number of rows, filled up with decoy rows.

TAG_b (t11.tag) merges values into 2^b tag groups, but the server still sees how many rows each
group holds. Those group sizes are what a frequency attack on the tags ranks, and what an
insert attacker watches grow. Padding the *groups* (not the values) hides them:

- Load: real rows get their normal tag. Each group is then filled with decoy rows up to the
  size of the largest group. A decoy is a normal row whose ciphertext encrypts DECOY ("--",
  same length as a country code, so the ciphertext has the same length) and whose tag is set to
  the group it pads. Rows are shuffled before COPY, so neither the ids nor the physical order
  in the heap (ctid) separate real rows from decoys.
- Insert of value v (group g = tag(v)):
    * a decoy is left in g: that decoy row is overwritten with v (counts do not move);
    * no decoy left in g: insert v in g, plus one new decoy in every other group
      (every count goes up by 1).
  An attacker who only sees counts sees "nothing changed" or "everything +1", never which
  group v is in.
- rewrite_all=True also re-encrypts one row in every other group on each insert (UPDATE with
  a fresh nonce, same plaintext). Without it, PostgreSQL's MVCC gives the overwritten row a new
  xmin, so an attacker who can read system columns sees which group was written. With it, every
  insert writes one row per group.
- Lookup: unchanged (t11.tag_store.lookup). The client decrypts every candidate and keeps the
  rows that hold v; decoys never match a country, so they are dropped like false positives.

groups="all" pads all 2^b groups, empty ones included, so the server always sees exactly 2^b
equal groups. groups="occupied" pads only the groups that hold real rows: cheaper when 2^b is
larger than the number of values, but it shows how many groups are in use, and the first insert
of a value whose group is empty creates a new group.

Not hidden (limitations, see docs/defense-design.md): the search pattern (which group a query
reads), probing by repeated inserts (how many decoys a group has left), and decoys must look
real in every other column (here name is "c<id>" for every row, so it carries nothing).
"""

import random
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

import psycopg

from t11.tag import TagCipher
from t11.tag_store import checked, create_table

DECOY = "--"
GROUPS = ("all", "occupied")


def group_tags(bits: int) -> list[bytes]:
    """Every possible tag value for b bits, in the same packing as t11.tag.truncate_bits."""
    n_bytes = (bits + 7) // 8
    return [g.to_bytes(n_bytes, "big") for g in range(2**bits)]


@dataclass(frozen=True)
class PaddedLoad:
    real_rows: int
    decoy_rows: int
    group_size: int  # rows per padded group
    groups: int  # padded groups
    real_ids: dict[int, str]  # row id -> value, for real rows (client-side knowledge only)

    @property
    def total_rows(self) -> int:
        return self.real_rows + self.decoy_rows

    @property
    def overhead(self) -> float:
        return self.total_rows / self.real_rows


def plan(values: list[str], cipher: TagCipher, groups: str = "all") -> dict[bytes, int]:
    """Decoys to add per group so that every padded group reaches the largest group's size."""
    if groups not in GROUPS:
        raise ValueError(f"groups must be one of {GROUPS}")
    sizes: dict[bytes, int] = defaultdict(int)
    for value in values:
        sizes[cipher.tag(value)] += 1
    padded = group_tags(cipher.bits) if groups == "all" else list(sizes)
    target = max(sizes.values())
    return {tag: target - sizes[tag] for tag in padded}


def load(
    conn: psycopg.Connection,
    table: str,
    values: list[str],
    cipher: TagCipher,
    groups: str = "all",
    seed: int | None = None,
) -> PaddedLoad:
    """Create the table and COPY the real rows plus the decoys, ids shuffled, then ANALYZE."""
    table = checked(table)
    decoys = plan(values, cipher, groups)
    rows: list[tuple[str, bytes | None]] = [(v, None) for v in values]
    rows += [(DECOY, tag) for tag, n in decoys.items() for _ in range(n)]
    # Shuffle the rows themselves, not only the ids: COPY writes rows to the heap in the order
    # it gets them, so real rows first and decoys after would show in physical order (ctid).
    random.Random(seed).shuffle(rows)
    create_table(conn, table)
    real_ids = {}
    with conn.transaction(), conn.cursor() as cur:
        with cur.copy(f"COPY {table} (id, name, country_ct, country_tag) FROM STDIN") as copy:
            for row_id, (value, forced_tag) in enumerate(rows, start=1):
                ct, tag = cipher.encrypt(value)
                copy.write_row((row_id, f"c{row_id}", ct, forced_tag or tag))
                if forced_tag is None:
                    real_ids[row_id] = value
    conn.execute(f"ANALYZE {table}")
    return PaddedLoad(
        real_rows=len(values),
        decoy_rows=sum(decoys.values()),
        group_size=(len(rows)) // len(decoys),
        groups=len(decoys),
        real_ids=real_ids,
    )


def _decoy_in(conn: psycopg.Connection, table: str, cipher: TagCipher, tag: bytes) -> int | None:
    """Id of one decoy row in group `tag`, found client-side (the server can't tell decoys)."""
    rows = conn.execute(f"SELECT id, country_ct FROM {table} WHERE country_tag = %s", (tag,))
    for row_id, ct in rows.fetchall():
        if cipher.decrypt(bytes(ct)) == DECOY:
            return row_id
    return None


def _next_id(conn: psycopg.Connection, table: str) -> int:
    return conn.execute(f"SELECT coalesce(max(id), 0) + 1 FROM {table}").fetchone()[0]


def insert(
    conn: psycopg.Connection,
    table: str,
    cipher: TagCipher,
    value: str,
    pad_groups: Iterable[bytes],
    rewrite_all: bool = False,
) -> int:
    """Insert `value` keeping every padded group the same size. Returns the real row's id.

    pad_groups: the tags of the padded groups (group_tags(bits) for groups="all").
    One transaction, so an observer sees the whole change at once.
    """
    table = checked(table)
    pad_groups = list(pad_groups)
    tag = cipher.tag(value)
    if tag not in pad_groups:
        raise ValueError("value's group is not padded (groups='occupied'): reload the table")
    with conn.transaction():
        decoy = _decoy_in(conn, table, cipher, tag)
        if decoy is not None:
            conn.execute(
                f"UPDATE {table} SET country_ct = %s WHERE id = %s",
                (cipher.encrypt(value)[0], decoy),
            )
            row_id = decoy
        else:
            # one new row per padded group, ids shuffled so the real row's id is not the first
            first = _next_id(conn, table)
            new_ids = list(range(first, first + len(pad_groups)))
            random.shuffle(new_ids)
            for new_id, group in zip(new_ids, pad_groups, strict=True):
                plain = value if group == tag else DECOY
                conn.execute(
                    f"INSERT INTO {table} VALUES (%s, %s, %s, %s)",
                    (new_id, f"c{new_id}", cipher.encrypt(plain)[0], group),
                )
                if group == tag:
                    row_id = new_id
        if rewrite_all and decoy is not None:
            for group in pad_groups:
                if group == tag:
                    continue
                row = conn.execute(
                    f"SELECT id, country_ct FROM {table} WHERE country_tag = %s LIMIT 1",
                    (group,),
                ).fetchone()
                if row is None:
                    continue
                other_id, ct = row
                plain = cipher.decrypt(bytes(ct))
                conn.execute(
                    f"UPDATE {table} SET country_ct = %s WHERE id = %s",
                    (cipher.encrypt(plain)[0], other_id),
                )
    return row_id
