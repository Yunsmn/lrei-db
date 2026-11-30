"""Experiment 01: frequency attack on random (RND) vs. deterministic (DET) encryption.

Prediction: predictions/01-frequency-attack.md (committed before the first run).

For each run, with a FRESH client key:
  encrypt country for the 10,000 adm_lab customers -> t11.exp_rnd / t11.exp_det,
  ANALYZE, read the ciphertext histogram from pg_stats (what the DBA / snapshot thief sees),
  rank-match it against the public distribution, score against the true countries.
Datasets: adm_lab as is (~uniform over 5 countries) and a Zipf-skewed country over K countries.
The tables t11.customers_rnd / _det (make load) are not touched.

Usage: uv run python experiments/01_frequency_attack.py [--runs 5] [--k 20] [--s 1.0]
Output: results/01_frequency_attack.csv + a summary table on stdout.
"""

import argparse
import csv
import os
import statistics
import sys
from collections import Counter
from pathlib import Path

import psycopg

from t11.attack import counts_from_pg_stats, frequency_attack, guess_rows
from t11.config import KEY_BYTES_GCM, KEY_BYTES_SIV, REPO_ROOT, dsn
from t11.crypto import ciphers_from_master
from t11.data import ADM_LAB_COUNTRIES, sample, uniform_pmf, zipf_pmf
from t11.load import copy_rows

EXPERIMENT = "01_frequency_attack"
TABLES = {"random": "t11.exp_rnd", "deterministic": "t11.exp_det"}
FIELDS = [
    "experiment", "dataset", "scheme", "run", "rows", "rows_recovered", "pct_rows_recovered",
    "distinct_values", "values_recovered", "chance_pct", "histogram_source",
]  # fmt: skip


def create_tables(conn: psycopg.Connection) -> None:
    for scheme, table in TABLES.items():
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {table} "
            "(id int PRIMARY KEY, name text NOT NULL, country_ct bytea NOT NULL)"
        )
        if scheme == "deterministic":
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS exp_det_country_ct_idx ON {table} (country_ct)"
            )


def run_once(conn, table, cipher, ids, names, truth, aux) -> dict:
    cts = [cipher.encrypt(c) for c in truth]
    with conn.transaction():
        copy_rows(conn, table, zip(ids, names, cts, strict=True))
    conn.execute(f"ANALYZE {table}")

    counts = counts_from_pg_stats(conn, table, "country_ct")  # attacker's view, no table scan
    mapping = frequency_attack(counts, aux)
    guesses = guess_rows(cts, mapping, aux)

    ct_truth = dict(zip(cts, truth, strict=True))
    rows_ok = sum(g == t for g, t in zip(guesses, truth, strict=True))
    return {
        "rows": len(truth),
        "rows_recovered": rows_ok,
        "pct_rows_recovered": round(100 * rows_ok / len(truth), 2),
        "distinct_values": len(set(truth)),
        "values_recovered": sum(ct_truth.get(ct) == v for ct, v in mapping.items()),
        "chance_pct": round(100 * Counter(truth).most_common(1)[0][1] / len(truth), 2),
        "histogram_source": "pg_stats" if counts else "pg_stats (empty: all distinct)",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=5, help="fresh keys per dataset/scheme")
    parser.add_argument("--k", type=int, default=20, help="number of countries (skewed data)")
    parser.add_argument("--s", type=float, default=1.0, help="Zipf exponent (skewed data)")
    parser.add_argument("--seed", type=int, default=42, help="seed of the skewed sample")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "results" / f"{EXPERIMENT}.csv")
    args = parser.parse_args()

    try:
        conn = psycopg.connect(dsn(), autocommit=True)
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Is it running? Try: make up", file=sys.stderr)
        return 1

    with conn:
        customers = conn.execute("SELECT id, name, country FROM customers ORDER BY id").fetchall()
        ids, names, adm_countries = (list(col) for col in zip(*customers, strict=True))
        zipf = zipf_pmf(args.k, args.s)
        datasets = {
            "adm_lab uniform k=5": (adm_countries, uniform_pmf(ADM_LAB_COUNTRIES)),
            f"zipf s={args.s:g} k={args.k}": (sample(zipf, len(ids), args.seed), zipf),
        }
        create_tables(conn)

        results = []
        for run in range(1, args.runs + 1):
            rnd, det = ciphers_from_master(os.urandom(KEY_BYTES_SIV + KEY_BYTES_GCM))
            for dataset, (truth, aux) in datasets.items():
                for scheme, cipher in (("random", rnd), ("deterministic", det)):
                    row = run_once(conn, TABLES[scheme], cipher, ids, names, truth, aux)
                    results.append(
                        {"experiment": EXPERIMENT, "dataset": dataset, "scheme": scheme,
                         "run": run, **row}
                    )  # fmt: skip

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(results)

    print(f"Frequency attack, {args.runs} run(s) with fresh keys, histogram read from pg_stats\n")
    header = f"{'dataset':<22} {'scheme':<14} {'rows recovered (median, min-max)':<34} "
    print(header + f"{'values':<8} chance")
    for dataset in datasets:
        for scheme in TABLES:
            rs = [r for r in results if r["dataset"] == dataset and r["scheme"] == scheme]
            pct = [r["pct_rows_recovered"] for r in rs]
            vals = statistics.median(r["values_recovered"] for r in rs)
            spread = f"{statistics.median(pct):6.2f}%  ({min(pct):.2f}-{max(pct):.2f})"
            print(
                f"{dataset:<22} {scheme:<14} {spread:<34} "
                f"{vals:g}/{rs[0]['distinct_values']:<6} {rs[0]['chance_pct']:.2f}%"
            )
    print(f"\nRaw results: {args.out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
