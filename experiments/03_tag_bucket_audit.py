"""Summarize TAG grouping on synthetic samples using public test fixture keys."""

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from pathlib import Path

from t11.data import sample_datasets
from t11.tag import MAX_BITS, MIN_BITS, TagCipher

EXPERIMENT = "03_tag_bucket_audit"
KEY_EXPERIMENT = "03_tag_key_audit"
ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "vectors" / "tag_v1.json"
FIELDS = (
    "experiment",
    "run",
    "seed",
    "k",
    "skew",
    "rows",
    "bits",
    "distinct_values",
    "distinct_tags",
    "singleton_values",
    "rows_in_singleton_buckets",
)


def measure(values: list[str], tag: Callable[[str], bytes]) -> dict[str, int]:
    counts = Counter(values)
    sizes_by_tag: dict[bytes, list[int]] = defaultdict(list)
    for value, count in counts.items():
        sizes_by_tag[tag(value)].append(count)
    singleton_row_counts = [sizes[0] for sizes in sizes_by_tag.values() if len(sizes) == 1]
    return {
        "distinct_values": len(counts),
        "distinct_tags": len(sizes_by_tag),
        "singleton_values": len(singleton_row_counts),
        "rows_in_singleton_buckets": sum(singleton_row_counts),
    }


def measurements(args: argparse.Namespace) -> Iterator[dict[str, str | int | float]]:
    master = bytes.fromhex(json.loads(FIXTURE.read_text(encoding="utf-8"))["master_key_hex"])
    fixed_ciphers = {bits: TagCipher(master, bits) for bits in dict.fromkeys(args.bits)}
    for skew in dict.fromkeys(args.skews):
        samples = sample_datasets(
            k=args.k, skew=skew, rows=args.rows, seed=args.seed, runs=args.runs
        )
        for run, (seed, values) in enumerate(samples, start=1):
            ciphers = fixed_ciphers
            if args.vary_fixture_key:
                # Derive reproducible public testing keys only, independent of production keys.
                fixture_key = hashlib.shake_256(
                    b"lrei-db synthetic fixture audit v1|" + master + str(seed).encode("ascii")
                ).digest(len(master))
                ciphers = {bits: TagCipher(fixture_key, bits) for bits in fixed_ciphers}
            for bits, cipher in ciphers.items():
                yield {
                    "experiment": KEY_EXPERIMENT if args.vary_fixture_key else EXPERIMENT,
                    "run": run,
                    "seed": seed,
                    "k": args.k,
                    "skew": skew,
                    "rows": len(values),
                    "bits": bits,
                    **measure(values, cipher.tag),
                }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bits", type=int, nargs="+", required=True)
    parser.add_argument("--skews", type=float, nargs="+", default=(0.0, 1.0))
    parser.add_argument("--k", type=int, default=20)
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument(
        "--vary-fixture-key", action="store_true", help="use a separate public fixture key per seed"
    )
    parser.add_argument("--out", type=Path, help="CSV output path, defaults to stdout")
    args = parser.parse_args()
    if any(not MIN_BITS <= bits <= MAX_BITS for bits in args.bits):
        parser.error(f"each bit size must be in {MIN_BITS}..{MAX_BITS}")
    try:
        rows = list(measurements(args))
    except ValueError as exc:
        parser.error(str(exc))
    output = (
        args.out.open("w", encoding="utf-8", newline="") if args.out else nullcontext(sys.stdout)
    )
    with output as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
