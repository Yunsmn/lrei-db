import hashlib
import runpy
from argparse import Namespace
from collections import Counter, defaultdict
from pathlib import Path

from t11.data import sample_datasets
from t11.tag import TagCipher
from t11.tag_pad import plan

EXPERIMENT = Path(__file__).resolve().parents[1] / "experiments/03_tag_bucket_audit.py"
audit = runpy.run_path(str(EXPERIMENT))


def test_empty_grouping():
    assert audit["measure"]([], str.encode) == {
        "distinct_values": 0,
        "distinct_tags": 0,
        "singleton_values": 0,
        "rows_in_singleton_buckets": 0,
    }


def test_tied_counts_and_shared_buckets():
    values = ["A", "A", "B", "B", "C", "C", "D", "D"]
    tags = {"A": b"x", "B": b"x", "C": b"y", "D": b"z"}
    assert audit["measure"](values, tags.__getitem__) == {
        "distinct_values": 4,
        "distinct_tags": 3,
        "singleton_values": 2,
        "rows_in_singleton_buckets": 4,
    }


def test_varying_fixture_keys_use_consistent_grouping_across_distributions():
    args = Namespace(
        bits=[2, 3, 4, 5, 8],
        skews=[0.0, 1.0],
        k=20,
        rows=10_000,
        seed=1,
        runs=2,
        vary_fixture_key=True,
    )
    records = list(audit["measurements"](args))
    assert records == list(audit["measurements"](args))
    assert len(records) == 20

    groups = defaultdict(list)
    for row in records:
        assert row["experiment"] == "03_tag_key_audit"
        assert row["distinct_values"] == 20
        groups[row["seed"], row["bits"]].append(row)

    for uniform, skewed in groups.values():
        assert uniform["singleton_values"] == skewed["singleton_values"]
        assert uniform["distinct_tags"] == skewed["distinct_tags"]
    for seed in (1, 2):
        counts = [groups[seed, bits][0]["singleton_values"] for bits in args.bits]
        assert counts == sorted(counts)


def test_padding_equalizes_groups_across_synthetic_samples_and_keys():
    for skew in (0.0, 1.0):
        samples = sample_datasets(k=20, skew=skew, rows=1_000, seed=1, runs=5)
        for seed, values in samples:
            key = hashlib.shake_256(f"public padding fixture {seed}".encode()).digest(96)
            for bits in (2, 3, 4, 5, 8):
                cipher = TagCipher(key, bits)
                real_counts = Counter(cipher.tag(value) for value in values)
                scope = "occupied" if bits == 8 else "all"
                decoys = plan(values, cipher, scope)
                expected_groups = len(real_counts) if scope == "occupied" else 2**bits
                assert len(decoys) == expected_groups
                assert real_counts.keys() <= decoys.keys()
                assert min(decoys.values()) >= 0
                padded_counts = [real_counts[tag] + count for tag, count in decoys.items()]
                assert set(padded_counts) == {max(real_counts.values())}
                assert sum(padded_counts) == len(values) + sum(decoys.values())
