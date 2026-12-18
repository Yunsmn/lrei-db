"""Datasets for the experiments, and the public distributions the attacker is assumed to know.

adm_lab's customers.country is ~uniform over 5 countries (random()*5 in init/01_adm_lab.sql),
which gives a frequency attack nothing to rank. The skewed variant keeps the same customer ids
and draws country from a Zipf law over K countries, like real attributes (nationality,
diagnosis, city...) in Naveed et al.
"""

import math
import random
from collections.abc import Iterator

# Rank order: COUNTRIES[0] is the most common value in the skewed dataset.
COUNTRIES = (
    "MA", "FR", "ES", "US", "DE", "IT", "GB", "NL", "BE", "PT",
    "CN", "IN", "BR", "CA", "JP", "SN", "DZ", "TN", "EG", "NG",
)  # fmt: skip
ADM_LAB_COUNTRIES = ("MA", "FR", "ES", "US", "DE")


def zipf_pmf(k: int, s: float) -> dict[str, float]:
    """P(rank r) proportional to 1 / r^s over the first k country codes."""
    if not 1 <= k <= len(COUNTRIES):
        raise ValueError(f"k must be in 1..{len(COUNTRIES)}")
    weights = [r ** (-s) for r in range(1, k + 1)]
    total = sum(weights)
    return {c: w / total for c, w in zip(COUNTRIES[:k], weights, strict=True)}


def uniform_pmf(values: tuple[str, ...]) -> dict[str, float]:
    return {v: 1 / len(values) for v in values}


def sample(pmf: dict[str, float], n: int, seed: int) -> list[str]:
    """n i.i.d. draws from pmf, reproducible for a given seed."""
    rng = random.Random(seed)
    return rng.choices(list(pmf), weights=list(pmf.values()), k=n)


def sample_datasets(
    *, k: int, skew: float, rows: int, seed: int, runs: int
) -> Iterator[tuple[int, list[str]]]:
    """Draw a fresh, reproducible synthetic dataset for each recorded seed."""
    if rows < 1:
        raise ValueError("rows must be positive")
    if runs < 1:
        raise ValueError("runs must be positive")
    if seed < 0:
        raise ValueError("seed must be nonnegative")
    if not math.isfinite(skew) or skew < 0:
        raise ValueError("skew must be finite and nonnegative")
    pmf = zipf_pmf(k, skew)
    for sample_seed in range(seed, seed + runs):
        yield sample_seed, sample(pmf, rows, sample_seed)
