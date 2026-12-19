"""Experiment 07: the insert attacker (A3) against deterministic encryption, measured.

Prediction: predictions/07-det-insert-attack.md (committed before the first run).

Per run: a fresh Zipf sample and a fresh key, loaded into a DET table (AES-SIV, B-tree on the
ciphertext). The attacker has no key. For each country, most common first, it inserts one row
through the client and compares the ciphertext counts before and after: the ciphertext whose
count grew is that country's. Recovery = % of the ORIGINAL rows whose ciphertext the attacker
mapped to the right country. A1 (frequency attack on pg_stats, as in experiment 01) is measured
on the same table for comparison.

Usage: uv run python experiments/07_det_insert_attack.py [--runs 10]
Output: results/07_det_insert_attack.csv + summary on stdout.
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
from t11.config import KEY_BYTES_GCM, KEY_BYTES_SIV, REPO_ROOT, dsn
from t11.crypto import ciphers_from_master
from t11.data import sample, zipf_pmf

EXPERIMENT = "07_det_insert_attack"
TABLE = "t11.exp_det_insert"
FIELDS = [
    "experiment", "run", "seed", "k", "s", "rows", "inserts", "ciphertexts_identified",
    "a1_recovered_pct", "a3_recovered_pct", "chance_pct",
]  # fmt: skip


def counts(conn) -> dict[bytes, int]:
    rows = conn.execute(f"SELECT country_ct, count(*) FROM {TABLE} GROUP BY 1").fetchall()
    return {bytes(ct): n for ct, n in rows}


def recovered(cts: list[bytes], truth: list[str], mapping: dict[bytes, str], top: str) -> float:
    hits = sum(1 for ct, v in zip(cts, truth, strict=True) if mapping.get(ct, top) == v)
    return round(100 * hits / len(truth), 2)


def run_once(conn, det, truth: list[str], aux: dict[str, float]) -> dict:
    conn.execute(f"DROP TABLE IF EXISTS {TABLE}")
    conn.execute(f"CREATE TABLE {TABLE} (id int PRIMARY KEY, country_ct bytea NOT NULL)")
    conn.execute(f"CREATE INDEX exp_det_insert_ct_idx ON {TABLE} (country_ct)")
    cts = [det.encrypt(v) for v in truth]
    with conn.cursor() as cur, cur.copy(f"COPY {TABLE} (id, country_ct) FROM STDIN") as cp:
        for row in enumerate(cts, start=1):
            cp.write_row(row)
    conn.execute(f"ANALYZE {TABLE}")
    top = max(aux, key=aux.get)

    a1 = frequency_attack(counts_from_pg_stats(conn, TABLE, "country_ct"), aux)

    learned: dict[bytes, str] = {}
    next_id = len(truth) + 1
    for value in sorted(aux, key=aux.get, reverse=True):
        before = counts(conn)
        conn.execute(f"INSERT INTO {TABLE} VALUES (%s, %s)", (next_id, det.encrypt(value)))
        next_id += 1
        after = counts(conn)
        grew = [ct for ct, n in after.items() if n != before.get(ct, 0)]
        if len(grew) == 1:
            learned[grew[0]] = value
    return {
        "inserts": len(aux),
        "ciphertexts_identified": len(learned),
        "a1_recovered_pct": recovered(cts, truth, a1, top),
        "a3_recovered_pct": recovered(cts, truth, learned, top),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--s", type=float, default=1.0)
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "results")
    args = parser.parse_args()

    aux = zipf_pmf(args.k, args.s)
    rows = []
    try:
        with psycopg.connect(dsn(), autocommit=True) as conn:
            for run in range(1, args.runs + 1):
                truth = sample(aux, args.rows, seed=run)
                _, det = ciphers_from_master(os.urandom(KEY_BYTES_SIV + KEY_BYTES_GCM))
                chance = round(100 * Counter(truth)[max(aux, key=aux.get)] / len(truth), 2)
                rows.append({
                    "experiment": EXPERIMENT, "run": run, "seed": run, "k": args.k, "s": args.s,
                    "rows": args.rows, **run_once(conn, det, truth, aux), "chance_pct": chance,
                })  # fmt: skip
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
    for key in ("a1_recovered_pct", "a3_recovered_pct", "chance_pct", "ciphertexts_identified"):
        vals = [r[key] for r in rows]
        print(f"{key:<24} mean {statistics.mean(vals):7.2f}  min {min(vals)}  max {max(vals)}")
    print(f"{len(rows)} runs, {args.rows} rows each, fresh sample and key per run\nRaw: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
