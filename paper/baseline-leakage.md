# Baseline leakage and limits

The [LaTeX section](sections/baseline-leakage.tex) is ready to include in the paper.
Load `graphicx` and `booktabs`, and include the directory containing the
TAG grouping figure in the graphics search path.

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

The functional experiment reports tag buckets and lookup correctness over ten runs per tag size,
with a fresh key and skewed sample per run. All 20 country values appeared in every run. The
share of distinct values in mixed-country buckets was 95% to 100% at two bits, 60% to 90% at four
bits, and 0% to 10% at eight bits. The averages were 99.5%, 74%, and 4%, respectively. These
percentages give every country value equal weight. The audit below reports the share of rows.

No false negatives were observed across the 90 run-and-tag-size combinations in the functional
results. That result concerns lookup correctness on the tested rows. The experiment leaves
plaintext recovery from tags unmeasured.

Sources: [experiment 04 data](../results/04_tag_functional.csv) and
[functional experiment notes](../predictions/04-tag-functional.md).

The [fixed-key audit in PR #12](https://github.com/Yunsmn/lrei-db/pull/12) varied the data while
holding the public test key fixed. Across 20 samples per distribution, all observed 2-bit buckets
contained multiple country values. At 8 bits, 18 of 20 values had their own bucket. About 89% to
91% of uniform rows and 88% to 89% of skewed rows fell in those single-value buckets. These are
row shares under one fixture key. They show how sample frequencies affect the weight of the
groups; estimates across keys and estimates of plaintext recovery would require other evidence.

The [TAG grouping figure](https://github.com/Yunsmn/lrei-db/blob/c542ef349ac2e5d25f278e8b426367884d4bf15c/paper/figures/03-tag-grouping.png)
shows the mean and range across the repeated samples.

## Future work

Padding tag buckets with dummy records could make their visible sizes less informative if the
server cannot distinguish dummy records from real ones. Padding would add storage and could add to
the amount of data the client processes. The server could still observe which bucket a lookup
accesses. A later evaluation can compare padded and unpadded buckets on the same synthetic data.
