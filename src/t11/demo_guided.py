"""Show the live demo operations and their outputs.

Usage: uv run python -m t11.demo_guided --pause
"""

import argparse
import os
import sys
from collections import Counter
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


def step(number: int, pause: bool) -> None:
    if pause:
        input("\n[Enter] ")
    print(f"\n=== {number} ===")


def step_storage(conn, master: bytes, pause: bool) -> None:
    step(1, pause)
    show(
        "CLIENT COMMAND",
        "for value in ('MA', 'MA', 'FR', 'ES', 'US'):",
        "    det.encrypt(value); tag.encrypt(value)",
    )
    show("OUTPUT")
    _, det = ciphers_from_master(master)
    tag = TagCipher(master, demo.TAG_BITS[0])
    print(f"{'country':<8} {'DET ciphertext':<26} {'TAG ciphertext':<18} tag (b=2)")
    for value in demo.SHOW:
        ct, token = tag.encrypt(value)
        print(
            f"{value:<8} {demo.short(det.encrypt(value)):<26} "
            f"{demo.short(ct):<18} {demo.bits_of(token, tag.bits)}"
        )

    token = det.encrypt("MA")
    sql = f"SELECT id FROM {demo.DET_TABLE} WHERE country_ct = %s"
    show(
        "CLIENT SQL",
        f"{sql};",
        f"country_ct parameter: 0x{token.hex()}",
    )
    rows = conn.execute(sql, (token,)).fetchall()
    show("OUTPUT", f"Matching ids returned: {len(rows):,}")


def step_statistics(conn, pause: bool) -> None:
    step(2, pause)
    show(
        "ATTACKER SQL",
        "SELECT n_distinct, most_common_freqs FROM pg_stats",
        "WHERE schemaname = 't11' AND tablename = %s AND attname = %s;",
        "parameters: ('demo_det', 'country_ct'), then ('demo_tag2', 'country_tag')",
    )
    show("OUTPUT")
    for table, column in (
        (demo.DET_TABLE, "country_ct"),
        (demo.tag_table(demo.TAG_BITS[0]), "country_tag"),
    ):
        n_distinct, freqs = conn.execute(
            "SELECT n_distinct, most_common_freqs FROM pg_stats "
            "WHERE schemaname = 't11' AND tablename = %s AND attname = %s",
            (table.split(".")[1], column),
        ).fetchone()
        top = ", ".join(f"{freq:.3f}" for freq in (freqs or [])[:6])
        print(f"{table}.{column}: n_distinct = {n_distinct:g}, most common freqs = {{{top}, ...}}")


def step_attack(conn, truth: list[str], aux: dict[str, float], pause: bool) -> None:
    step(3, pause)
    show(
        "ATTACKER COMMAND",
        "counts = counts_from_pg_stats(conn, 't11.demo_det', 'country_ct')",
        "aux = zipf_pmf(20, 1.0)",
        "guesses = frequency_attack(counts, aux)",
    )
    counts = counts_from_pg_stats(conn, demo.DET_TABLE, "country_ct")
    guesses = frequency_attack(counts, aux)
    show("OUTPUT: THREE GUESSES")
    for ciphertext, count in sorted(counts.items(), key=lambda item: -item[1])[:3]:
        print(
            f"0x{ciphertext.hex()[:12]}...  about {count:,} rows -> guessed {guesses[ciphertext]}"
        )
    show(
        "EVALUATOR COMMAND",
        "demo.attack(conn, 't11.demo_det', 'country_ct', truth, aux)",
        "demo.attack(conn, 't11.demo_tag2', 'country_tag', truth, aux)",
        "demo.attack(conn, 't11.demo_tag4', 'country_tag', truth, aux)",
    )
    show("OUTPUT: ROW RECOVERY")
    chance = 100 * Counter(truth).most_common(1)[0][1] / len(truth)
    print(f"{'scheme':<28} rows recovered")
    print(f"{'DET':<28} {demo.attack(conn, demo.DET_TABLE, 'country_ct', truth, aux):5.1f}%")
    for bits in demo.TAG_BITS:
        pct = demo.attack(conn, demo.tag_table(bits), "country_tag", truth, aux)
        print(f"{f'TAG b={bits}':<28} {pct:5.1f}%")
    print(f"{'top-country baseline':<28} {chance:5.1f}%")


def step_lookup(conn, truth: list[str], master: bytes, pause: bool) -> None:
    step(4, pause)
    bits = demo.TAG_BITS[0]
    cipher = TagCipher(master, bits)
    table = demo.tag_table(bits)
    tokens = cipher.search_tokens("MA")
    sql = LOOKUP_SQL.format(table=table)
    show(
        "CLIENT SQL",
        f"{sql};",
        f"country_tag parameter: {[token.hex() for token in tokens]}",
    )
    plan = conn.execute(f"EXPLAIN (COSTS OFF) {sql}", (tokens,)).fetchall()
    show("OUTPUT: POSTGRESQL PLAN")
    for (line,) in plan:
        print(line)
    result = lookup(conn, table, cipher, "MA")
    expected = sum(value == "MA" for value in truth)
    missed = expected - len(result.ids)
    show(
        "OUTPUT: CLIENT FILTERING",
        f"Rows sent by PostgreSQL: {result.candidates:,}",
        f"Other countries dropped after decryption: {result.false_positives:,}",
        f"MA rows kept: {len(result.ids):,}; missed: {missed}",
    )
    if missed:
        raise RuntimeError(f"TAG lookup missed {missed} MA rows")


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
    step(5, pause)
    bits = demo.TAG_BITS[0]
    cipher = TagCipher(master, bits)
    tag_table = demo.tag_table(bits)
    groups = group_tags(bits)
    show(
        "CLIENT COMMAND",
        f"tag_pad.load(conn, '{demo.PAD_TABLE}', truth, cipher)",
    )
    loaded = load_padded(conn, demo.PAD_TABLE, truth, cipher)
    labels = [demo.bits_of(tag, bits) for tag in groups]
    show("OUTPUT: ROWS PER GROUP", "groups:       " + "  ".join(labels))
    print("TAG_2:        " + "  ".join(map(str, demo.group_sizes(conn, tag_table, bits))))
    print("padded TAG_2: " + "  ".join(map(str, demo.group_sizes(conn, demo.PAD_TABLE, bits))))
    print(f"Stored rows after padding: {loaded.total_rows:,} ({loaded.overhead:.2f}x real rows)")

    inserts = ("MA", second_insert_value(cipher, plan(truth, cipher)))
    print(f"Test inserts: {inserts[0]}, {inserts[1]}")
    for value in inserts:
        for name, table in (("TAG_2", tag_table), ("padded + rewrite", demo.PAD_TABLE)):
            show(
                "ATTACKER SQL",
                f"SELECT country_tag, count(*) FROM {table} GROUP BY 1;",
                f"SELECT DISTINCT country_tag FROM {table}",
                "WHERE xmin::text::bigint > <before-xid>;",
            )
            if name == "TAG_2":
                show(
                    "CLIENT COMMAND / SQL",
                    f"insert_tagged(conn, '{table}', cipher, '{value}')",
                    f"INSERT INTO {table} VALUES (%s, %s, %s, %s);",
                )
                action = partial(demo.insert_tagged, conn, table, cipher, value)
            else:
                show(
                    "CLIENT COMMAND / SQL",
                    f"tag_pad.insert(conn, '{table}', cipher, '{value}',",
                    "               groups, rewrite_all=True)",
                    f"SELECT id, country_ct FROM {table} WHERE country_tag = %s;",
                )
                action = partial(insert, conn, table, cipher, value, groups, rewrite_all=True)
            before = demo.group_sizes(conn, table, bits)
            growth, written = demo.watch_insert(conn, table, bits, action)
            after = demo.group_sizes(conn, table, bits)
            changed = [label for label, hit in zip(labels, written, strict=True) if hit]
            show(
                "OUTPUT",
                f"{name}, inserted {value}: before {before} -> after {after}",
                f"Count changes: {growth}; groups with new row versions: {changed}",
            )
    tokens = cipher.search_tokens("MA")
    show(
        "CLIENT SQL",
        LOOKUP_SQL.format(table=demo.PAD_TABLE) + ";",
        f"country_tag parameter: {[token.hex() for token in tokens]}",
    )
    result = lookup(conn, demo.PAD_TABLE, cipher, "MA")
    expected = sum(value == "MA" for value in truth) + inserts.count("MA")
    show(
        "OUTPUT: PADDED LOOKUP",
        f"MA candidates: {result.candidates:,}; MA rows kept: {len(result.ids):,}; "
        f"expected: {expected:,}",
    )
    if len(result.ids) != expected:
        raise RuntimeError("padded lookup did not return the expected MA rows")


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
                "CLIENT COMMAND / SQL",
                f"sample(zipf_pmf({demo.K}, 1.0), {demo.ROWS}, seed={demo.SEED})",
                "master = os.urandom(96)",
                "demo.setup(conn, truth, master)",
                "COPY t11.demo_det (id, name, country_ct) FROM STDIN;",
                "COPY t11.demo_tag2 (id, name, country_ct, country_tag) FROM STDIN;",
                "COPY t11.demo_tag4 (id, name, country_ct, country_tag) FROM STDIN;",
                "ANALYZE t11.demo_det;",
            )
            demo.setup(conn, truth, master)
            show("OUTPUT", f"Loaded {len(truth):,} synthetic customers into demo tables.")
            step_storage(conn, master, args.pause)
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
