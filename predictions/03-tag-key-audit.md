# 03: TAG grouping across synthetic samples and fixture keys

Date / author: 2026-12-19, Malek Awlaqi
Experiment script: `experiments/03_tag_bucket_audit.py`

Parameters: 20 synthetic samples per distribution, 10,000 rows, 20 country
values, uniform and Zipf with exponent 1, using seeds 1 through 20. Use one
separate reproducible public fixture key per seed and share it across the two
distributions and all five existing tag sizes (2, 3, 4, 5, 8 bits).

## Prediction

The fixed-key audit measured how row shares change when the data changes. I
expect the number of singleton values to vary across the new fixture keys.
Assuming independent, uniformly distributed tags for all 20 values, a particular
value is alone with probability $(1-2^{-b})^{19}$. This gives expected singleton
value shares of about 0.4%, 7.9%, 29.3%, 54.7%, and 92.8% for the five tag sizes.

My numeric prediction is that the mean singleton value share is below 5% at
two bits and above 80% at eight bits. For each sample and key, I expect the
singleton counts to be nondecreasing as the tag length increases. The uniform
sample's singleton row share should stay within two percentage points of its
singleton value share. The Zipf row share is more sensitive to which values
happen to be alone because those values have different row counts.

## Result

Measured: [200 aggregate records](../results/03_tag_key_audit.csv). Each setting
contains 20 independent sample and fixture-key pairs. All samples contained all
20 country values.

| Tag bits | Mean singleton values (%) | Uniform rows in singleton buckets (%), mean [range] | Zipf rows in singleton buckets (%), mean [range] |
|---:|---:|---:|---:|
| 2 | 0.50 | 0.51 [0.00, 5.31] | 0.25 [0.00, 2.70] |
| 3 | 8.25 | 8.32 [0.00, 19.78] | 6.27 [0.00, 32.46] |
| 4 | 28.00 | 28.13 [10.33, 45.11] | 24.31 [11.39, 49.82] |
| 5 | 51.25 | 51.53 [20.73, 74.69] | 44.99 [16.28, 85.00] |
| 8 | 94.50 | 94.55 [70.42, 100.00] | 91.33 [63.04, 100.00] |

Both endpoint predictions held. Across all 40 sample and key pairs, singleton
value and row counts were nondecreasing with tag length. The largest gap
between the uniform row share and value share was 1.26 percentage points.
For a given fixture key, the two distributions had the same singleton value
counts, as expected when every country appears. The skewed row shares had
wider ranges at three, four, five and eight bits. At two bits, one of the
possible country values was alone in two of the 20 runs; the other runs had
no singleton values. This is why the fixed-key result of zero need not hold
for every key. These are grouping measurements on synthetic data.

The original fixed-key CSV and this new CSV were both reproduced byte for byte
with the updated script. To replay this experiment, run:

```sh
uv run --locked python experiments/03_tag_bucket_audit.py --bits 2 3 4 5 8 --skews 0 1 --k 20 --rows 10000 --runs 20 --seed 1 --vary-fixture-key
```

Recreate the [grouping figure](../paper/figures/03-tag-key-grouping.png) from the
committed CSV with:

```sh
uv run --locked python experiments/03_tag_bucket_figure.py --data results/03_tag_key_audit.csv
```
