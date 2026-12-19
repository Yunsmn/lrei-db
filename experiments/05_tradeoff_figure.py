"""Plot the leakage/cost trade-off: every scheme as one point, from recorded results only.

x: rows the client receives per equality lookup (mean over the 20 countries, log scale).
y: share of rows recovered by the strongest attacker we measured on that scheme, never below
   chance: an attacker can always ignore the ciphertexts and guess the top country (that is
   also what the RND point is), so a run below chance counts as chance.
Sources: results/01_frequency_attack.csv (RND on Zipf data),
results/05_padded_tag.csv (TAG_b, padded TAG_b with and without rewrite, b = 2..8),
and results/07_det_insert_attack.csv (DET on ten Zipf samples).
"""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, PercentFormatter

ROOT = Path(__file__).resolve().parents[1]
EXP01 = ROOT / "results" / "01_frequency_attack.csv"
EXP05 = ROOT / "results" / "05_padded_tag.csv"
EXP07 = ROOT / "results" / "07_det_insert_attack.csv"
OUTPUT = ROOT / "paper" / "figures" / "05-tradeoff.png"
ZIPF = "zipf s=1 k=20"
ATTACKS = ("a1_recovered_pct", "a3_count_recovered_pct", "a3_xmin_recovered_pct")
SERIES = (  # variant, label, colour, marker, line style
    ("tag", "TAG$_b$ (insert attacker)", "#a74026", "o", "-"),
    ("pad", "Padded, no rewrite (row versions)", "#8a8f8c", "s", ":"),
    ("pad_rewrite", "Padded + rewrite (all attackers)", "#12627b", "D", "-"),
)


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def baselines(rows: list[dict[str, str]]) -> tuple[dict[str, float], float, int]:
    zipf = [r for r in rows if r["dataset"] == ZIPF]
    pct = {s: mean(float(r["pct_rows_recovered"]) for r in zipf if r["scheme"] == s)
           for s in ("deterministic", "random")}  # fmt: skip
    return pct, mean(float(r["chance_pct"]) for r in zipf), int(zipf[0]["rows"])


def padded_points(rows: list[dict[str, str]]) -> dict[str, list[tuple[int, float, float, float]]]:
    """variant -> [(b, rows per lookup, strongest attack %, storage x)], means over runs."""
    runs: dict[tuple[str, int], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        runs[(r["variant"], int(r["tag_bits"]))].append(r)
    points: dict[str, list[tuple[int, float, float, float]]] = defaultdict(list)
    for (variant, bits), sel in sorted(runs.items()):
        strongest = mean(max(float(r["chance_pct"]), *(float(r[a]) for a in ATTACKS)) for r in sel)
        cost = mean(float(r["mean_candidates"]) for r in sel)
        points[variant].append((bits, cost, strongest, mean(float(r["overhead"]) for r in sel)))
    return points


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    base, _, n_rows = baselines(read(EXP01))
    det_runs = read(EXP07)
    if not det_runs or any(int(row["rows"]) != n_rows for row in det_runs):
        parser.error("expected DET measurements at the same row count as the baseline")
    base["deterministic"] = mean(
        max(float(row[metric]) for metric in ("a1_recovered_pct", "a3_recovered_pct", "chance_pct"))
        for row in det_runs
    )
    chance = mean(float(row["chance_pct"]) for row in det_runs)
    points = padded_points(read(EXP05))
    det_cost = n_rows / 20  # DET returns exactly the matching rows: 10,000 / 20 on average

    fig = Figure(figsize=(7.2, 4.4), facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    ax.axhline(chance, color="#555", lw=1, ls="--", zorder=1)
    ax.text(det_cost * 0.92, chance + 1.5, f"mean chance: guess the top country ({chance:.0f}%)",
            fontsize=8, color="#555")  # fmt: skip
    for variant, label, color, marker, style in SERIES:
        pts = points[variant]
        xs, ys = [p[1] for p in pts], [p[2] for p in pts]
        ax.plot(xs, ys, color=color, marker=marker, ls=style, lw=1.6, ms=6, label=label, zorder=3)
        for bits, x, y, _ in pts:
            if variant != "tag" and bits not in (2, 8):
                continue  # padded points sit close together: label the two ends only
            dy = -12 if variant == "pad_rewrite" else 6
            ax.annotate(f"b={bits}", (x, y), textcoords="offset points", xytext=(4, dy),
                        fontsize=7, color=color)  # fmt: skip
    storage = ", ".join(f"{s:.1f}× (b={b})" for b, _, _, s in points["pad_rewrite"])
    ax.text(0.01, 0.015, f"Padding storage, total/real rows: {storage}",
            transform=ax.transAxes, fontsize=7, color="#12627b")  # fmt: skip
    ax.scatter([det_cost], [base["deterministic"]], s=70, color="black", zorder=4)
    det_label = f"DET  {base['deterministic']:.0f}%\n(A3, measured)"
    ax.annotate(
        det_label,
        (det_cost, base["deterministic"]),
        textcoords="offset points",
        xytext=(10, -45),
        va="top",
        fontsize=8,
        arrowprops={"arrowstyle": "-", "color": "black", "lw": 0.7},
    )
    ax.scatter([n_rows], [base["random"]], s=70, color="black", marker="X", zorder=4)
    ax.annotate(f"RND  {base['random']:.0f}%\n(fetch all rows)", (n_rows, base["random"]),
                textcoords="offset points", xytext=(-62, 8), fontsize=8)  # fmt: skip

    ax.set_xscale("log")
    ax.set_xlim(det_cost * 0.8, n_rows * 1.35)
    ax.set_ylim(-4, 105)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.yaxis.set_major_formatter(PercentFormatter())
    ax.set_xlabel("Rows sent to the client per lookup (mean over 20 countries, log scale)")
    ax.set_ylabel("Strongest recorded row recovery")
    ax.set_title("Leakage vs. lookup cost, 10,000 Zipf rows",
                 loc="left", weight="bold", fontsize=11)  # fmt: skip
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e5e5", lw=0.8)
    ax.legend(loc="upper right", fontsize=8, frameon=False)
    fig.tight_layout()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=200)
    print(f"wrote {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}")
    for variant, *_ in SERIES:
        for bits, cost, y, storage in points[variant]:
            print(f"{variant:<12} b={bits}  rows/lookup={cost:7.0f}  strongest={y:5.1f}%  "
                  f"storage={storage:.2f}x")  # fmt: skip


if __name__ == "__main__":
    main()
