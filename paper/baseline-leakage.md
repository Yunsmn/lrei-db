# Baseline leakage and limits

The experiment uses synthetic customer records in a local PostgreSQL database. Under the threat
model in the [proposal](proposal.tex), the observer can see the server-side ciphertexts, indexes,
and planner statistics. Encryption keys remain on the client. The experiment assumes the observer
knows the distribution of the tested attribute.

## Deterministic and randomized encryption

The reference dataset has 10,000 rows and five nearly equally frequent values. The second dataset
also has 10,000 rows, with 20 values drawn from a Zipf distribution with exponent 1. The
largest-class reference is the fraction of rows in the most common class of each sample.

| Dataset | Scheme | Rows recovered | Distinct values recovered | Largest-class reference |
|---|---|---:|---:|---:|
| Near-uniform, 5 values | Randomized | 20.04% | 0 of 5 | 20.78% |
| Near-uniform, 5 values | Deterministic | 20.78% | 1 of 5 | 20.78% |
| Zipf, 20 values | Randomized | 27.47% | 0 of 20 | 27.47% |
| Zipf, 20 values | Deterministic | 92.24% | 15 of 20 | 27.47% |

Deterministic encryption preserves equality between repeated values and therefore preserves their
frequency distribution. On the tested Zipf sample, recovery under deterministic encryption was
64.77 percentage points above the largest-class reference. On the near-uniform sample it matched
that reference. The randomized condition identified no distinct values in either sample. Its row
score comes from a default guess. On the near-uniform sample, that guess covered 20.04% of rows,
while the most common class covered 20.78%.

These are results for the two datasets above. Five fresh keys were used with the same rows in each
dataset, and all five runs returned the same scores. The spread is therefore a repeatability check
on fixed samples. To report how results vary across datasets, the proposal calls for 20 independent
samples of the skewed dataset.

Sources: [experiment 01 data](../results/01_frequency_attack.csv) and
[experiment notes](../predictions/01-frequency-attack.md).

## What the tagged lookup measurements establish

The functional experiment reports tag buckets, the number of values alone in a bucket, and lookup
correctness. For example, the mean number of singleton values across ten runs was 5.2 at four bits
and 19.2 at eight bits, out of 20 possible values. No false negatives were observed across the 90
run-and-tag-size combinations in the functional results. That result concerns the correctness of
lookup on the tested rows. The singleton counts describe bucket structure. The functional test does
not measure plaintext recovery from tags.

Sources: [experiment 04 data](../results/04_tag_functional.csv) and
[functional experiment notes](../predictions/04-tag-functional.md).
