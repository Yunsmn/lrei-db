"""Plot the recorded share of rows in TAG buckets that contain a single country value."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results" / "03_tag_bucket_audit.csv"
OUTPUT = ROOT / "paper" / "figures" / "03-tag-grouping.png"
KEY_OUTPUT = ROOT / "paper" / "figures" / "03-tag-key-grouping.png"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    groups: dict[tuple[float, int], list[float]] = defaultdict(list)
    experiments = set()
    with args.data.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            experiments.add(row["experiment"])
            key = (float(row["skew"]), int(row["bits"]))
            groups[key].append(int(row["rows_in_singleton_buckets"]) / int(row["rows"]))
    if experiments == {"03_tag_bucket_audit"}:
        bits = (2, 8)
        caption = "One public fixture key. Points are means across 20 samples; bars show the range."
        output = args.out or OUTPUT
    elif experiments == {"03_tag_key_audit"}:
        bits = (2, 3, 4, 5, 8)
        caption = "Points are means over 20 sample and fixture-key pairs; bars show the range."
        output = args.out or KEY_OUTPUT
    else:
        parser.error("expected records from one TAG grouping audit")
    expected = {(skew, width) for skew in (0.0, 1.0) for width in bits}
    if set(groups) != expected or any(len(ratios) != 20 for ratios in groups.values()):
        parser.error("expected 20 measurements for each distribution and tag length")

    fig = Figure(figsize=(6.4, 3.6), facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    ax.set_title("Rows in single-country TAG buckets", loc="left", weight="bold", pad=32)
    positions = list(range(len(bits)))
    for skew, label, color, marker, offset in (
        (0.0, "Uniform", "#12627b", "o", -0.09),
        (1.0, "Zipf-skewed", "#a74026", "s", 0.09),
    ):
        ratios = [groups[skew, width] for width in bits]
        centers = [mean(group) for group in ratios]
        lower = [center - min(group) for center, group in zip(centers, ratios, strict=True)]
        upper = [max(group) - center for center, group in zip(centers, ratios, strict=True)]
        ax.errorbar(
            [position + offset for position in positions],
            centers,
            yerr=[lower, upper],
            fmt=marker,
            color=color,
            capsize=8,
            capthick=1.3,
            label=label,
            markersize=4,
        )
        if len(bits) == 2:
            ax.annotate(
                f"{centers[1]:.1%}",
                (1 + offset, centers[1]),
                xytext=(0, 7),
                textcoords="offset points",
                ha="center",
                color=color,
                fontsize=9,
            )
    ax.set(
        xlim=(-0.4, positions[-1] + 0.4),
        ylim=(-0.05, 1.04),
        xlabel="Tag length (bits)",
        ylabel="Share of rows",
    )
    ax.set_xticks(positions, [str(width) for width in bits])
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1])
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#dce2e5")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1), borderaxespad=0, frameon=False, ncols=2)
    fig.text(
        0.14,
        0.045,
        caption,
        fontsize=8.5,
        color="#45545b",
    )
    fig.subplots_adjust(left=0.14, right=0.96, bottom=0.23, top=0.76)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=250)


if __name__ == "__main__":
    main()
