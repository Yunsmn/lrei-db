"""Experiment 06: lookup cost and storage of TAG_b and padded TAG_b, next to plaintext, DET and RND.

Prediction: predictions/06-tag-cost.md (committed before the full run).

Same sample for every scheme (Zipf s=1, K=20, seed 42, the 10,000 customer ids). One table per
scheme, all present at the same time:
  plaintext      country text, B-tree                                (baseline)
  deterministic  AES-SIV, B-tree on the ciphertext
  random         AES-GCM, no index: every lookup fetches and decrypts the whole table
  tag            TAG_b, t11.tag_store, b = 2, 3, 4, 5, 8
  pad            padded TAG_b, t11.tag_pad (all 2^b groups for b <= 5, occupied groups for b = 8).
                 The rewrite variant only changes inserts, so its lookups are these ones.

Which countries share a tag depends on the key, so everything is repeated with several fresh keys
(column `run`). Every lookup is for one country and every one of the K countries is searched.

Warm latency: each repetition goes through all the schemes in a new random order, so a slow moment
of the host hits them all alike. end_to_end = query + transfer + decryption + filtering; server_ms
= one EXPLAIN ANALYZE. Cold (first key only): after `docker compose restart postgres`, the first
read of each table; one restart serves all the schemes since they share no table. Cold rows record
the plan, server time and buffer reads; end-to-end time is not measured cold.

Every lookup must return exactly the expected ids' count (no false negative, no decoy returned).

Usage: uv run python experiments/06_tag_cost.py [--runs 5] [--reps 5] [--no-cold]
       uv run python experiments/06_tag_cost.py --quick --out-dir DIR   (CI smoke run)
Output: results/06_tag_cost.csv, results/06_tag_cost_sizes.csv + summary on stdout.
"""

import argparse
import csv
import os
import random
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import psycopg

from t11 import tag_pad, tag_store
from t11.config import KEY_BYTES_GCM, KEY_BYTES_SIV, REPO_ROOT, dsn
from t11.crypto import ciphers_from_master
from t11.data import sample, zipf_pmf
from t11.tag import TagCipher

EXPERIMENT = "06_tag_cost"
BITS = (2, 3, 4, 5, 8)
COLD_RANKS = (1, 2, 5, 10, 20)
PREFIX = "t11.exp_tagcost"
Scheme = tuple[str, int | str]  # (name, tag bits or "")
LOOKUP_FIELDS = [
    "experiment", "run", "scheme", "tag_bits", "value", "rank", "matching_rows",
    "selectivity_pct", "cache", "plan_node", "index_used", "server_ms", "buffers_hit",
    "buffers_read", "end_to_end_ms", "end_to_end_min_ms", "end_to_end_max_ms", "reps",
    "rows_to_client", "false_positives",
]  # fmt: skip
SIZE_FIELDS = [
    "experiment", "run", "scheme", "tag_bits", "total_rows", "table_bytes", "index_bytes", "load_ms"
]  # fmt: skip


def connect(retries: int = 60) -> psycopg.Connection:
    # prepare_threshold=None: every lookup is planned for its actual value, like the EXPLAIN
    for attempt in range(retries):
        try:
            return psycopg.connect(dsn(), autocommit=True, prepare_threshold=None)
        except psycopg.OperationalError:
            if attempt == retries - 1:
                raise
            time.sleep(1)
    raise AssertionError("unreachable")


def restart_postgres() -> None:
    subprocess.run(
        ["docker", "compose", "restart", "postgres"],
        cwd=REPO_ROOT, check=True, capture_output=True,
    )  # fmt: skip


def table_of(scheme: Scheme) -> str:
    return f"{PREFIX}_{scheme[0]}{scheme[1]}"


class Client:
    """The key holder: loads each scheme's table and runs its lookup."""

    def __init__(self, master: bytes, bits: list[int]) -> None:
        self.rnd, self.det = ciphers_from_master(master)
        self.tags = {b: TagCipher(master, b) for b in bits}
        self.schemes: list[Scheme] = [("plaintext", ""), ("deterministic", ""), ("random", "")]
        self.schemes += [(name, b) for name in ("tag", "pad") for b in bits]

    def load(self, conn, scheme: Scheme, truth: list[str], seed: int) -> None:
        name, bits = scheme
        table = table_of(scheme)
        if name == "tag":
            tag_store.create_table(conn, table)
            rows = ((i, f"c{i}", v) for i, v in enumerate(truth, 1))
            tag_store.load(conn, table, rows, self.tags[bits])
        elif name == "pad":
            groups = "all" if bits <= 5 else "occupied"
            tag_pad.load(conn, table, truth, self.tags[bits], groups=groups, seed=seed)
        else:
            column, coltype, encode = {
                "plaintext": ("country", "text", lambda v: v),
                "deterministic": ("country_ct", "bytea", self.det.encrypt),
                "random": ("country_ct", "bytea", self.rnd.encrypt),
            }[name]
            conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.execute(
                f"CREATE TABLE {table} "
                f"(id int PRIMARY KEY, name text NOT NULL, {column} {coltype} NOT NULL)"
            )
            if name != "random":
                index = f"{table.split('.')[1]}_country_idx"
                conn.execute(f"CREATE INDEX {index} ON {table} ({column})")
            with (
                conn.cursor() as cur,
                cur.copy(f"COPY {table} (id, name, {column}) FROM STDIN") as copy,
            ):
                for i, value in enumerate(truth, 1):
                    copy.write_row((i, f"c{i}", encode(value)))
        conn.execute(f"VACUUM ANALYZE {table}")

    def query(self, scheme: Scheme, value: str) -> tuple[str, tuple | None]:
        """The SQL the server receives for this lookup."""
        name, bits = scheme
        table = table_of(scheme)
        if name == "plaintext":
            return f"SELECT id FROM {table} WHERE country = %s", (value,)
        if name == "deterministic":
            return f"SELECT id FROM {table} WHERE country_ct = %s", (self.det.encrypt(value),)
        if name == "random":
            return f"SELECT id, country_ct FROM {table}", None
        tokens = self.tags[bits].search_tokens(value)
        return tag_store.LOOKUP_SQL.format(table=table), (tokens,)

    def lookup(self, conn, scheme: Scheme, value: str) -> tuple[int, int]:
        """End to end. Returns (ids found, rows the server sent)."""
        name, bits = scheme
        if name in ("tag", "pad"):
            result = tag_store.lookup(conn, table_of(scheme), self.tags[bits], value)
            return len(result.ids), result.candidates
        rows = conn.execute(*self.query(scheme, value)).fetchall()
        if name == "random":
            return sum(1 for _, ct in rows if self.rnd.decrypt(ct) == value), len(rows)
        return len(rows), len(rows)


def explain(conn, sql: str, params: tuple | None) -> dict:
    with psycopg.ClientCursor(conn) as cur:  # client-side binding: EXPLAIN takes no $1 params
        cur.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", params)
        result = cur.fetchone()[0][0]

    def walk(node):
        yield node
        for child in node.get("Plans", []):
            yield from walk(child)

    plan = result["Plan"]
    nodes = list(walk(plan))
    return {
        "plan_node": " > ".join(n["Node Type"] for n in nodes),
        "index_used": any("Index Name" in n for n in nodes),
        "server_ms": round(result["Execution Time"], 3),
        "buffers_hit": plan.get("Shared Hit Blocks", 0),
        "buffers_read": plan.get("Shared Read Blocks", 0),
    }


def load_all(conn, client: Client, truth: list[str], run: int) -> list[dict]:
    sizes = []
    for scheme in client.schemes:
        table = table_of(scheme)
        start = time.perf_counter()
        client.load(conn, scheme, truth, seed=run)
        load_ms = (time.perf_counter() - start) * 1000
        total, table_bytes, all_indexes, pkey = conn.execute(
            f"SELECT count(*), pg_table_size('{table}'), pg_indexes_size('{table}'), "
            f"pg_relation_size('{table}_pkey') FROM {table}"
        ).fetchone()
        sizes.append({
            "experiment": EXPERIMENT, "run": run, "scheme": scheme[0], "tag_bits": scheme[1],
            "total_rows": total, "table_bytes": table_bytes,
            "index_bytes": all_indexes - pkey,  # the index on the country column only
            "load_ms": round(load_ms, 1),
        })  # fmt: skip
    return sizes


def measure(conn, client: Client, counts: Counter, values: list[str], run, reps) -> list[dict]:
    rng = random.Random(run)
    lookups = []
    for rank, value in enumerate(values, 1):
        times: dict[Scheme, list[float]] = {s: [] for s in client.schemes}
        sent: dict[Scheme, int] = {}
        for rep in range(reps + 1):  # rep 0 warms the pages and the catalog caches, not recorded
            for scheme in rng.sample(client.schemes, len(client.schemes)):
                start = time.perf_counter()
                found, sent[scheme] = client.lookup(conn, scheme, value)
                elapsed = (time.perf_counter() - start) * 1000
                if found != counts[value]:
                    raise RuntimeError(f"{scheme} {value}: {found} ids, expected {counts[value]}")
                if rep:
                    times[scheme].append(elapsed)
        for scheme in client.schemes:
            ms = times[scheme]
            lookups.append({
                **describe(scheme, run, value, rank, counts), "cache": "warm",
                **explain(conn, *client.query(scheme, value)),
                "end_to_end_ms": round(statistics.median(ms), 3),
                "end_to_end_min_ms": round(min(ms), 3), "end_to_end_max_ms": round(max(ms), 3),
                "reps": reps, "rows_to_client": sent[scheme],
                "false_positives": sent[scheme] - counts[value],
            })  # fmt: skip
    return lookups


def describe(scheme: Scheme, run: int, value: str, rank: int, counts: Counter) -> dict:
    return {
        "experiment": EXPERIMENT, "run": run, "scheme": scheme[0], "tag_bits": scheme[1],
        "value": value, "rank": rank, "matching_rows": counts[value],
        "selectivity_pct": round(100 * counts[value] / counts.total(), 2),
    }  # fmt: skip


def measure_cold(client: Client, counts: Counter, values: list[str], run, ranks) -> list[dict]:
    cold = []
    for rank in ranks:
        value = values[rank - 1]
        restart_postgres()
        with connect() as conn:
            for scheme in client.schemes:
                cold.append({
                    **describe(scheme, run, value, rank, counts), "cache": "cold",
                    **explain(conn, *client.query(scheme, value)), "reps": 1,
                })  # fmt: skip
    return cold


def print_summary(sizes: list[dict], lookups: list[dict], schemes: list[Scheme]) -> None:
    print("Means over keys and over the searched countries (warm)\n")
    print(
        f"{'scheme':<16} {'rows':>7} {'table':>8} {'index':>7} {'load':>8} {'sent':>7} "
        f"{'server':>8} {'e2e':>8} {'e2e/key min-max':>16} {'index used':>10}"
    )
    warm = [r for r in lookups if r["cache"] == "warm"]
    for scheme in schemes:
        size = [r for r in sizes if (r["scheme"], r["tag_bits"]) == scheme]
        rows = [r for r in warm if (r["scheme"], r["tag_bits"]) == scheme]

        def mean(key: str, sel: list[dict]) -> float:
            return statistics.mean(r[key] for r in sel)

        per_key = [
            mean("end_to_end_ms", [r for r in rows if r["run"] == run])
            for run in sorted({r["run"] for r in rows})
        ]
        print(
            f"{scheme[0] + (f' b={scheme[1]}' if scheme[1] else ''):<16} "
            f"{mean('total_rows', size):>7.0f} {mean('table_bytes', size) / 1024:>6.0f}kB "
            f"{mean('index_bytes', size) / 1024:>5.0f}kB {mean('load_ms', size):>6.0f}ms "
            f"{mean('rows_to_client', rows):>7.0f} {mean('server_ms', rows):>6.2f}ms "
            f"{mean('end_to_end_ms', rows):>6.2f}ms {min(per_key):>7.2f}-{max(per_key):<8.2f} "
            f"{sum(r['index_used'] for r in rows):>5}/{len(rows)}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=5, help="fresh keys")
    parser.add_argument("--reps", type=int, default=5, help="warm repetitions per lookup")
    parser.add_argument("--bits", type=int, nargs="+", default=list(BITS))
    parser.add_argument("--no-cold", action="store_true", help="skip the restarts")
    parser.add_argument("--quick", action="store_true", help="CI smoke run: 1 key, 1 rep, b=2 8")
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--s", type=float, default=1.0)
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "results")
    args = parser.parse_args()
    cold_ranks = [r for r in COLD_RANKS if r <= args.k]
    if args.quick:
        args.runs, args.reps, args.bits, cold_ranks = 1, 1, [2, 8], [1]

    pmf = zipf_pmf(args.k, args.s)
    truth = sample(pmf, args.rows, args.seed)
    counts = Counter(truth)
    values = list(pmf)
    sizes, lookups = [], []
    try:
        conn = connect(retries=1)
    except psycopg.OperationalError as exc:
        print(f"Cannot reach PostgreSQL ({exc}). Is it running? Try: make up", file=sys.stderr)
        return 1
    for run in range(1, args.runs + 1):
        client = Client(os.urandom(KEY_BYTES_SIV + KEY_BYTES_GCM), args.bits)
        sizes += load_all(conn, client, truth, run)
        lookups += measure(conn, client, counts, values, run, args.reps)
        if run == 1 and not args.no_cold:
            conn.close()
            lookups += measure_cold(client, counts, values, run, cold_ranks)
            conn = connect()
        print(f"key {run}/{args.runs} done", file=sys.stderr)
    for scheme in client.schemes:
        conn.execute(f"DROP TABLE IF EXISTS {table_of(scheme)}")
    conn.close()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, fields, rows in (
        (f"{EXPERIMENT}.csv", LOOKUP_FIELDS, lookups),
        (f"{EXPERIMENT}_sizes.csv", SIZE_FIELDS, sizes),
    ):
        with (args.out_dir / name).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print_summary(sizes, lookups, client.schemes)
    print(f"\nRaw results in {args.out_dir}: {EXPERIMENT}.csv, {EXPERIMENT}_sizes.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
