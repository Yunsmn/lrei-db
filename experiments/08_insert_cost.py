"""Experiment 08: client-observed cost of inserting into RND, DET, TAG and padded TAG.

Prediction: predictions/08-insert-cost.md, committed before any run.
The initial tables use the same synthetic Zipf data and client-side schemes as experiments
05 and 06. Timing excludes table loading and correctness checks, but includes encryption,
database calls and the commit of each insert. All tables use a dedicated exp_insertcost prefix.

Usage: uv run python experiments/08_insert_cost.py [--runs 5] [--out results/08_insert_cost.csv]
       uv run python experiments/08_insert_cost.py --quick --out /tmp/08_insert_cost.csv
"""

import argparse
import csv
import os
import random
import statistics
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

EXPERIMENT = "08_insert_cost"
PREFIX = "t11.exp_insertcost"
BITS = (2, 4, 8)
FIELDS = (
    "experiment",
    "run",
    "seed",
    "scheme",
    "tag_bits",
    "groups_padded",
    "value",
    "insert_no",
    "event",
    "writes",
    "elapsed_ms",
)
Scheme = tuple[str, int | str]


def schemes_for(bits: tuple[int, ...]) -> list[Scheme]:
    return [("random", ""), ("deterministic", "")] + [
        (name, b) for b in bits for name in ("tag", "pad", "pad_rewrite")
    ]


def table_of(scheme: Scheme) -> str:
    return f"{PREFIX}_{scheme[0]}{scheme[1]}"


def load_baseline(conn, table: str, truth: list[str], encrypt, indexed: bool) -> None:
    conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute(
        f"CREATE TABLE {table} (id int PRIMARY KEY, name text NOT NULL, country_ct bytea NOT NULL)"
    )
    if indexed:
        conn.execute(f"CREATE INDEX {table.split('.')[1]}_country_idx ON {table} (country_ct)")
    with conn.cursor() as cur, cur.copy(f"COPY {table} (id, name, country_ct) FROM STDIN") as copy:
        for row_id, value in enumerate(truth, 1):
            copy.write_row((row_id, f"c{row_id}", encrypt(value)))
    conn.execute(f"ANALYZE {table}")


def load_tables(conn, schemes, truth, rnd, det, tags, seed):
    """Return client-side real ids and remaining decoy capacities for each table."""
    real_ids = {}
    capacities = {}
    pad_groups = {}
    for scheme in schemes:
        name, bits = scheme
        table = table_of(scheme)
        if name == "random":
            load_baseline(conn, table, truth, rnd.encrypt, indexed=False)
        elif name == "deterministic":
            load_baseline(conn, table, truth, det.encrypt, indexed=True)
        elif name == "tag":
            tag_store.create_table(conn, table)
            tag_store.load(
                conn, table, ((i, f"c{i}", v) for i, v in enumerate(truth, 1)), tags[bits]
            )
        else:
            mode = "all" if bits <= 5 else "occupied"
            capacities[scheme] = tag_pad.plan(truth, tags[bits], mode)
            pad_groups[scheme] = list(capacities[scheme])
            loaded = tag_pad.load(conn, table, truth, tags[bits], groups=mode, seed=seed)
            real_ids[scheme] = loaded.real_ids
        if scheme not in real_ids:
            real_ids[scheme] = dict(enumerate(truth, 1))
    return real_ids, capacities, pad_groups


def insert_one(conn, scheme, value, next_id, rnd, det, tags, capacities, pad_groups):
    name, bits = scheme
    table = table_of(scheme)
    event, writes = "ordinary", 1
    if name in ("random", "deterministic"):
        cipher = rnd if name == "random" else det
        ciphertext = cipher.encrypt(value)
        conn.execute(
            f"INSERT INTO {table} (id, name, country_ct) VALUES (%s, %s, %s)",
            (next_id, f"c{next_id}", ciphertext),
        )
        row_id = next_id
    elif name == "tag":
        ciphertext, tag = tags[bits].encrypt(value)
        conn.execute(
            f"INSERT INTO {table} (id, name, country_ct, country_tag) VALUES (%s, %s, %s, %s)",
            (next_id, f"c{next_id}", ciphertext, tag),
        )
        row_id = next_id
    else:
        tag = tags[bits].tag(value)
        available = capacities[scheme]
        groups = pad_groups[scheme]
        event = "replace" if available[tag] else "grow"
        row_id = tag_pad.insert(
            conn, table, tags[bits], value, groups, rewrite_all=name == "pad_rewrite"
        )
        if event == "replace":
            available[tag] -= 1
            writes = len(groups) if name == "pad_rewrite" else 1
        else:
            for group in groups:
                if group != tag:
                    available[group] += 1
            writes = len(groups)
    return row_id, event, writes


def check_rows(conn, schemes, values, real_ids, rnd, det, tags):
    """Check that every timed insert is present and tag lookups return only real ids."""
    for scheme in schemes:
        name, bits = scheme
        table = table_of(scheme)
        expected = real_ids[scheme]
        if name in ("random", "deterministic"):
            cipher = rnd if name == "random" else det
            rows = conn.execute(f"SELECT id, country_ct FROM {table}").fetchall()
            found = {row_id: cipher.decrypt(bytes(ct)) for row_id, ct in rows}
            if found != expected:
                raise RuntimeError(f"{scheme}: inserted rows do not match the source data")
        else:
            for value in values:
                found = set(tag_store.lookup(conn, table, tags[bits], value).ids)
                wanted = {row_id for row_id, plain in expected.items() if plain == value}
                if found != wanted:
                    raise RuntimeError(f"{scheme} {value}: lookup returned incorrect real ids")


def measure(conn, runs, bits, rows, k, skew):
    pmf = zipf_pmf(k, skew)
    schemes = schemes_for(bits)
    records = []
    try:
        for run in range(1, runs + 1):
            truth = sample(pmf, rows, seed=run)
            if set(truth) != set(pmf):
                raise ValueError("every country must occur in the synthetic sample")
            master = os.urandom(KEY_BYTES_SIV + KEY_BYTES_GCM)
            rnd, det = ciphers_from_master(master)
            tags = {b: TagCipher(master, b) for b in bits}
            real_ids, capacities, pad_groups = load_tables(
                conn, schemes, truth, rnd, det, tags, run
            )
            values = list(pmf)
            rng = random.Random(run)
            rng.shuffle(values)
            for insert_no, value in enumerate(values, 1):
                for scheme in rng.sample(schemes, len(schemes)):
                    start = time.perf_counter_ns()
                    row_id, event, writes = insert_one(
                        conn,
                        scheme,
                        value,
                        rows + insert_no,
                        rnd,
                        det,
                        tags,
                        capacities,
                        pad_groups,
                    )
                    elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
                    real_ids[scheme][row_id] = value
                    name, b = scheme
                    records.append(
                        {
                            "experiment": EXPERIMENT,
                            "run": run,
                            "seed": run,
                            "scheme": name,
                            "tag_bits": b,
                            "groups_padded": (
                                ""
                                if not name.startswith("pad")
                                else ("all" if b <= 5 else "occupied")
                            ),
                            "value": value,
                            "insert_no": insert_no,
                            "event": event,
                            "writes": writes,
                            "elapsed_ms": round(elapsed_ms, 3),
                        }
                    )
            check_rows(conn, schemes, values, real_ids, rnd, det, tags)
            print(f"run {run}/{runs}: {len(values)} inserts per scheme checked", file=sys.stderr)
    finally:
        for scheme in schemes:
            conn.execute(f"DROP TABLE IF EXISTS {table_of(scheme)}")
    return records


def print_summary(records, schemes):
    countries = len({r["value"] for r in records})
    print(f"Client-observed insert times, median over {countries} country inserts per run")
    for scheme in schemes:
        name, bits = scheme
        selected = [r for r in records if (r["scheme"], r["tag_bits"]) == (name, bits)]
        per_run = [
            statistics.median(r["elapsed_ms"] for r in selected if r["run"] == run)
            for run in sorted({r["run"] for r in selected})
        ]
        events = Counter(r["event"] for r in selected)
        label = name + (f"_{bits}" if bits else "")
        print(
            f"{label:<16} {statistics.median(per_run):>8.2f} ms "
            f"[{min(per_run):.2f}-{max(per_run):.2f} per-run] "
            f"writes={statistics.mean(r['writes'] for r in selected):.1f} "
            f"events={dict(events)}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--bits", type=int, nargs="+", default=list(BITS))
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--s", type=float, default=1.0)
    parser.add_argument("--quick", action="store_true", help="one small correctness run")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "results/08_insert_cost.csv")
    args = parser.parse_args()
    if args.quick:
        args.runs, args.bits, args.rows, args.k = 1, [2], 100, 3
    if args.runs < 1 or args.rows < 1 or args.k < 2:
        parser.error("runs and rows must be positive, k must be at least two")
    bits = tuple(args.bits)
    if len(set(bits)) != len(bits) or any(not 1 <= b <= 8 for b in bits):
        parser.error("bits must be distinct integers from 1 to 8")
    try:
        with psycopg.connect(dsn(), autocommit=True, prepare_threshold=None) as conn:
            records = measure(conn, args.runs, bits, args.rows, args.k, args.s)
    except (psycopg.OperationalError, ValueError, RuntimeError) as exc:
        print(f"Insert-cost experiment failed: {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    print_summary(records, schemes_for(bits))
    print(f"Raw results: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
