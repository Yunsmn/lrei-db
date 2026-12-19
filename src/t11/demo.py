"""Live demo for presentations: what the server sees, the attack, and a tag search.

Usage:  uv run python -m t11.demo [--pause]
Needs:  make up  (PostgreSQL running). Uses its own tables t11.demo_*, nothing else is touched.

Five steps on 10,000 customers with a skewed country (Zipf over 20 countries) and a fresh key:
  1. what the server stores, deterministic vs TAG_b
  2. what pg_stats hands the attacker (no table scan)
  3. the frequency attack on deterministic encryption and on tags (one run, illustration only;
     the measured results are the experiments)
  4. a search for MA through the tag index: rows returned, false positives dropped
  5. an attacker who can insert rows: TAG_b shows the group of the new row, padding hides it
"""

import argparse
import os
import sys
from collections import Counter

import psycopg

from t11.attack import counts_from_pg_stats, frequency_attack, guess_rows
from t11.config import dsn
from t11.crypto import ciphers_from_master
from t11.data import sample, zipf_pmf
from t11.load import copy_rows
from t11.tag import TagCipher
from t11.tag_pad import group_tags, insert
from t11.tag_pad import load as load_padded
from t11.tag_store import create_table, load, lookup

ROWS = 10_000
K = 20
SEED = 1
DET_TABLE = "t11.demo_det"
TAG_BITS = (2, 4)
PAD_TABLE = "t11.demo_pad2"
INSERTS = ("MA", "US")
SHOW = ("MA", "MA", "FR", "ES", "US")


def step(title: str, pause: bool) -> None:
    if pause:
        input("\n[Enter] ")
    print(f"\n=== {title} " + "=" * max(0, 70 - len(title)))


def short(blob: bytes) -> str:
    return bytes(blob)[:6].hex() + "..."


def bits_of(tag: bytes, bits: int) -> str:
    return format(int.from_bytes(tag, "big"), f"0{bits}b")


def tag_table(bits: int) -> str:
    return f"t11.demo_tag{bits}"


def setup(conn, truth: list[str], master: bytes) -> None:
    _, det = ciphers_from_master(master)
    conn.execute(f"DROP TABLE IF EXISTS {DET_TABLE}")
    conn.execute(
        f"CREATE TABLE {DET_TABLE} "
        "(id int PRIMARY KEY, name text NOT NULL, country_ct bytea NOT NULL)"
    )
    conn.execute(f"CREATE INDEX demo_det_ct_idx ON {DET_TABLE} (country_ct)")
    with conn.transaction():
        copy_rows(conn, DET_TABLE, ((i, f"c{i}", det.encrypt(v)) for i, v in enumerate(truth, 1)))
    conn.execute(f"ANALYZE {DET_TABLE}")
    for bits in TAG_BITS:
        create_table(conn, tag_table(bits))
        rows = ((i, f"c{i}", v) for i, v in enumerate(truth, 1))
        load(conn, tag_table(bits), rows, TagCipher(master, bits))


def show_storage(conn, truth: list[str], master: bytes) -> None:
    _, det = ciphers_from_master(master)
    tag = TagCipher(master, TAG_BITS[0])
    print(f"{'country':<8} {'deterministic ciphertext':<26} {'TAG ciphertext':<18} tag (b=2)")
    for value in SHOW:
        ct, t = tag.encrypt(value)
        print(f"{value:<8} {short(det.encrypt(value)):<26} {short(ct):<18} {bits_of(t, tag.bits)}")
    print("\nDeterministic: same country, same ciphertext. TAG: new ciphertext every time,")
    print("and the short tag is shared by several countries.")


def show_stats(conn) -> None:
    for table, column in ((DET_TABLE, "country_ct"), (tag_table(TAG_BITS[0]), "country_tag")):
        n_distinct, freqs = conn.execute(
            "SELECT n_distinct, most_common_freqs FROM pg_stats "
            "WHERE schemaname = 't11' AND tablename = %s AND attname = %s",
            (table.split(".")[1], column),
        ).fetchone()
        top = ", ".join(f"{f:.3f}" for f in (freqs or [])[:6])
        print(f"{table}.{column}: n_distinct = {n_distinct:g}, most common freqs = {{{top}, ...}}")
    print("\nThe attacker gets these from the planner's statistics, without reading the table.")


def attack(conn, table: str, column: str, truth: list[str], aux: dict[str, float]) -> float:
    counts = counts_from_pg_stats(conn, table, column)
    mapping = frequency_attack(counts, aux)
    stored = [bytes(v) for (v,) in conn.execute(f"SELECT {column} FROM {table} ORDER BY id")]
    guesses = guess_rows(stored, mapping, aux)
    return 100 * sum(g == t for g, t in zip(guesses, truth, strict=True)) / len(truth)


def show_attack(conn, truth: list[str], aux: dict[str, float]) -> None:
    chance = 100 * Counter(truth).most_common(1)[0][1] / len(truth)
    print(f"{'scheme':<28} rows recovered")
    print(f"{'deterministic':<28} {attack(conn, DET_TABLE, 'country_ct', truth, aux):5.1f}%")
    for bits in TAG_BITS:
        pct = attack(conn, tag_table(bits), "country_tag", truth, aux)
        print(f"{f'TAG b={bits}':<28} {pct:5.1f}%")
    print(f"{'chance (always the top one)':<28} {chance:5.1f}%")
    print("\nOne run with one key, for illustration.")
    print("The measured results come from the experiments.")


def show_search(conn, truth: list[str], master: bytes) -> None:
    bits = TAG_BITS[0]
    cipher = TagCipher(master, bits)
    table = tag_table(bits)
    plan = conn.execute(
        f"EXPLAIN (COSTS OFF) SELECT id, country_ct FROM {table} WHERE country_tag = ANY(%s)",
        (cipher.search_tokens("MA"),),
    ).fetchall()
    index_line = next((line.strip() for (line,) in plan if "Index" in line), plan[0][0])
    print("Plan:", index_line)
    result = lookup(conn, table, cipher, "MA")
    real = sum(v == "MA" for v in truth)
    tag = bits_of(cipher.tag("MA"), bits)
    print(f"Rows returned by the index (tag {tag}): {result.candidates}")
    print(f"Dropped by the client after decryption (other countries): {result.false_positives}")
    missed = real - len(result.ids)
    print(f"MA rows kept: {len(result.ids)}  (true count: {real}, missed: {missed})")


def group_sizes(conn, table: str, bits: int) -> list[int]:
    counts = conn.execute(f"SELECT country_tag, count(*) FROM {table} GROUP BY 1").fetchall()
    sizes = {bytes(t): n for t, n in counts}
    return [sizes.get(tag, 0) for tag in group_tags(bits)]


def watch_insert(conn, table: str, bits: int, do_insert) -> tuple[list[int], list[bool]]:
    """What an insert attacker sees: growth of each group, and which groups were written (xmin)."""
    before = group_sizes(conn, table, bits)
    since = conn.execute("SELECT txid_current() % 4294967296").fetchone()[0]
    do_insert()
    growth = [a - b for a, b in zip(group_sizes(conn, table, bits), before, strict=True)]
    rows = conn.execute(
        f"SELECT DISTINCT country_tag FROM {table} WHERE xmin::text::bigint > %s", (since,)
    ).fetchall()
    written = {bytes(t) for (t,) in rows}
    return growth, [tag in written for tag in group_tags(bits)]


def insert_tagged(conn, table: str, cipher: TagCipher, value: str) -> None:
    row_id = conn.execute(f"SELECT max(id) + 1 FROM {table}").fetchone()[0]
    row = (row_id, f"c{row_id}", *cipher.encrypt(value))
    conn.execute(f"INSERT INTO {table} VALUES (%s, %s, %s, %s)", row)


def verdict(value: str, growth: list[int], written: list[bool], names: list[str]) -> str:
    """The attacker learns the group only when exactly one stands out (counts, then xmin)."""
    for signal in (growth, written):
        changed = [name for name, hit in zip(names, signal, strict=True) if hit]
        if len(changed) == 1:
            return f"{value} is in group {changed[0]}"
    return "cannot tell the group"


def show_padding(conn, truth: list[str], master: bytes) -> None:
    bits = TAG_BITS[0]
    cipher = TagCipher(master, bits)
    table = tag_table(bits)
    loaded = load_padded(conn, PAD_TABLE, truth, cipher)
    names = [format(g, f"0{bits}b") for g in range(2**bits)]
    print(f"{'rows per tag group':<24}" + "".join(f"{n:>8}" for n in names))
    for label, name in ((f"TAG b={bits}", table), (f"padded TAG b={bits}", PAD_TABLE)):
        print(f"{label:<24}" + "".join(f"{n:>8}" for n in group_sizes(conn, name, bits)))
    print(f"Decoy rows make all groups equal: {loaded.overhead:.2f}x the rows with this key.")

    print("\nThe attacker gets one known customer inserted and compares before and after:")
    for value in INSERTS:
        seen = (
            ("TAG", watch_insert(
                conn, table, bits, lambda v=value: insert_tagged(conn, table, cipher, v))),
            ("padded", watch_insert(
                conn, PAD_TABLE, bits,
                lambda v=value: insert(
                    conn, PAD_TABLE, cipher, v, group_tags(bits), rewrite_all=True))),
        )  # fmt: skip
        for label, (growth, written) in seen:
            print(
                f"  insert {value}, {label:<7} growth {growth}, "
                f"groups written {sum(written)}/{len(written)} "
                f"-> {verdict(value, growth, written, names)}"
            )

    result = lookup(conn, PAD_TABLE, cipher, "MA")
    real = sum(v == "MA" for v in truth) + INSERTS.count("MA")
    print(f"\nSearching MA still works: {result.candidates} rows returned, {len(result.ids)} kept")
    print(f"(true count: {real}). Cost: more rows stored and returned.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pause", action="store_true", help="wait for Enter between steps")
    args = parser.parse_args()
    pmf = zipf_pmf(K, 1.0)
    truth = sample(pmf, ROWS, seed=SEED)
    master = os.urandom(96)
    try:
        with psycopg.connect(dsn(), autocommit=True) as conn:
            print(f"Loading {ROWS:,} customers (skewed, {K} countries) with a fresh key...")
            setup(conn, truth, master)
            step("1. What the server stores", args.pause)
            show_storage(conn, truth, master)
            step("2. What pg_stats hands the attacker", args.pause)
            show_stats(conn)
            step("3. Frequency attack", args.pause)
            show_attack(conn, truth, pmf)
            step("4. Searching for MA with the tag", args.pause)
            show_search(conn, truth, master)
            step("5. Padding against an attacker who inserts rows", args.pause)
            show_padding(conn, truth, master)
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Start it with: make up", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
