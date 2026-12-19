# 07: Insert attacker (A3) against deterministic encryption
Date / author: 2026-12-19, Younes (defender)
Experiment script: experiments/07_det_insert_attack.py (`make det-insert`)
Parameters: Zipf s=1 over K=20 countries, 10,000 rows, 10 runs (fresh sample and fresh key per
run). The attacker inserts one row per country (most common first) and watches the ciphertext
counts. A1 (frequency attack on `pg_stats`) measured on the same tables for comparison.
Asked by Malek in #17: the 100% in `docs/defense-design.md` was reasoning, not a measurement.

Honesty note: before writing this I ran a smoke test with K = 3 and 100 rows to check that the
script works (it identified all 3 ciphertexts). It says nothing about the numbers below.

## Prediction (committed before the run)
We expect A3 to recover **100% of rows in every run**, because DET gives exactly one ciphertext
per country: each insert makes exactly one ciphertext count grow by 1, so 20 inserts identify
all 20 ciphertexts, and every row is decoded. This holds whatever the key and the skew, as long
as every country appears in the sample (with 10,000 rows, the rarest country has about 140).

Numeric guess: A3 = 100.00% in 10/10 runs, 20/20 ciphertexts identified. A1 about 91-92%, as in
experiment 01 (it ranks frequencies, so close countries can swap).

## Result (added after the run, separate commit)
Measured: `make det-insert`, 10 runs, raw data in `results/07_det_insert_attack.csv`.

| | mean | min | max |
|---|---|---|---|
| A3, insert attacker | **100.00%** | 100.00% | 100.00% |
| ciphertexts identified | 20 / 20 | 20 | 20 |
| A1, frequency attack on `pg_stats` | 87.24% | 80.81% | 93.80% |
| chance (always guess MA) | 27.88% | 27.35% | 28.53% |

Right or wrong, and why:
- **A3: right.** 100% of rows in 10/10 runs, all 20 ciphertexts identified with 20 inserts.
  Each insert made exactly one count grow, as expected from one ciphertext per country.
- **A1: lower than we guessed** (87.2% mean, not 91-92%). Experiment 01's 92.24% was one sample
  (seed 42). Over 10 samples, countries with close frequencies swap ranks in some samples, and
  each swap costs both countries' rows: from 80.8% to 93.8% here. A1 still recovers far more
  than chance, but it depends on the sample. A3 does not: it needs no frequencies at all.
