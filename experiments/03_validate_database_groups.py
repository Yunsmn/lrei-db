"""Independently check aggregate group structure and ordinary client writes on synthetic data."""

import argparse
import csv
import hashlib
import sys
import uuid
from collections import Counter
from pathlib import Path

import psycopg
from psycopg import sql

from t11 import tag_pad, tag_store
from t11.config import dsn
from t11.crypto import ciphers_from_master
from t11.data import sample_datasets
from t11.tag import TagCipher

BITS = (2, 3, 4, 5, 8)
FIELDS = (
    "experiment", "run", "seed", "scheme", "tag_bits", "groups_padded", "phase",
    "real_rows", "visible_groups", "total_rows", "min_group_rows", "max_group_rows",
    "lookup_mismatches",
)  # fmt: skip


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def group_summary(conn, table: sql.Identifier, column: str) -> dict[str, int]:
    # The query returns only aggregate sizes, without returning tags or ciphertexts.
    statement = sql.SQL(
        "SELECT count(*), coalesce(sum(n), 0), coalesce(min(n), 0), coalesce(max(n), 0) "
        "FROM (SELECT count(*) AS n FROM {} GROUP BY {}) AS group_counts"
    ).format(table, sql.Identifier(column))
    groups, total, smallest, largest = conn.execute(statement).fetchone()
    return {
        "visible_groups": int(groups),
        "total_rows": int(total),
        "min_group_rows": int(smallest),
        "max_group_rows": int(largest),
    }


def record(run, seed, scheme, bits, scope, phase, real_rows, groups, mismatches="") -> dict:
    return {
        "experiment": "03_database_group_validation",
        "run": run,
        "seed": seed,
        "scheme": scheme,
        "tag_bits": bits,
        "groups_padded": scope,
        "phase": phase,
        "real_rows": real_rows,
        **groups,
        "lookup_mismatches": mismatches,
    }


def check_encryption(conn, run, seed, master, values):
    rnd, det = ciphers_from_master(master)
    table = sql.Identifier("pg_temp", "malek_group_validation_ct")
    for name, cipher in (("random", rnd), ("deterministic", det)):
        conn.execute(sql.SQL("TRUNCATE {}").format(table))
        with (
            conn.cursor() as cursor,
            cursor.copy(sql.SQL("COPY {} (country_ct) FROM STDIN").format(table)) as copy,
        ):
            for value in values:
                copy.write_row((cipher.encrypt(value),))
        before = group_summary(conn, table, "country_ct")
        expected_groups = len(values) if name == "random" else len(set(values))
        require(before["total_rows"] == len(values), f"{name}: wrong loaded row count")
        require(before["visible_groups"] == expected_groups, f"{name}: wrong group count")
        yield record(run, seed, name, "", "", "loaded", len(values), before)

        conn.execute(
            sql.SQL("INSERT INTO {} VALUES (%s)").format(table), (cipher.encrypt(values[0]),)
        )
        after = group_summary(conn, table, "country_ct")
        expected_groups += int(name == "random")
        require(after["total_rows"] == len(values) + 1, f"{name}: wrong post-write row count")
        require(after["visible_groups"] == expected_groups, f"{name}: wrong post-write group count")
        yield record(run, seed, name, "", "", "after_write", len(values) + 1, after)


def count_lookup_mismatches(conn, table, cipher, counts):
    return sum(
        len(tag_store.lookup(conn, table, cipher, value).ids) != expected
        for value, expected in counts.items()
    )


def check_tagged(conn, run, seed, master, values, bits, scheme):
    name = f"malek_group_validation_{uuid.uuid4().hex[:12]}"
    table = f"t11.{name}"
    table_id = sql.Identifier("t11", name)
    cipher = TagCipher(master, bits)
    padded = scheme != "tag"
    scope = ("occupied" if bits == 8 else "all") if padded else ""
    counts = Counter(values)
    try:
        if padded:
            groups = list(tag_pad.plan(values, cipher, scope))
            tag_pad.load(conn, table, values, cipher, groups=scope, seed=seed)
        else:
            tag_store.create_table(conn, table)
            tag_store.load(conn, table, ((i, f"c{i}", v) for i, v in enumerate(values, 1)), cipher)

        before = group_summary(conn, table_id, "country_tag")
        require(before["visible_groups"] <= 2**bits, f"{scheme}: too many groups")
        if padded:
            require(before["visible_groups"] == len(groups), f"{scheme}: wrong padded scope")
            require(before["min_group_rows"] == before["max_group_rows"], "unequal padded groups")
        else:
            require(before["total_rows"] == len(values), "wrong unpadded load count")
        mismatches = count_lookup_mismatches(conn, table, cipher, counts)
        require(mismatches == 0, f"{scheme}: wrong loaded lookups")
        yield record(run, seed, scheme, bits, scope, "loaded", len(values), before, mismatches)

        value = values[0]
        if padded:
            tag_pad.insert(conn, table, cipher, value, groups, rewrite_all=scheme == "pad_rewrite")
        else:
            ciphertext, tag = cipher.encrypt(value)
            row_id = len(values) + 1
            conn.execute(
                sql.SQL("INSERT INTO {} VALUES (%s, %s, %s, %s)").format(table_id),
                (row_id, f"c{row_id}", ciphertext, tag),
            )

        counts[value] += 1
        after = group_summary(conn, table_id, "country_tag")
        require(after["visible_groups"] == before["visible_groups"], "occupied group count changed")
        delta = after["total_rows"] - before["total_rows"]
        if padded:
            require(
                after["min_group_rows"] == after["max_group_rows"],
                "unequal padded groups after write",
            )
            require(delta in (0, len(groups)), "unexpected padded row count change")
        else:
            require(delta == 1, "unexpected unpadded row count change")
        mismatches = count_lookup_mismatches(conn, table, cipher, counts)
        require(mismatches == 0, f"{scheme}: wrong lookups after write")
        yield record(
            run, seed, scheme, bits, scope, "after_write", len(values) + 1, after, mismatches
        )
    finally:
        conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(table_id))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--rows", type=int, default=1_000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    samples = sample_datasets(k=20, skew=1.0, rows=args.rows, seed=args.seed, runs=args.runs)
    results = []
    with psycopg.connect(dsn(), autocommit=True) as conn:
        conn.execute("CREATE TEMP TABLE malek_group_validation_ct (country_ct bytea NOT NULL)")
        for run, (seed, values) in enumerate(samples, 1):
            master = hashlib.shake_256(f"public database group fixture {seed}".encode()).digest(96)
            results.extend(check_encryption(conn, run, seed, master, values))
            for bits in BITS:
                for scheme in ("tag", "pad", "pad_rewrite"):
                    results.extend(check_tagged(conn, run, seed, master, values, bits, scheme))

    with args.out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    print(f"Verified {len(results)} aggregate observations.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
