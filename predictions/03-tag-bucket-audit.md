# 03: TAG bucket structure under repeated sampling

Date / author: 2026-12-04, Malek Awlaqi
Experiment script: `experiments/03_tag_bucket_audit.py`

Parameters: 20 independent samples of 10,000 synthetic rows for each of two distributions
(20 possible values, uniform and Zipf with exponent 1). Seeds 1 through 20. Compare 2-bit and
8-bit tags as diagnostic settings. Use the same public fixture key and apply both tag sizes to
each sample. The fixed key keeps key-to-key variation outside the comparison.

## Prediction

We expect few singleton buckets at 2 bits because there are at most four available tag buckets
for 20 distinct values. At 8 bits, 256 buckets are available and most of the values should sit
alone. At a fixed tag size, the singleton value count should stay constant across samples if
each contains the same set of values. The share of **rows** in singleton buckets can move because
repeated samples contain different numbers of each value.

Numeric prediction: at most two singleton values at 2 bits and at least 16 at 8 bits, provided
all 20 values appear. For the uniform sample, the percentage of rows in singleton buckets should
be within two percentage points of the percentage of distinct values in those buckets.

## Result

Measured: [80 paired records](../results/03_tag_bucket_audit.csv). Replay reproduced the same CSV.

| Distribution | Tag bits | Distinct buckets | Singleton values | Rows in singleton buckets, range |
|---|---:|---:|---:|---:|
| Uniform | 2 | 4 | 0 of 20 | 0% |
| Uniform | 8 | 19 | 18 of 20 | 89.41% to 90.79% |
| Zipf, exponent 1 | 2 | 4 | 0 of 20 | 0% |
| Zipf, exponent 1 | 8 | 19 | 18 of 20 | 88.25% to 89.41% |

Right or wrong, and why: both singleton predictions held. All 20 values appeared in every sample,
so the same fixture key gave the same grouping for each tag size. The uniform 8-bit row share
tracked the 90% value share within one percentage point. The Zipf draws gave the shared bucket a
different row weight, even though its membership stayed fixed. This experiment describes the
grouping for one public fixture key. Estimating variability across keys would need a separate
design. None of these counts measure how many customer values an observer can recover.

From the repository root, replay the measurements and compare the output with the committed CSV:

```sh
uv run --locked python experiments/03_tag_bucket_audit.py --bits 2 8 --skews 0 1 --k 20 --rows 10000 --runs 20 --seed 1
```

Recreate the [paper figure](../paper/figures/03-tag-grouping.png) from the committed CSV:

```sh
uv run --locked python experiments/03_tag_bucket_figure.py --out tag-grouping-replay.png
```
