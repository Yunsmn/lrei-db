"""Experiment 04: what TAG_b shows the server, and what it costs a lookup, as b varies.

Prediction: predictions/04-tag-functional.md (committed before the first run).

Defense-side metrics only (attack success is experiment 03, timings are experiment 02/05):
  distinct_tags     how many tag values the server sees (at most 2^b)
  singleton_values  values alone in their tag: their frequency is exposed exactly as under DET
  candidates        rows the server returns for one lookup (rows of every value sharing the tag)
  fp_rate           share of returned rows the client decrypts and throws away
  false_negatives   rows holding the value that the lookup missed (must be 0)

Each run uses a fresh Zipf sample (new seed) AND a fresh key, so tag collisions change per run.
Lookups: one per distinct value present (uniform over values).

Usage: uv run python experiments/04_tag_functional.py [--runs 10] [--k 20] [--s 1.0] [--rows 10000]
Output: results/04_tag_functional.csv + a summary table on stdout.
"""

import argparse
import csv
import os
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import psycopg

from t11.config import REPO_ROOT, dsn
from t11.data import sample, zipf_pmf
from t11.tag import TagCipher
from t11.tag_store import create_table, load, lookup

EXPERIMENT = "04_tag_functional"
TABLE = "t11.exp_tag"
BITS = (1, 2, 3, 4, 5, 6, 8, 12, 16)
MASTER_BYTES = 96
FIELDS = [
    "experiment", "run", "seed", "k", "s", "rows", "bits", "distinct_values", "distinct_tags",
    "singleton_values", "mean_candidates", "max_candidates", "mean_matches", "fp_rate",
    "false_negatives",
]  # fmt: skip


def measure(conn, cipher: TagCipher, truth: list[str]) -> dict:
    expected: dict[str, set[int]] = defaultdict(set)
    for row_id, value in enumerate(truth, start=1):
        expected[value].add(row_id)
    tag_of = {v: cipher.tag(v) for v in expected}
    values_per_tag: dict[bytes, int] = defaultdict(int)
    for tag in tag_of.values():
        values_per_tag[tag] += 1

    candidates, matches, fps, misses = [], [], 0, 0
    for value, ids in expected.items():
        result = lookup(conn, TABLE, cipher, value)
        misses += len(ids - set(result.ids))
        candidates.append(result.candidates)
        matches.append(len(result.ids))
        fps += result.false_positives
    return {
        "distinct_values": len(expected),
        "distinct_tags": len(values_per_tag),
        "singleton_values": sum(1 for t in tag_of.values() if values_per_tag[t] == 1),
        "mean_candidates": round(statistics.mean(candidates), 1),
        "max_candidates": max(candidates),
        "mean_matches": round(statistics.mean(matches), 1),
        "fp_rate": round(fps / sum(candidates), 4),
        "false_negatives": misses,
    }


def print_summary(rows: list[dict]) -> None:
    print(f"{'b':>3} {'tags':>6} {'singletons':>11} {'candidates':>11} {'fp rate':>9} {'FN':>4}")
    for bits in BITS:
        sel = [r for r in rows if r["bits"] == bits]

        def med(key: str, sel=sel) -> float:
            return statistics.median(r[key] for r in sel)

        fn = sum(r["false_negatives"] for r in sel)
        print(
            f"{bits:>3} {med('distinct_tags'):>6.1f} {med('singleton_values'):>11.1f} "
            f"{med('mean_candidates'):>11.1f} {100 * med('fp_rate'):>8.1f}% {fn:>4}"
        )
    print("medians over runs; candidates = mean rows returned per lookup; FN summed over runs")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--s", type=float, default=1.0)
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "results")
    args = parser.parse_args()

    pmf = zipf_pmf(args.k, args.s)
    rows: list[dict] = []
    try:
        with psycopg.connect(dsn(), autocommit=True) as conn:
            for run in range(1, args.runs + 1):
                truth = sample(pmf, args.rows, seed=run)
                master = os.urandom(MASTER_BYTES)
                for bits in BITS:
                    cipher = TagCipher(master, bits)
                    create_table(conn, TABLE)
                    load(conn, TABLE, ((i, f"c{i}", v) for i, v in enumerate(truth, 1)), cipher)
                    base = {"experiment": EXPERIMENT, "run": run, "seed": run, "k": args.k}
                    base |= {"s": args.s, "rows": args.rows, "bits": bits}
                    rows.append(base | measure(conn, cipher, truth))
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
    print_summary(rows)
    print(f"\nRaw results: {out}")
    return 1 if any(r["false_negatives"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
