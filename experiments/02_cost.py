"""Experiment 02: what each scheme costs for an equality lookup (role C, builder & evaluator).

Predictions: predictions/02-cost.md (first run), predictions/02-cost-text-baseline.md (text
baseline, cold row check). Each is committed before its run.

Data: the Zipf-skewed country of experiment 01 (s=1, K=20, seed 42) on the 10,000 customer ids,
stored four ways in tables owned by this experiment:
  t11.cost_plain_text   country text in clear, B-tree on country     (baseline)
  t11.cost_plain_char2  country char(2) in clear, B-tree on country  (adm_lab's type; B-tree
                        deduplication is off for bpchar, kept only to document that type effect)
  t11.cost_det          AES-SIV ciphertext, B-tree on country_ct     (index usable)
  t11.cost_rnd          AES-GCM ciphertext, no index (an index would be useless)
Lookup: "ids of customers from country v", for values of several ranks (selectivity 28% .. 1.4%).
  plain / det: one indexed query (det: the client sends E(v) as the search token)
  rnd:         fetch every row, decrypt on the client, keep the matches
Per scheme x value we record:
  - the plan PostgreSQL picks (EXPLAIN ANALYZE, BUFFERS): node type, index used or not,
    server execution time, shared buffers hit / read (read = not in the buffer pool);
  - end-to-end client latency (query + transfer + decryption + filtering), median of N warm runs;
  - cold: same lookup as the first query after `docker compose restart postgres` (empty buffer
    pool, as in the course). ONE measurement per (scheme, value), reps = 1 in the CSV. The OS
    page cache is NOT dropped: see threats to validity.
Every lookup, warm and cold, is checked to return exactly the expected number of ids.
And per scheme: table size, index size, load time (encrypt + COPY + VACUUM ANALYZE).

Usage: uv run python experiments/02_cost.py [--reps 30] [--ranks 1 2 5 10 20] [--no-cold]
       uv run python experiments/02_cost.py --quick --out-dir DIR   (CI smoke run, about 10 s)
Output: results/02_cost.csv, results/02_cost_sizes.csv + summary on stdout.
CSV columns `false_positives` (rows sent to the client and thrown away) and `tag_bits` (empty
here) are shared with the TAG_b benchmark, so all schemes go in one figure.
"""

import argparse
import csv
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import psycopg

from t11.config import KEY_BYTES_GCM, KEY_BYTES_SIV, REPO_ROOT, dsn
from t11.crypto import ciphers_from_master
from t11.data import sample, zipf_pmf

EXPERIMENT = "02_cost"
SCHEMES = ("plaintext_text", "plaintext_char2", "deterministic", "random")
PLAIN = {"plaintext_text": "text", "plaintext_char2": "char(2)"}  # plaintext column types
TABLE = {
    "plaintext_text": "t11.cost_plain_text", "plaintext_char2": "t11.cost_plain_char2",
    "deterministic": "t11.cost_det", "random": "t11.cost_rnd",
}  # fmt: skip
INDEX = {
    "plaintext_text": "t11.cost_plain_text_country_idx",
    "plaintext_char2": "t11.cost_plain_char2_country_idx",
    "deterministic": "t11.cost_det_country_ct_idx",
}
LOOKUP_FIELDS = [
    "experiment", "scheme", "tag_bits", "value", "rank", "matching_rows", "selectivity_pct",
    "cache", "plan_node", "index_used", "server_ms", "buffers_hit", "buffers_read",
    "end_to_end_ms", "end_to_end_min_ms", "end_to_end_max_ms", "reps", "rows_to_client",
    "false_positives",
]  # fmt: skip
SIZE_FIELDS = ["experiment", "scheme", "tag_bits", "table_bytes", "index_bytes", "load_ms"]
QUICK = {"reps": 3, "ranks": [1, 20]}  # --quick: CI smoke run


def connect(retries: int = 60) -> psycopg.Connection:
    # prepare_threshold=None: never switch to a server-side prepared (generic) plan, so every
    # lookup is planned for its actual value, like the EXPLAIN we record.
    for attempt in range(retries):
        try:
            return psycopg.connect(dsn(), autocommit=True, prepare_threshold=None)
        except psycopg.OperationalError:
            if attempt == retries - 1:
                raise
            time.sleep(1)
    raise AssertionError("unreachable")


def restart_postgres() -> None:
    """Empty the buffer pool, as in the course: docker compose restart postgres."""
    subprocess.run(
        ["docker", "compose", "restart", "postgres"],
        cwd=REPO_ROOT, check=True, capture_output=True,
    )  # fmt: skip


def setup(conn, ids, names, truth, det, rnd) -> list[dict]:
    """(Re)create the tables and return per-scheme sizes and load times."""
    sizes = []
    for scheme in SCHEMES:
        table = TABLE[scheme]
        if scheme in PLAIN:
            column, coltype, encode = "country", PLAIN[scheme], (lambda v: v)
        else:
            cipher = det if scheme == "deterministic" else rnd
            column, coltype, encode = "country_ct", "bytea", cipher.encrypt
        ddl = f"id int PRIMARY KEY, name text NOT NULL, {column} {coltype} NOT NULL"
        conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute(f"CREATE TABLE {table} ({ddl})")
        if scheme in INDEX:
            conn.execute(f"CREATE INDEX {INDEX[scheme].split('.')[1]} ON {table} ({column})")
        start = time.perf_counter()
        with (
            conn.cursor() as cur,
            cur.copy(f"COPY {table} (id, name, {column}) FROM STDIN") as cp,
        ):
            for row in zip(ids, names, (encode(v) for v in truth), strict=True):
                cp.write_row(row)
        conn.execute(f"VACUUM ANALYZE {table}")
        load_ms = (time.perf_counter() - start) * 1000
        table_bytes, index_bytes = conn.execute(
            "SELECT pg_table_size(%s::regclass), coalesce(pg_relation_size(%s::regclass), 0)",
            (table, INDEX.get(scheme, table)),
        ).fetchone()
        sizes.append({
            "experiment": EXPERIMENT, "scheme": scheme, "tag_bits": "",
            "table_bytes": table_bytes,
            "index_bytes": index_bytes if scheme in INDEX else 0, "load_ms": round(load_ms, 1),
        })  # fmt: skip
    return sizes


def lookup(conn, scheme: str, value: str, det, rnd) -> int:
    """The client-side lookup, end to end. Returns how many ids the client ends up with."""
    if scheme in PLAIN:
        return len(
            conn.execute(f"SELECT id FROM {TABLE[scheme]} WHERE country = %s", (value,)).fetchall()
        )
    if scheme == "deterministic":
        token = det.encrypt(value)
        return len(
            conn.execute(
                f"SELECT id FROM {TABLE[scheme]} WHERE country_ct = %s", (token,)
            ).fetchall()
        )
    rows = conn.execute(f"SELECT id, country_ct FROM {TABLE[scheme]}").fetchall()
    return sum(1 for _, ct in rows if rnd.decrypt(ct) == value)


def explain(conn, scheme: str, value: str, det) -> dict:
    """EXPLAIN (ANALYZE, BUFFERS) of the server-side part of the lookup."""
    if scheme in PLAIN:
        sql, arg = f"SELECT id FROM {TABLE[scheme]} WHERE country = %s", value
    elif scheme == "deterministic":
        sql, arg = f"SELECT id FROM {TABLE[scheme]} WHERE country_ct = %s", det.encrypt(value)
    else:  # nothing to search on: the server returns every row
        sql, arg = f"SELECT id, country_ct FROM {TABLE[scheme]}", None
    with psycopg.ClientCursor(conn) as cur:  # client-side binding: EXPLAIN takes no $1 params
        query = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"
        cur.execute(query, (arg,) if arg is not None else None)
        result = cur.fetchone()[0][0]
    plan = result["Plan"]

    def walk(node):
        yield node
        for child in node.get("Plans", []):
            yield from walk(child)

    nodes = list(walk(plan))
    return {
        "plan_node": " > ".join(n["Node Type"] for n in nodes),
        "index_used": any("Index Name" in n for n in nodes),
        "server_ms": round(result["Execution Time"], 3),
        "buffers_hit": plan.get("Shared Hit Blocks", 0),
        "buffers_read": plan.get("Shared Read Blocks", 0),
    }


def timed(fn, *args) -> tuple[float, int]:
    start = time.perf_counter()
    n = fn(*args)
    return (time.perf_counter() - start) * 1000, n


def print_summary(sizes: list[dict], lookups: list[dict], reps: int, out_dir: Path) -> None:
    print("Sizes and load time (10,000 rows)\n")
    print(f"{'scheme':<16} {'table':>10} {'index':>10} {'load':>10}")
    for s in sizes:
        table_kb, index_kb = s["table_bytes"] / 1024, s["index_bytes"] / 1024
        print(f"{s['scheme']:<16} {table_kb:>8.0f}kB {index_kb:>8.0f}kB {s['load_ms']:>8.0f}ms")

    print(
        f"\nEquality lookup, median of {reps} warm runs; "
        "cold = ONE measurement, first query after a restart\n"
    )
    head = f"{'value':<9} {'sel.':>6}  {'scheme':<16} {'plan':<36} {'server':>9} {'end-to-end':>11}"
    print(head + f" {'cold e2e':>9} {'reads':>6}")
    cold = {(c["scheme"], c["rank"]): c for c in lookups if c["cache"] == "cold"}
    for r in (r for r in lookups if r["cache"] == "warm"):
        c = cold.get((r["scheme"], r["rank"]))
        cold_ms, reads = (f"{c['end_to_end_ms']:.2f}", c["buffers_read"]) if c else ("-", "-")
        label = f"{r['value']} (#{r['rank']})"
        print(
            f"{label:<9} {r['selectivity_pct']:>5.1f}%  {r['scheme']:<16} "
            f"{r['plan_node'][:36]:<36} {r['server_ms']:>7.2f}ms {r['end_to_end_ms']:>9.2f}ms "
            f"{cold_ms:>9} {reads:>6}"
        )
    print(f"\nRaw results in {out_dir}: {EXPERIMENT}.csv, {EXPERIMENT}_sizes.csv")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reps", type=int, default=30, help="warm repetitions per lookup")
    parser.add_argument("--ranks", type=int, nargs="+", default=[1, 2, 5, 10, 20])
    parser.add_argument(
        "--quick", action="store_true", help=f"CI smoke run: {QUICK}, overrides --reps/--ranks"
    )
    parser.add_argument("--no-cold", action="store_true", help="skip the restart-based cold runs")
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--s", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "results")
    args = parser.parse_args()
    if args.quick:
        args.reps, args.ranks = QUICK["reps"], QUICK["ranks"]

    rnd, det = ciphers_from_master(os.urandom(KEY_BYTES_SIV + KEY_BYTES_GCM))
    pmf = zipf_pmf(args.k, args.s)
    values = list(pmf)
    try:
        conn = connect(retries=1)
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Is it running? Try: make up", file=sys.stderr)
        return 1

    ids, names = (
        list(c)
        for c in zip(*conn.execute("SELECT id, name FROM customers ORDER BY id"), strict=True)
    )
    truth = sample(pmf, len(ids), args.seed)
    sizes = setup(conn, ids, names, truth, det, rnd)

    lookups = []
    for rank in args.ranks:
        value = values[rank - 1]
        matching = truth.count(value)
        base = {
            "experiment": EXPERIMENT, "tag_bits": "", "value": value, "rank": rank,
            "matching_rows": matching,
            "selectivity_pct": round(100 * matching / len(truth), 2),
        }  # fmt: skip
        for scheme in SCHEMES:
            rows_to_client = len(ids) if scheme == "random" else matching
            sent = {"rows_to_client": rows_to_client, "false_positives": rows_to_client - matching}
            lookup(conn, scheme, value, det, rnd)  # warm-up: load pages and catalog caches
            plan = explain(conn, scheme, value, det)
            times = []
            for _ in range(args.reps):
                ms, n = timed(lookup, conn, scheme, value, det, rnd)
                assert n == matching, f"{scheme} returned {n} ids for {value}, expected {matching}"
                times.append(ms)
            lookups.append({
                **base, "scheme": scheme, "cache": "warm", **plan,
                "end_to_end_ms": round(statistics.median(times), 3),
                "end_to_end_min_ms": round(min(times), 3),
                "end_to_end_max_ms": round(max(times), 3),
                "reps": args.reps, **sent,
            })  # fmt: skip

            if not args.no_cold:
                conn.close()
                restart_postgres()  # cold #1: server-side plan and buffer reads
                conn = connect()
                cold_plan = explain(conn, scheme, value, det)
                conn.close()
                restart_postgres()  # cold #2: end-to-end latency of the very first lookup
                conn = connect()
                ms, n = timed(lookup, conn, scheme, value, det, rnd)
                assert n == matching, f"cold {scheme}: {n} ids for {value}, expected {matching}"
                lookups.append({
                    **base, "scheme": scheme, "cache": "cold", **cold_plan,
                    "end_to_end_ms": round(ms, 3), "end_to_end_min_ms": round(ms, 3),
                    "end_to_end_max_ms": round(ms, 3), "reps": 1, **sent,
                })  # fmt: skip
    conn.close()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, fields, rows in (
        (f"{EXPERIMENT}.csv", LOOKUP_FIELDS, lookups),
        (f"{EXPERIMENT}_sizes.csv", SIZE_FIELDS, sizes),
    ):
        with (args.out_dir / name).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    print_summary(sizes, lookups, args.reps, args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
