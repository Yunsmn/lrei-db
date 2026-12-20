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

Younes's follow-up in [experiment 07](../predictions/07-det-insert-attack.md) used ten fresh keys
and independently drawn 10,000-row Zipf samples. The recorded DET A1 mean was 87.24%, with a
range of 80.81–93.80%. The measured DET A3 count-observer result was 100% in all ten runs,
with all 20 ciphertext groups identified in each run. The mean largest-class reference was
27.88%. These results come from [experiment 07](../results/07_det_insert_attack.csv), which
was measured separately from the fixed-sample baseline in experiment 01.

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

The [TAG grouping figure](https://github.com/Yunsmn/lrei-db/blob/c4c86d338b5948d77aaac46efe39c3dfb317b850/paper/figures/03-tag-grouping.png)
shows the mean and range across the repeated samples.

A [follow-up audit across 20 fixture keys](../predictions/03-tag-key-audit.md) varied both the
synthetic sample and key per run. The mean singleton value shares at 2, 3, 4, 5, and 8 bits
were 0.50%, 8.25%, 28.00%, 51.25%, and 94.50%, respectively. At 2 bits, singleton buckets
contained an average of 0.51% of uniform rows and 0.25% of Zipf rows. At 8 bits, these
shares averaged 94.55% and 91.33%. The [200 aggregate records](../results/03_tag_key_audit.csv)
preserve the per-run values and row shares for both distributions. The
[five-length figure](figures/03-tag-key-grouping.png) shows the means and observed ranges.

## Recorded recovery with padded TAG

Experiment 05 (Younes, PR #20) extends the evaluation to unpadded TAG, padded TAG, and padded TAG
with rewrite, on ten keys and skewed synthetic samples per setting. A1 is the snapshot observer.
A2 is the live database observer. A3 additionally has write access through the application,
with a separate condition for visibility of row versions. Experiment 05 reports A1 and A3
and has no standalone A2 recovery rate. The
[trade-off figure](figures/05-tradeoff.png) uses the maximum of each run's reported recovery rates
and its largest-class reference, as established in PR #24.

Mean row recovery score under that existing figure convention, in percent:

| Tag bits | TAG | Padded | Padded + rewrite |
|---:|---:|---:|---:|
| 2 | 51.27 | 32.81 | 29.53 |
| 3 | 65.76 | 46.80 | 28.42 |
| 4 | 77.30 | 49.87 | 27.88 |
| 5 | 85.59 | 68.90 | 27.88 |
| 8 | 98.59 | 70.70 | 27.88 |

The mean largest-class reference in this experiment is 27.88%. At 2 bits, padded TAG with rewrite
has a raw measured recovery mean of 10.66%, with an observed range of 0% to 44.22%. Its score in
the trade-off figure is 29.53%, close to the reference, with occasional observations above it.
These summaries were independently checked from the committed aggregate CSV. The original
measurements and implementation are credited to experiment 05.

The [combined summary CSV](../results/03_recovery_summary.csv) contains the means, medians,
ranges, and largest-class references for the recorded baseline, padding and DET A3 results, separated
by dataset, variant, tag length, padding scope, and observer condition. `strongest_reported` is the maximum
of the three reported rates within each run. `tradeoff_score` also includes the largest-class
reference. Distinct-value recovery is available for experiment 01 and the recorded DET A3
condition in experiment 07. Regenerate the table
with `uv run python experiments/03_summarize_recorded_results.py`.

Sources: [experiment 05 data](../results/05_padded_tag.csv),
[experiment notes](../predictions/05-padded-tag.md), and the
[figure correction](https://github.com/Yunsmn/lrei-db/pull/24).

## Remaining limitations

Padding increases storage and the number of records a lookup may return. The server can still
observe which bucket a lookup accesses. The tests cover synthetic data with a particular set of
keys and distributions. Further evaluation is needed for other workloads and storage traces.
