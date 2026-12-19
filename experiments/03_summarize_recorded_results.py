"""Summarize existing aggregate CSV measurements without rerunning experiments."""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
FIELDS = (
    "experiment",
    "dataset",
    "scheme",
    "tag_bits",
    "padded",
    "groups_padded",
    "method",
    "runs",
    "mean_rows_recovered_pct",
    "median_rows_recovered_pct",
    "min_rows_recovered_pct",
    "max_rows_recovered_pct",
    "mean_chance_pct",
    "mean_values_recovered_pct",
)


def read_records(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError(f"no measurements in {path}")
    return rows


def percentage(value: str | float) -> float:
    result = float(value)
    if not 0 <= result <= 100:
        raise ValueError(f"invalid percentage: {value}")
    return result


def summarize(
    baseline: Path,
    padded: Path,
    det_insert: Path = ROOT / "results/07_det_insert_attack.csv",
) -> list[dict]:
    groups = defaultdict(dict)

    def add(key, run, score, chance, values=None):
        if run in groups[key]:
            raise ValueError(f"duplicate run {run} for {key}")
        groups[key][run] = (percentage(score), percentage(chance), values)

    for row in read_records(baseline):
        key = (row["experiment"], row["dataset"], row["scheme"], "", "false", "", "reported")
        values = 100 * int(row["values_recovered"]) / int(row["distinct_values"])
        add(key, row["run"], row["pct_rows_recovered"], row["chance_pct"], percentage(values))

    for row in read_records(padded):
        dataset = f"zipf s={float(row['s']):g} k={row['k']}"
        scheme = row["variant"]
        key = (
            row["experiment"],
            dataset,
            scheme,
            row["tag_bits"],
            str(scheme != "tag").lower(),
            row["groups_padded"],
        )
        chance = percentage(row["chance_pct"])
        scores = {
            "A1": percentage(row["a1_recovered_pct"]),
            "A3_count": percentage(row["a3_count_recovered_pct"]),
            "A3_row_versions": percentage(row["a3_xmin_recovered_pct"]),
        }
        scores["strongest_reported"] = max(scores.values())
        # Preserve the existing trade-off figure's per-run chance reference convention.
        scores["tradeoff_score"] = max(scores["strongest_reported"], chance)
        for method, score in scores.items():
            add((*key, method), row["run"], score, chance)

    for row in read_records(det_insert):
        dataset = f"zipf s={float(row['s']):g} k={row['k']}"
        key = (row["experiment"], dataset, "deterministic", "", "false", "")
        add((*key, "A1"), row["run"], row["a1_recovered_pct"], row["chance_pct"])
        identified = 100 * int(row["ciphertexts_identified"]) / int(row["k"])
        add(
            (*key, "A3_count"),
            row["run"],
            row["a3_recovered_pct"],
            row["chance_pct"],
            percentage(identified),
        )

    result = []
    for key, observations in sorted(groups.items()):
        scores, chances, values = zip(*observations.values(), strict=True)
        result.append(
            dict(
                zip(FIELDS[:8], (*key, len(scores)), strict=True),
                mean_rows_recovered_pct=f"{mean(scores):.2f}",
                median_rows_recovered_pct=f"{median(scores):.2f}",
                min_rows_recovered_pct=f"{min(scores):.2f}",
                max_rows_recovered_pct=f"{max(scores):.2f}",
                mean_chance_pct=f"{mean(chances):.2f}",
                mean_values_recovered_pct=(f"{mean(values):.2f}" if values[0] is not None else ""),
            )
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / "results/01_frequency_attack.csv")
    parser.add_argument("--padded", type=Path, default=ROOT / "results/05_padded_tag.csv")
    parser.add_argument(
        "--det-insert", type=Path, default=ROOT / "results/07_det_insert_attack.csv"
    )
    parser.add_argument("--out", type=Path, default=ROOT / "results/03_recovery_summary.csv")
    args = parser.parse_args()
    try:
        rows = summarize(args.baseline, args.padded, args.det_insert)
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        parser.error(f"invalid or incomplete recorded measurements: {exc}")
    with args.out.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
