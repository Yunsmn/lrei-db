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

Measured:
Right or wrong, and why:
