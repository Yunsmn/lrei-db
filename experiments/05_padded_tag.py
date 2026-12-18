"""Experiment 05: padded TAG_b against the frequency and insert attackers, and what it costs.

Prediction: predictions/05-padded-tag.md (committed before the first run).

Three tables per b, all built from the same Zipf sample and key:
  tag          TAG_b as merged in #9 (t11.tag_store), an insert is a plain INSERT
  pad          padded TAG_b (t11.tag_pad): equal tag groups, an insert overwrites a decoy of its
               group if one is left, else adds one row to every group
  pad_rewrite  pad + every insert also re-encrypts one row in every other group

Groups padded: all 2^b groups for b <= 5; only the occupied groups for b = 8 (all 256 groups
would be about 70x the data). Storage for both choices is computed for every b.

Attackers (no key; aux = the public Zipf distribution):
  A1         frequency attack (rank matching, t11.attack) on the tag counts PostgreSQL publishes
             in pg_stats; GROUP BY if pg_stats has no MCV list. Row guessed = value of its tag.
  A3_count   inserts one row per country (most common first) and watches the tag counts: if
             exactly one group grew, the country is in that group. Each group is then guessed as
             the most common country seen in it; groups with none keep the A1 guess.
  A3_xmin    the same inserts, but the attacker also reads the xmin system column (an A2/DBA
             view of row versions): the groups of the rows the insert's transaction wrote. One
             group -> the country is in it.
Recovery = % of the ORIGINAL real rows (before the inserts) guessed right. Decoys don't count.
Chance = guess the most common country everywhere (27.8% for Zipf s=1, K=20).

Physical order: share of real rows among the first N rows in heap order (ctid). With real rows
stored first this is 100% and padding is useless; shuffled, it is about real / total.

Defense-side metrics: total rows / real rows, table and index bytes, mean rows a lookup returns,
false negatives after the inserts (must be 0), decoys returned to the caller (must be 0).

Usage: uv run python experiments/05_padded_tag.py [--runs 10] [--bits 2 3 4 5 8]
Output: results/05_padded_tag.csv + summary on stdout.
"""

import argparse
import csv
import os
import statistics
import sys
from collections import Counter
from pathlib import Path

import psycopg

from t11.attack import counts_from_pg_stats, frequency_attack
from t11.config import REPO_ROOT, dsn
from t11.data import sample, zipf_pmf
from t11.tag import TagCipher
from t11.tag_pad import insert, load, plan
from t11.tag_store import create_table, lookup
from t11.tag_store import load as load_tag

EXPERIMENT = "05_padded_tag"
TABLE = "t11.exp_pad"
VARIANTS = ("tag", "pad", "pad_rewrite")
MASTER_BYTES = 96
FIELDS = [
    "experiment", "run", "seed", "k", "s", "rows", "tag_bits", "variant", "groups_padded",
    "total_rows", "overhead", "overhead_all", "overhead_occupied", "table_bytes", "index_bytes",
    "real_in_first_n_pct", "visible_groups", "a1_source", "a1_recovered_pct",
    "a3_count_recovered_pct", "a3_xmin_recovered_pct", "chance_pct", "mean_candidates",
    "false_negatives", "decoys_returned",
]  # fmt: skip


def tag_counts(conn) -> dict[bytes, int]:
    rows = conn.execute(f"SELECT country_tag, count(*) FROM {TABLE} GROUP BY 1").fetchall()
    return {bytes(t): n for t, n in rows}


def a1_counts(conn) -> tuple[dict[bytes, int], str]:
    counts = counts_from_pg_stats(conn, TABLE, "country_tag")
    return (counts, "pg_stats") if counts else (tag_counts(conn), "group_by")


def recovered(truth: list[str], tag_of: dict[str, bytes], guess: dict[bytes, str], top: str):
    hits = sum(1 for v in truth if guess.get(tag_of[v], top) == v)
    return round(100 * hits / len(truth), 2)


def combine(a1: dict[bytes, str], seen: dict[bytes, list[str]], aux) -> dict[bytes, str]:
    """A3's guess per group: most common country seen in it, else the A1 guess."""
    guess = dict(a1)
    for group, values in seen.items():
        guess[group] = max(values, key=aux.get)
    return guess


def xid_now(conn) -> int:
    return conn.execute("SELECT txid_current() % 4294967296").fetchone()[0]


def written_groups(conn, since: int) -> set[bytes]:
    rows = conn.execute(
        f"SELECT DISTINCT country_tag FROM {TABLE} WHERE xmin::text::bigint > %s", (since,)
    ).fetchall()
    return {bytes(t) for (t,) in rows}


def plain_insert(conn, cipher: TagCipher, value: str) -> int:
    row_id = conn.execute(f"SELECT max(id) + 1 FROM {TABLE}").fetchone()[0]
    ct, tag = cipher.encrypt(value)
    conn.execute(f"INSERT INTO {TABLE} VALUES (%s, %s, %s, %s)", (row_id, f"c{row_id}", ct, tag))
    return row_id


def run_variant(conn, variant, cipher, truth, aux, groups_mode, seed) -> dict:
    tag_of = {v: cipher.tag(v) for v in aux}
    top = max(aux, key=aux.get)
    if variant == "tag":
        create_table(conn, TABLE)
        load_tag(conn, TABLE, ((i, f"c{i}", v) for i, v in enumerate(truth, 1)), cipher)
        real_ids = dict(enumerate(truth, 1))
        pad_groups = []
    else:
        loaded = load(conn, TABLE, truth, cipher, groups=groups_mode, seed=seed)
        real_ids = dict(loaded.real_ids)
        pad_groups = list(plan(truth, cipher, groups_mode))
    total, table_bytes, index_bytes = conn.execute(
        f"SELECT count(*), pg_relation_size('{TABLE}'), "
        f"pg_relation_size('{TABLE}_country_tag_idx') FROM {TABLE}"
    ).fetchone()

    # physical order: share of real rows among the first N rows of the heap (ctid order).
    # Padding only holds if this is about real/total, i.e. decoys are not stored apart.
    first = conn.execute(f"SELECT id FROM {TABLE} ORDER BY ctid LIMIT %s", (len(truth),))
    real_first = sum(1 for (i,) in first if i in real_ids)

    # A1: snapshot, planner statistics
    counts, source = a1_counts(conn)
    a1 = frequency_attack(counts, aux)

    # A3: one insert per country, most common first
    seen_count: dict[bytes, list[str]] = {}
    seen_xmin: dict[bytes, list[str]] = {}
    for value in sorted(aux, key=aux.get, reverse=True):
        before, since = tag_counts(conn), xid_now(conn)
        if variant == "tag":
            row_id = plain_insert(conn, cipher, value)
        else:
            row_id = insert(conn, TABLE, cipher, value, pad_groups, variant == "pad_rewrite")
        real_ids[row_id] = value
        after = tag_counts(conn)
        grew = [g for g in after if after[g] != before.get(g, 0)]
        if len(grew) == 1:
            seen_count.setdefault(grew[0], []).append(value)
        written = written_groups(conn, since)
        if len(written) == 1:
            seen_xmin.setdefault(written.pop(), []).append(value)

    # lookups after the inserts: every real row found, no decoy handed to the caller
    candidates, misses, decoys = [], 0, 0
    for value in aux:
        result = lookup(conn, TABLE, cipher, value)
        expected = {i for i, v in real_ids.items() if v == value}
        misses += len(expected - set(result.ids))
        decoys += len(set(result.ids) - expected)
        candidates.append(result.candidates)

    return {
        "variant": variant,
        "groups_padded": "" if variant == "tag" else groups_mode,
        "total_rows": total,
        "table_bytes": table_bytes,
        "index_bytes": index_bytes,
        "real_in_first_n_pct": round(100 * real_first / len(truth), 1),
        "visible_groups": len(counts),
        "a1_source": source,
        "a1_recovered_pct": recovered(truth, tag_of, a1, top),
        "a3_count_recovered_pct": recovered(truth, tag_of, combine(a1, seen_count, aux), top),
        "a3_xmin_recovered_pct": recovered(truth, tag_of, combine(a1, seen_xmin, aux), top),
        "mean_candidates": round(statistics.mean(candidates), 1),
        "false_negatives": misses,
        "decoys_returned": decoys,
    }


def print_summary(rows: list[dict], bits_list: list[int]) -> None:
    print(
        f"{'b':>3} {'variant':<12} {'overhead':>9} {'real 1st':>8} {'A1':>7} {'A3 count':>9} "
        f"{'A3 xmin':>8} {'cand.':>7} {'FN':>3} {'decoys':>6}"
    )
    for bits in bits_list:
        for variant in VARIANTS:
            sel = [r for r in rows if r["tag_bits"] == bits and r["variant"] == variant]
            if not sel:
                continue

            def mean(key: str, sel=sel) -> float:
                return statistics.mean(r[key] for r in sel)

            print(
                f"{bits:>3} {variant:<12} {mean('overhead'):>8.2f}x "
                f"{mean('real_in_first_n_pct'):>7.1f}% "
                f"{mean('a1_recovered_pct'):>6.1f}% {mean('a3_count_recovered_pct'):>8.1f}% "
                f"{mean('a3_xmin_recovered_pct'):>7.1f}% {mean('mean_candidates'):>7.0f} "
                f"{sum(r['false_negatives'] for r in sel):>3} "
                f"{sum(r['decoys_returned'] for r in sel):>6}"
            )
    chance = rows[0]["chance_pct"]
    print(f"means over runs; chance (always guess the top country) = {chance}%")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--bits", type=int, nargs="+", default=[2, 3, 4, 5, 8])
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--s", type=float, default=1.0)
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "results")
    args = parser.parse_args()

    aux = zipf_pmf(args.k, args.s)
    rows: list[dict] = []
    try:
        with psycopg.connect(dsn(), autocommit=True) as conn:
            for run in range(1, args.runs + 1):
                truth = sample(aux, args.rows, seed=run)
                chance = round(100 * Counter(truth)[max(aux, key=aux.get)] / len(truth), 2)
                master = os.urandom(MASTER_BYTES)
                for bits in args.bits:
                    cipher = TagCipher(master, bits)
                    groups_mode = "all" if bits <= 5 else "occupied"
                    storage = {
                        f"overhead_{mode}": round(
                            1 + sum(plan(truth, cipher, mode).values()) / len(truth), 3
                        )
                        for mode in ("all", "occupied")
                    }
                    for variant in VARIANTS:
                        result = run_variant(conn, variant, cipher, truth, aux, groups_mode, run)
                        rows.append({
                            "experiment": EXPERIMENT, "run": run, "seed": run, "k": args.k,
                            "s": args.s, "rows": args.rows, "tag_bits": bits, **result,
                            "overhead": round(result["total_rows"] / len(truth), 3),
                            **storage, "chance_pct": chance,
                        })  # fmt: skip
                        print(f"run {run} b={bits} {variant}: done", file=sys.stderr)
            conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Try: make up", file=sys.stderr)
        return 1

    args.out.mkdir(exist_ok=True)
    out = args.out / f"{EXPERIMENT}.csv"
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print_summary(rows, args.bits)
    print(f"\nRaw results: {out}")
    bad = any(r["false_negatives"] or r["decoys_returned"] for r in rows)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
