"""Guided live demo: show the commands, their output, and the inference at each step.

Uses the same synthetic data, keys, tables and operations as t11.demo. The original demo
remains available. This script only replaces its presentation flow; it does not run the
full experiments or write to results/.

Usage: uv run python -m t11.demo_guided --pause
"""

import argparse
import os
import sys
from functools import partial
from string import ascii_uppercase

import psycopg

from t11 import demo
from t11.attack import counts_from_pg_stats, frequency_attack
from t11.config import dsn
from t11.crypto import ciphers_from_master
from t11.data import sample, zipf_pmf
from t11.tag import TagCipher
from t11.tag_pad import group_tags, insert, plan
from t11.tag_pad import load as load_padded
from t11.tag_store import LOOKUP_SQL, lookup


def show(label: str, *lines: str) -> None:
    print(f"\n[{label}]")
    for line in lines:
        print(line)


def step_storage(conn, truth: list[str], master: bytes, pause: bool) -> None:
    demo.step("1. Client stores encrypted countries; DET equality lookup", pause)
    show(
        "CLIENT OPERATION",
        "For each country: encrypt on the Python client, then COPY ciphertext into PostgreSQL.",
        "The example encryptions below use the same key as the loaded tables.",
    )
    show("LIVE OUTPUT")
    demo.show_storage(conn, truth, master)

    _, det = ciphers_from_master(master)
    token = det.encrypt("MA")
    sql = f"SELECT id FROM {demo.DET_TABLE} WHERE country_ct = %s"
    show(
        "CLIENT QUERY SENT TO POSTGRESQL",
        f"MA -> DET ciphertext parameter 0x{token.hex()}",
        f"{sql};",
    )
    rows = conn.execute(sql, (token,)).fetchall()
    show("LIVE OUTPUT", f"Matching ids returned: {len(rows):,}")
    show(
        "WHAT IT REVEALS",
        "PostgreSQL compares indexed ciphertext bytes without receiving the key or 'MA'.",
        "Equal DET ciphertexts also reveal which stored rows have the same country.",
        "The displayed TAG ciphertexts above are fresh examples, not rows read back from SQL.",
    )


def step_statistics(conn, pause: bool) -> None:
    demo.step("2. Database observer reads planner statistics", pause)
    show(
        "ATTACKER SQL",
        "SELECT n_distinct, most_common_freqs FROM pg_stats",
        "WHERE schemaname = 't11' AND tablename = %s AND attname = %s;",
        "Parameters: ('demo_det', 'country_ct'), then ('demo_tag2', 'country_tag')",
    )
    show("LIVE OUTPUT")
    demo.show_stats(conn)
    show(
        "WHAT IT REVEALS",
        "ANALYZE published the encrypted-value and tag-group frequencies for query planning.",
        "The observer reads them without decrypting or scanning the customer table.",
    )


def step_attack(conn, truth: list[str], aux: dict[str, float], pause: bool) -> None:
    demo.step("3. Attacker rank-matches those frequencies", pause)
    show(
        "ATTACKER OPERATION",
        "counts = counts_from_pg_stats(conn, 't11.demo_det', 'country_ct')",
        "aux = zipf_pmf(20, 1.0)  # public country distribution",
        "guesses = frequency_attack(counts, aux)",
        "For each ciphertext, guess the country with the same frequency rank.",
    )
    counts = counts_from_pg_stats(conn, demo.DET_TABLE, "country_ct")
    guesses = frequency_attack(counts, aux)
    show("LIVE OUTPUT: THREE ATTACKER GUESSES")
    for ciphertext, count in sorted(counts.items(), key=lambda item: -item[1])[:3]:
        print(
            f"0x{ciphertext.hex()[:12]}...  about {count:,} rows -> guessed {guesses[ciphertext]}"
        )
    show("EVALUATOR OPERATION", "Compare guesses with the private synthetic truth to score them.")
    show("LIVE OUTPUT: ROW RECOVERY")
    demo.show_attack(conn, truth, aux)
    show(
        "WHAT IT REVEALS",
        "The attacker needs no key. PostgreSQL's frequencies plus a known distribution help",
        "identify countries. This one-key demonstration is not the repeated experiment result.",
    )


def step_lookup(conn, truth: list[str], master: bytes, pause: bool) -> None:
    demo.step("4. Legitimate client searches for MA using TAG_2", pause)
    bits = demo.TAG_BITS[0]
    cipher = TagCipher(master, bits)
    table = demo.tag_table(bits)
    tokens = cipher.search_tokens("MA")
    sql = LOOKUP_SQL.format(table=table)
    show(
        "CLIENT QUERY SENT TO POSTGRESQL",
        f"MA -> tag parameter {[token.hex() for token in tokens]}",
        f"{sql};",
    )
    plan = conn.execute(f"EXPLAIN (COSTS OFF) {sql}", (tokens,)).fetchall()
    show("LIVE OUTPUT: POSTGRESQL PLAN")
    for (line,) in plan:
        print(line)
    result = lookup(conn, table, cipher, "MA")
    expected = sum(value == "MA" for value in truth)
    missed = expected - len(result.ids)
    show(
        "LIVE OUTPUT: CLIENT FILTERING",
        f"Rows sent by PostgreSQL: {result.candidates:,}",
        f"Other countries dropped after decryption: {result.false_positives:,}",
        f"MA rows kept: {len(result.ids):,}; missed: {missed}",
    )
    if missed:
        raise RuntimeError(f"TAG lookup missed {missed} MA rows")
    show(
        "WHAT IT REVEALS",
        "The short tag narrows the search, but the client must decrypt and filter the group.",
        "Read the plan above: PostgreSQL may choose an index or a sequential scan for TAG_2.",
    )


def second_insert_value(cipher: TagCipher, decoys: dict[bytes, int]) -> str:
    """Choose a known value that exercises the padding path opposite to MA's."""
    ma_tag = cipher.tag("MA")
    ma_replaces = decoys[ma_tag] > 0
    candidates = ["US", *zipf_pmf(demo.K, 1.0)]
    candidates.extend(left + right for left in ascii_uppercase for right in ascii_uppercase)
    for value in candidates:
        tag = cipher.tag(value)
        if value != "MA" and (
            (ma_replaces and decoys[tag] == 0) or (not ma_replaces and tag != ma_tag)
        ):
            return value
    raise RuntimeError("could not find an input for the other padding path")


def step_insert(conn, truth: list[str], master: bytes, pause: bool) -> None:
    demo.step("5. Known inserts against TAG and padded TAG with rewrite", pause)
    bits = demo.TAG_BITS[0]
    cipher = TagCipher(master, bits)
    tag_table = demo.tag_table(bits)
    groups = group_tags(bits)
    show(
        "CLIENT OPERATION",
        f"tag_pad.load(conn, '{demo.PAD_TABLE}', truth, cipher)",
        "Encrypt real rows and decoys; pad all four tag groups to the same size.",
    )
    loaded = load_padded(conn, demo.PAD_TABLE, truth, cipher)
    labels = [demo.bits_of(tag, bits) for tag in groups]
    show("LIVE OUTPUT: ROWS PER GROUP", "groups:       " + "  ".join(labels))
    print("TAG_2:        " + "  ".join(map(str, demo.group_sizes(conn, tag_table, bits))))
    print("padded TAG_2: " + "  ".join(map(str, demo.group_sizes(conn, demo.PAD_TABLE, bits))))
    print(f"Stored rows after padding: {loaded.total_rows:,} ({loaded.overhead:.2f}x real rows)")

    inserts = ("MA", second_insert_value(cipher, plan(truth, cipher)))
    print(f"Test inserts: {inserts[0]} and {inserts[1]} (chosen to show both padding paths).")
    for value in inserts:
        for name, table in (("TAG_2", tag_table), ("padded + rewrite", demo.PAD_TABLE)):
            show(
                "ATTACKER OBSERVATION",
                f"Before and after the known {value} insert:",
                f"SELECT country_tag, count(*) FROM {table} GROUP BY 1;",
                f"SELECT DISTINCT country_tag FROM {table}",
                "WHERE xmin::text::bigint > <before-xid>;",
            )
            if name == "TAG_2":
                show(
                    "CLIENT OPERATION",
                    f"insert_tagged(conn, '{table}', cipher, '{value}')",
                    f"INSERT INTO {table} VALUES (%s, %s, %s, %s);",
                    "The client binds id, name, ciphertext and tag; it never sends the key.",
                )
                action = partial(demo.insert_tagged, conn, table, cipher, value)
            else:
                show(
                    "CLIENT OPERATION",
                    "groups = group_tags(2)",
                    f"tag_pad.insert(conn, '{table}', cipher, '{value}',",
                    "               groups, rewrite_all=True)",
                    f"SQL: SELECT id, country_ct FROM {table} WHERE country_tag = %s;",
                    "Client decrypts candidates to find a decoy in that group.",
                    "SQL: UPDATE one decoy, or INSERT one row in every group;",
                    "on replacement, UPDATE one row in each other group. Commit together.",
                )
                action = partial(insert, conn, table, cipher, value, groups, rewrite_all=True)
            before = demo.group_sizes(conn, table, bits)
            growth, written = demo.watch_insert(conn, table, bits, action)
            after = demo.group_sizes(conn, table, bits)
            changed = [label for label, hit in zip(labels, written, strict=True) if hit]
            show(
                "LIVE OUTPUT",
                f"{name}, inserted {value}: before {before} -> after {after}",
                f"Count changes: {growth}; groups with new row versions: {changed}",
                f"Attacker conclusion: {demo.verdict(value, growth, written, labels)}",
            )
            if name != "TAG_2":
                path = (
                    "replaced a decoy and rewrote the other groups"
                    if not any(growth)
                    else ("added one row to every group")
                )
                print(f"Client path taken: {path}.")
    result = lookup(conn, demo.PAD_TABLE, cipher, "MA")
    expected = sum(value == "MA" for value in truth) + inserts.count("MA")
    show(
        "LIVE OUTPUT: SEARCH STILL WORKS",
        f"MA candidates: {result.candidates:,}; MA rows kept: {len(result.ids):,}; "
        f"expected: {expected:,}",
    )
    if len(result.ids) != expected:
        raise RuntimeError("padded lookup did not return the expected MA rows")
    show(
        "WHAT IT REVEALS",
        "With TAG, one group stands out. With padding and rewrite, these count and xmin",
        "observations do not identify the inserted country's tag.",
        "Other leaks were not tested here.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pause", action="store_true", help="wait for Enter before each step")
    args = parser.parse_args()
    aux = zipf_pmf(demo.K, 1.0)
    truth = sample(aux, demo.ROWS, seed=demo.SEED)
    master = os.urandom(96)
    try:
        with psycopg.connect(dsn(), autocommit=True) as conn:
            show(
                "CLIENT SETUP",
                f"sample(zipf_pmf({demo.K}, 1.0), {demo.ROWS}, seed={demo.SEED})",
                "master = os.urandom(96)  # fresh symmetric key, kept by the Python client",
                "Create demo DET/TAG tables; encrypt and COPY rows.",
                "COPY t11.demo_det (id, name, country_ct) FROM STDIN;",
                "COPY t11.demo_tag2 (id, name, country_ct, country_tag) FROM STDIN;",
                "COPY t11.demo_tag4 (id, name, country_ct, country_tag) FROM STDIN;",
                "ANALYZE computes planner statistics.",
            )
            demo.setup(conn, truth, master)
            show("LIVE OUTPUT", f"Loaded {len(truth):,} synthetic customers into demo tables.")
            step_storage(conn, truth, master, args.pause)
            step_statistics(conn, args.pause)
            step_attack(conn, truth, aux, args.pause)
            step_lookup(conn, truth, master, args.pause)
            step_insert(conn, truth, master, args.pause)
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Start it with: make up", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
