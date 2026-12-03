# 01: Frequency attack on random vs. deterministic encryption
Date / author: 2026-11-30, Youssef Aouzah (builder & evaluator); reasoning drafted with an LLM (Claude), logged for the annex
Experiment script: experiments/01_frequency_attack.py (`make demo`)
Parameters: 10,000 adm_lab customers; datasets = adm_lab as is (~uniform, 5 countries) and Zipf s=1 over K=20 countries (seed 42); 5 runs with a fresh key each; ciphertext histogram read from `pg_stats` after `ANALYZE`; attacker knows the public distribution (uniform resp. Zipf).

## Prediction (committed before the run)
We expect:

1. **DET, skewed (Zipf s=1, K=20): about 91% of rows recovered** (range 87-95%), about 15/20 values.
   DET maps the plaintext histogram one-to-one onto the ciphertext histogram, and `pg_stats`
   publishes that histogram (10,000 rows fit in the 30,000-row ANALYZE sample, and 20 values are
   fewer than the 100 MCV slots, so all of them are listed with exact frequencies). The 9 most
   common countries (about 79% of rows) are far apart (2,780, 1,390, 927... expected rows) and
   are always ranked right. In the tail, neighbouring ranks differ by only 7-25 rows against
   sampling noise of about 12-17 rows, so some of them swap: we guess about 60% of the 11 tail
   values are right. H1 (">90%") should hold, but only just.
2. **DET, adm_lab uniform: about 20% of rows** (one country out of five on average), with a
   large spread between runs (0-60%). Expected counts are all 2,000, and the attacker's prior is
   flat, so ranking carries no information. The match is decided by the ciphertext bytes, which
   are new with each key. Same leak, nothing to exploit: this is why we need skewed data.
3. **RND, both datasets: exactly chance level**, i.e. the share of the most common value
   (about 21% uniform, about 28% Zipf). Every ciphertext is distinct, `pg_stats` has no MCV list,
   and the attacker can only guess the most likely country for everyone.

Numeric guess: DET-Zipf 91%, DET-uniform 20%, RND-uniform 21%, RND-Zipf 28%.

## Result (added after the run, separate commit)
Measured: `make demo`, 5 runs, local Docker, raw data in `results/01_frequency_attack.csv`.

| dataset | scheme | rows recovered | values | chance (largest class) |
|---|---|---|---|---|
| adm_lab uniform, K=5 | RND | 20.04% | 0/5 | 20.78% |
| adm_lab uniform, K=5 | DET | 20.78% | 1/5 | 20.78% |
| Zipf s=1, K=20 | RND | 27.47% | 0/20 | 27.47% |
| Zipf s=1, K=20 | DET | **92.24%** | **15/20** | 27.47% |

Right or wrong, and why:
- **DET-Zipf: right** (91% predicted, 92.24% measured; 15/20 values predicted and measured).
  `pg_stats` listed all 20 ciphertexts with exact frequencies, so the attacker never scanned the
  table. All errors come from tail countries whose counts swap with their neighbours. H1
  (>90%) holds, but only just.
- **RND: right**, at chance on both datasets. On uniform data it is 20.04% (MA's share) and not
  20.78% (DE's share), because with a flat prior the fallback guess is the first country in the
  prior (MA), not the true largest class.
- **DET-uniform: right on the mean (≈20%), wrong on the spread.** We predicted 0-60% between
  runs, and every run gave exactly 20.78%. Our reasoning assumed tied counts broken by
  ciphertext bytes (which change with the key). But `pg_stats` gives the *exact* counts
  (2078/2039/2004/1940/1939), which are never tied, and the flat prior is ordered alphabetically,
  so the ranking is the same for every key. The one correct value (DE) is a coincidence: the
  largest class happens to be first alphabetically.
- **Lesson for the measurement plan:** the attack only depends on counts, never on the key, so
  "20 runs with fresh keys" measures zero variance. The spread must come from **re-sampling
  the data** (new seed per run) and from varying K and s. We will change the runner before the
  full run.
