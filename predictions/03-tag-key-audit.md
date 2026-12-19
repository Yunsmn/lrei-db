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
